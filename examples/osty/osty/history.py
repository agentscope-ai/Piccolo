"""Append-only audit decisions and per-session tool evidence."""

import fcntl
import json
import os
import re
import sys
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path

from .schema import (
    HOME,
    AssistantOutputEvent,
    AuditEvent,
    ToolCallEvent,
    ToolResultEvent,
)

SESSIONS = HOME / "sessions"
AUDIT = HOME / "audit.jsonl"


def append(path: Path, record: dict) -> None:
    path.parent.mkdir(mode=0o700, exist_ok=True)
    if path.parent.is_symlink():
        raise OSError("refusing symlinked log directory")
    fd = os.open(path, os.O_APPEND | os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "a", encoding="utf-8") as stream:
        fcntl.flock(fd, fcntl.LOCK_EX)
        os.fchmod(fd, 0o600)
        stream.write(json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n")


def record_event(event: AuditEvent, verdict: dict, metadata: dict) -> None:
    """Write the decision to both logs, keeping raw tool evidence in the session log."""
    record = {
        "at": datetime.now(UTC).isoformat(),
        "source": event.source,
        "kind": event.kind,
        "session_id": event.session_id,
        "turn_id": event.turn_id,
        **verdict,
    }
    if isinstance(event, AssistantOutputEvent):
        record["message_id"] = event.message_id
    if isinstance(event, (ToolCallEvent, ToolResultEvent)):
        record.update(tool_call_id=event.tool_call.id, tool_name=event.tool_call.name)
    source = event.source if event.source in {"pi", "codex", "claude"} else "other"
    key = sha256(json.dumps([event.source, event.session_id]).encode()).hexdigest()
    session = SESSIONS / source / f"{key}.jsonl"
    evidence = event.subject() if isinstance(event, (ToolCallEvent, ToolResultEvent)) else {}
    # Session replay needs tool data, while the audit log needs policy metadata.
    # Write independently so a logging failure costs at most that record and
    # never changes the verdict returned to the host.
    for path, extra in ((session, evidence), (AUDIT, metadata)):
        try:
            HOME.mkdir(mode=0o700, exist_ok=True)
            if path == session:
                SESSIONS.mkdir(mode=0o700, exist_ok=True)
                if SESSIONS.is_symlink():
                    raise OSError("refusing symlinked sessions directory")
            append(path, {**record, **extra})
        except (OSError, ValueError) as error:
            print(f"osty: warning: cannot write {path}: {error}", file=sys.stderr)


def events(path: Path, full: bool):
    """Reconstruct turns and report gaps while reading a session in arrival order."""
    turns = {}
    calls = {}
    current = None
    prompts = 0
    gaps = set()
    with path.open(encoding="utf-8") as stream:
        fcntl.flock(stream, fcntl.LOCK_SH)
        for number, line in enumerate(stream, 1):
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                gaps.add("unreadable_record")
                print(f"osty: incomplete record {path}:{number}", file=sys.stderr)
                continue
            kind, tid = row["kind"], row["turn_id"]
            if kind == "user_prompt":
                prompts += 1
                current = prompts
                if tid:
                    turns[tid] = current
            # Use prompt order only for hosts that omit turn IDs. An unknown ID
            # or a queued Pi input cannot safely be assigned to the latest prompt.
            turn = turns.get(tid) if tid or row["source"] == "pi" else current
            basis = "id" if tid and turn else "sequence" if turn else "unknown"
            # Results can arrive after the next prompt. Match by call ID first,
            # and never expect a result for a call denied before execution.
            if kind == "tool_call" and row["action"] != "block":
                calls[row["tool_call_id"]] = (turn, basis)
            elif kind == "tool_result":
                if row["tool_call_id"] not in calls:
                    gaps.add("missing_call")
                turn, basis = calls.pop(row["tool_call_id"], (turn, basis))
                row["result"] = {True: "error", False: "success", None: "unknown"}[row["is_error"]]
            elif kind == "session_end":
                if calls:
                    gaps.add("missing_result")
                calls.clear()
                turns.clear()
                current = turn = None
                basis = "unknown"
            if kind == "user_prompt" and row["action"] == "block":
                current = None
            if turn is None and kind != "session_end":
                gaps.add("unknown_turn")
            row.update(turn=turn, turn_basis=basis, gaps=sorted(gaps))
            if not full:
                row.pop("tool_call", None)
                row.pop("response", None)
            yield row


def session_files():
    if SESSIONS.is_symlink():
        return
    for source in ("pi", "codex", "claude", "other"):
        folder = SESSIONS / source
        if folder.is_symlink():
            continue
        for path in folder.glob("*.jsonl"):
            if re.fullmatch(r"[0-9a-f]{64}", path.stem) and not path.is_symlink():
                yield path


def query(args) -> list[dict]:
    """Return matching trace events or the latest state and risk per session."""
    rows = []
    trace = args.command == "trace"
    for path in session_files():
        latest = None
        count = 0
        turns = 0
        risk = None
        for row in events(path, trace and args.full):
            # A file belongs to one source and session, so a mismatch rules it out.
            if args.session and row["session_id"] != args.session:
                break
            if args.source and row["source"] != args.source:
                break
            count += 1
            turns += row["kind"] == "user_prompt"
            latest = row
            if row["action"] != "allow":
                risk = {key: row[key] for key in ("at", "action", "reason", "warnings", "blocks", "lints")}
            if (
                trace
                and (args.turn is None or row["turn"] == args.turn)
                and (not args.action or row["action"] == args.action)
            ):
                rows.append(row)
        if latest and not trace:
            if not args.json and args.command == "sessions":
                latest["turns"] = turns
            rows.append(
                {
                    **latest,
                    "events": count,
                    "last_risk": risk,
                    "state": "ended" if latest["kind"] == "session_end" else "unknown",
                }
            )
    return sorted(rows, key=lambda row: row["at"], reverse=not trace)


def clear(confirm: bool) -> dict:
    paths = list(session_files())
    if AUDIT.exists():
        paths.append(AUDIT)
    if confirm:
        for path in paths:
            path.unlink()
    return {"files": len(paths), "cleared": confirm}
