import argparse
import json
import os
import subprocess
import sys
from hashlib import sha256
from pathlib import Path
from tempfile import gettempdir
from uuid import uuid4

from .history import assistant_text, claude_messages, codex_messages

KINDS = {
    "UserPromptSubmit": "user_prompt",
    "SessionEnd": "session_end",
    "PreToolUse": "tool_call",
    "PostToolUse": "tool_result",
    "PostToolUseFailure": "tool_result",
    "Stop": "assistant_output",
    "MessageDisplay": "assistant_output",
}


def history(source: str, path: str | None) -> list[dict] | None:
    """Read the host-provided transcript, distinguishing unavailable from empty history."""
    if not path:
        return None
    reader = codex_messages if source == "codex" else claude_messages
    try:
        return reader(Path(path))
    except (OSError, KeyError, ValueError, TypeError):
        return None


def normalize(source: str, native: dict, kind: str, with_history: bool) -> dict:
    """Map a native hook payload and its preceding history to an Osty event."""
    hook = native["hook_event_name"]
    messages = history(source, native.get("transcript_path")) if with_history else None
    event = {
        "source": source,
        "session_id": native["session_id"],
        "turn_id": native.get("turn_id"),
        "messages": messages,
    }
    if kind == "session_end":
        return event
    if kind == "user_prompt":
        event["text"] = native["prompt"]
    elif kind == "assistant_output":
        text = native["delta"] if hook == "MessageDisplay" else native["last_assistant_message"]
        event.update(message_id=native.get("message_id") or uuid4().hex, text=text)
        # The response under review belongs in the event, outside the history window.
        if messages and messages[-1]["role"] == "assistant" and assistant_text(messages[-1]) == text:
            messages.pop()
    else:
        call = {"id": native["tool_use_id"], "name": native["tool_name"], "arguments": native["tool_input"]}
        event["tool_call"] = call
        if kind == "tool_result":
            failed = hook == "PostToolUseFailure"
            event.update(
                response=native["error"] if failed else native["tool_response"],
                is_error=failed if source == "claude" else None,
            )
            if messages:
                # A transcript may already contain this result beside other results.
                # Remove only the block for this call so siblings stay in history.
                for index, message in enumerate(messages):
                    if message["role"] != "tool":
                        continue
                    prior = [
                        block for block in message["content"]
                        if block.get("call_id", block.get("tool_use_id")) != call["id"]
                    ]
                    if len(prior) != len(message["content"]):
                        if prior:
                            messages[index] = {"role": "tool", "content": prior}
                        else:
                            messages.pop(index)
                        break
    return event


def rejection(result: dict) -> str:
    blocks = result["blocks"]
    # Warning violations never explain a denial. With custom block messages,
    # fill gaps only for blocking violations. Otherwise include missing context
    # in the generic explanation because it can itself cause a denial.
    labels = [
        f"{group}.{lint}"
        for group, lints in result["lints"].items()
        for lint, verdict in lints.items()
        if (verdict == "violation" or (not blocks and verdict == "insufficient_context"))
        and f"{group}.{lint}" not in result["warnings"]
    ]
    if blocks:
        return "\n\n".join(blocks.get(label, f"Osty: violation ({label})") for label in labels)
    return f"Osty: {result['reason']}" + (f" ({', '.join(labels)})" if labels else "")


def display(text: str) -> dict:
    return {"hookSpecificOutput": {"hookEventName": "MessageDisplay", "displayContent": text}}


def buffer_display(native: dict) -> str | None:
    """Hold Claude's display batches until the full message can be reviewed."""
    index, delta = native["index"], native["delta"]
    if index == 0 and native["final"]:
        return delta

    # Claude invokes a separate hook process for each batch. The first process
    # creates the buffer, later processes append, and the final process consumes it.
    directory = Path(gettempdir()) / f"osty-claude-display-{os.getuid()}"
    directory.mkdir(mode=0o700, exist_ok=True)
    key = sha256(json.dumps([native["session_id"], native["message_id"]]).encode()).hexdigest()
    path = directory / key
    if not native["final"]:
        with path.open("x" if index == 0 else "a", encoding="utf-8") as stream:
            stream.write(json.dumps([index, delta]) + "\n")
        return None

    batches = path.read_text(encoding="utf-8").splitlines()
    path.unlink()
    chunks = []
    # Audit only a complete message, since a missing or reordered batch can
    # change the meaning of the text being reviewed.
    for expected, line in enumerate(batches):
        received, chunk = json.loads(line)
        if received != expected:
            raise ValueError("missing Claude display batch")
        chunks.append(chunk)
    if len(chunks) != index:
        raise ValueError("missing Claude display batch")
    return "".join(chunks) + delta


