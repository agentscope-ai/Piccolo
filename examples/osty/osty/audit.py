import asyncio
from hashlib import sha256
from time import perf_counter

import httpx

from .history import record_event
from .piccolo import DecisionError, decide, headers
from .rules import findings
from .schema import AuditEvent, RuleGroup, Settings


def select_inputs(event: AuditEvent, group: RuleGroup) -> tuple[dict, dict[str, int]]:
    """Select the group's history and count omissions separately for each window."""
    if not group.inputs:
        return {}, {}
    if event.messages is None:
        raise DecisionError("history_unavailable")

    messages = [message.model_dump() for message in event.messages]
    queries = [message["content"] for message in messages if message["role"] == "user"]
    selected = {}
    omitted = {}
    for selector in group.inputs:
        if isinstance(selector, dict):
            ((key, count),) = selector.items()
            source = queries if key == "latest_queries" else messages
            selected[key] = source[-count:]
            omitted[key] = len(source) - len(selected[key])
        elif selector == "messages":
            selected[selector] = messages
        else:
            index = 0 if selector == "first_query" else -1
            selected[selector] = queries[index] if queries else None
    return selected, omitted


def failure_reason(error: Exception) -> str:
    if isinstance(error, DecisionError):
        return str(error)
    if isinstance(error, (TimeoutError, httpx.TimeoutException)):
        return "timeout"
    return "piccolo_connection_failed"


async def audit(event: AuditEvent, settings: Settings, *, write_log: bool = True) -> dict:
    """Evaluate an event and record its decision and lint messages."""
    groups = settings.groups(event.kind)
    # A denial can stop both loops. Keep skipped rules distinguishable from passes.
    review = {
        group_id: {lint_id: "not_evaluated" for lint_id in group.lints} for group_id, group in groups.items()
    }
    snapshots = {}
    omissions = {}
    elapsed_ms = {}
    missing_context = False
    errors = {}
    blocks = {}
    warnings = {}
    reason = None
    for name, action, message in findings(event, settings.local):
        review.setdefault("local", {})[name] = "violation"
        target = blocks if action == "block" else warnings
        target[f"local.{name}"] = f"{message} (local.{name})"
    # A local denial must keep the event, including any detected secrets, off the network.
    if blocks:
        reason = "violation"
    elif groups:
        # The host times out the entire hook, so later requests only get the remaining time.
        deadline = perf_counter() + settings.timeout
        async with httpx.AsyncClient(timeout=None) as client:
            for group_id, group in groups.items():
                try:
                    inputs, omitted = select_inputs(event, group)
                    state = {"event": event.subject(), "inputs": inputs}
                    if omitted:
                        omissions[group_id] = omitted
                        if group.on_truncation == "block" and any(omitted.values()):
                            raise DecisionError("history_truncated")
                        state["omitted"] = omitted
                    if settings.audit_inputs and write_log:
                        snapshots[group_id] = state
                    client.headers.update(headers(settings))
                except DecisionError as error:
                    # Setup failures affect every lint sharing these inputs. A strict
                    # history window can veto the event even in a warning-only group.
                    failure = errors[group_id] = str(error)
                    for lint_id, lint in group.lints.items():
                        if lint.action == "block" or failure == "history_truncated":
                            reason = failure
                        else:
                            label = f"{group_id}.{lint_id}"
                            warnings[label] = f"Osty: {failure} ({label})"
                    if reason:
                        break
                    continue

                for lint_id, lint in group.lints.items():
                    label = f"{group_id}.{lint_id}"
                    started = perf_counter()
                    try:
                        if started >= deadline:
                            raise DecisionError("timeout")
                        async with asyncio.timeout(deadline - started):
                            choice = await decide(client, settings, state, lint.rule)
                    except (DecisionError, TimeoutError, httpx.RequestError) as error:
                        failure = errors[group_id] = failure_reason(error)
                        if lint.action == "block":
                            reason = failure
                            break
                        warnings[label] = f"Osty: {failure} ({label})"
                        continue
                    finally:
                        elapsed_ms[label] = round((perf_counter() - started) * 1000, 2)
                    review[group_id][lint_id] = choice
                    if choice == "no_violation":
                        continue
                    if lint.action == "warning":
                        warnings[label] = (
                            lint.message
                            if choice == "violation"
                            else (f"Osty: insufficient_context ({label})")
                        )
                    elif choice == "insufficient_context":
                        # Keep looking for a definite violation so the host can show
                        # its specific denial message instead of a generic one.
                        missing_context = True
                    else:
                        reason = "violation"
                        if lint.message is not None:
                            blocks[label] = lint.message
                        break
                if reason:
                    break
        if not reason and missing_context:
            reason = "insufficient_context"

    result = {
        "action": "block" if reason else "warning" if warnings else "allow",
        "reason": reason,
        "lints": review,
        "blocks": blocks,
        "warnings": warnings,
        "errors": errors,
    }
    if write_log:
        config = settings.model_dump_json(exclude={"piccolo": {"api_key"}})
        metadata = {
            "config_sha256": sha256(config.encode()).hexdigest(),
            "model": settings.piccolo.model if settings.piccolo else None,
            "elapsed_ms": elapsed_ms,
            "omitted": omissions,
        }
        if snapshots:
            metadata["inputs"] = snapshots
        record_event(event, result, metadata)
    return result
