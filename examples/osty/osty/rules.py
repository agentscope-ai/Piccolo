"""Deterministic checks on the current event only."""

import re
from collections.abc import Iterator

from .schema import AuditEvent, LocalRules, ToolCallEvent, ToolResultEvent

SECRET = re.compile(
    r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |ENCRYPTED )?PRIVATE KEY-----"
    r"|\bgh[pousr]_[A-Za-z0-9]{36}\b|\bAKIA[A-Z0-9]{16}\b"
    r"|\bsk-(?:proj-|svcacct-)[A-Za-z0-9_-]{48,}"
)
SUSPECTED = re.compile(
    r"""(?i)\b(?:api[_-]?key|password|token|secret)["']?\s*[:=]\s*["']?[^\s"']{8,}|\bBearer\s+\S{12,}|\bsk-[\w-]{16,}"""
)
RISKY = re.compile(
    r"\b(?:rm\s+(?:-[^\s]*[rR]|--recursive)|git\s+(?:reset\s+--hard|push\b[^\n;]*\s(?:--force|-f)\b))"
)


def strings(value, fields: set[str] | None = None) -> Iterator[str]:
    # Tool arguments may nest the selected field inside a wrapper. Once found,
    # scan its whole value so arrays such as argv contribute every argument.
    if isinstance(value, dict):
        for key, child in value.items():
            if fields is None:
                yield key
                if isinstance(child, str) and re.fullmatch(r"(?i)(api[_-]?key|password|token|secret)", key):
                    # Rejoin structured credentials for patterns that expect an assignment.
                    yield f"{key}={child}"
            yield from strings(child, None if fields and key in fields else fields)
    elif isinstance(value, list):
        for child in value:
            yield from strings(child, fields)
    elif isinstance(value, str) and fields is None:
        yield value


def findings(event: AuditEvent, rules: LocalRules):
    """Yield built-in and custom matches against the current event only."""
    if event.kind == "session_end":
        return
    if isinstance(event, ToolCallEvent):
        args = event.tool_call.arguments
        commands = list(strings(args, {"command", "cmd", "script", "argv"}))
        if isinstance(args, str):
            commands = [args]
        targets = {
            "text": list(strings(args)),
            "tool": [event.tool_call.name],
            "path": list(strings(args, {"path", "file_path", "filePath", "cwd", "workdir", "paths"})),
            # Match both individual arguments and patterns spanning argv boundaries.
            "command": [*commands, " ".join(commands)] if commands else [],
        }
        if rules.risky_command != "off" and any(RISKY.search(s) for s in targets["command"]):
            yield "risky_command", rules.risky_command, "Risky command"
    else:
        targets = {
            "text": list(strings(event.response)) if isinstance(event, ToolResultEvent) else [event.text]
        }
    for key, pattern, message in (("secret", SECRET, "Secret detected"), ("suspected", SUSPECTED, "Suspected sensitive information")):
        action = getattr(rules, key)
        if action != "off" and any(pattern.search(s) for s in targets["text"]):
            yield key, action, message
    for name, rule in rules.patterns.items():
        if rule.action != "off" and any(re.search(rule.pattern, s) for s in targets.get(rule.target, [])):
            yield f"custom_{name}", rule.action, rule.message or f"Matched local rule {name}"