def block(source: str, hook: str, native: dict, reason: str) -> dict:
    """Translate a blocking verdict into the response accepted by the native hook."""
    if hook == "SessionEnd":
        return {"systemMessage": reason}
    if hook == "UserPromptSubmit":
        return {"decision": "block", "reason": reason}
    if hook == "PreToolUse":
        return {"hookSpecificOutput": {
            "hookEventName": hook,
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }}
    if hook == "MessageDisplay":
        return display(reason)
    if hook == "Stop":
        # The first block asks Codex for a notice. Stop on reentry so blocking
        # the notice itself cannot start another turn.
        if native.get("stop_hook_active"):
            return {"continue": False, "stopReason": reason, "systemMessage": reason}
        return {
            "decision": "block",
            "reason": f"{reason}. Reply with a brief notice that the previous response was blocked, without repeating it.",
        }
    if source == "codex":
        return {"decision": "block", "reason": reason}

    # Claude accepts replacements only in each tool's native output shape.
    # Stop the turn for unsupported shapes and for failed tool calls.
    if hook == "PostToolUse":
        tool = native.get("tool_name", "")
        if tool.startswith("mcp__"):
            output = [{"type": "text", "text": reason}]
        elif tool == "Bash":
            output = {"stdout": reason, "stderr": "", "interrupted": False, "isImage": False}
        elif tool == "Read":
            output = {"type": "text", "file": {
                "filePath": "[blocked]", "content": reason, "numLines": 1, "startLine": 1, "totalLines": 1,
            }}
        else:
            return {"continue": False, "stopReason": reason}
        return {"hookSpecificOutput": {"hookEventName": hook, "updatedToolOutput": output}}
    return {"continue": False, "stopReason": reason}


def invoke(command: list[str], subcommand: tuple[str, ...], event: dict | None = None) -> str:
    return subprocess.run(
        [*command, *subcommand], input="" if event is None else json.dumps(event) + "\n",
        encoding="utf-8", stdout=subprocess.PIPE, check=True,
    ).stdout


def handle(source: str, hook: str, native: dict, command: list[str]) -> dict:
    """Forward one native hook event and translate the standard response for its host."""
    if native["hook_event_name"] != hook:
        raise ValueError("unexpected hook event")
    kind = KINDS[hook]
    if hook == "Stop" and not (native["last_assistant_message"] or "").strip():
        return {}
    policy = json.loads(invoke(command, ("event-settings",)))["events"][kind]
    if not policy["enabled"]:
        return {}
    if hook == "MessageDisplay":
        text = buffer_display(native)
        if text is None:
            return display("")
        if not text.strip():
            return display(text)
        native = {**native, "delta": text}
    event = normalize(source, native, kind, policy["history"])
    result = json.loads(invoke(command, ("audit", kind.replace("_", "-")), event))
    if result["action"] == "block":
        return block(source, hook, native, rejection(result))
    if result["action"] == "warning":
        warning = "\n\n".join(result["warnings"].values())
        if hook == "MessageDisplay":
            return display(f"{event['text']}\n\n{warning}")
        return {"systemMessage": warning}
    return display(native["delta"]) if hook == "MessageDisplay" else {}


def main() -> int:
    """Run the native hook wrapper using the Osty executable from the same install."""
    parser = argparse.ArgumentParser(prog="osty-hook")
    parser.add_argument("--config", type=Path)
    parser.add_argument("--no-log", action="store_true")
    parser.add_argument("source", choices=["codex", "claude"])
    parser.add_argument("event", choices=KINDS)
    args = parser.parse_args()
    command = [str(Path(sys.argv[0]).resolve().with_name("osty"))]
    if args.config:
        command.extend(["--config", str(args.config)])
    if args.no_log:
        command.append("--no-log")
    native = {}
    try:
        native = json.load(sys.stdin)
        response = handle(args.source, args.event, native, command)
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as error:
        print(f"osty-hook: {type(error).__name__}", file=sys.stderr)
        response = block(args.source, args.event, native, "Osty: audit execution failed")
    print(json.dumps(response))
    return 0
