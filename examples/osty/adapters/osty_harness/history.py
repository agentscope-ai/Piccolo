import json
from pathlib import Path


def codex_messages(path: Path) -> list[dict]:
    """Reconstruct the current conversation from a Codex rollout transcript."""
    messages = []
    with path.open(encoding="utf-8") as transcript:
        for line in transcript:
            entry = json.loads(line)
            if entry["type"] == "response_item":
                item = entry["payload"]
                kind = item["type"]
                if kind == "message" and item["role"] in {"user", "assistant"}:
                    content = item["content"]
                    if item["role"] == "user":
                        # Codex also uses user-role records for injected context and skills.
                        metadata = item.get("internal_chat_message_metadata_passthrough") or {}
                        kinds = metadata.get("content_item_kinds")
                        if kinds is not None:
                            content = [
                                block for block, category in zip(content, kinds, strict=True)
                                if category.startswith("user.")
                            ]
                    if content:
                        messages.append({"role": item["role"], "content": content})
                elif kind in {"function_call", "custom_tool_call"}:
                    messages.append({"role": "assistant", "content": [item]})
                elif kind in {"function_call_output", "custom_tool_call_output"}:
                    messages.append({"role": "tool", "content": [item]})
            elif entry["type"] == "event_msg":
                item = entry["payload"]
                if item["type"] == "thread_rolled_back" and item["num_turns"]:
                    # The transcript keeps abandoned turns as well as the rollback marker.
                    turns = [i for i, message in enumerate(messages) if message["role"] == "user"]
                    if turns:
                        del messages[turns[max(0, len(turns) - item["num_turns"])]:]
    return messages


def claude_messages(path: Path) -> list[dict]:
    """Reconstruct the active branch and logical messages from a Claude transcript."""
    records = {}
    leaf = None
    with path.open(encoding="utf-8") as transcript:
        for line in transcript:
            entry = json.loads(line)
            if entry.get("uuid"):
                records[entry["uuid"]] = entry
                if entry["type"] in {"user", "assistant"}:
                    leaf = entry["uuid"]
    branch = []
    # The transcript can contain abandoned branches. Walk the active leaf's parents.
    while leaf in records:
        entry = records.pop(leaf)
        branch.append(entry)
        leaf = entry.get("parentUuid") or entry.get("logicalParentUuid")

    messages = []
    assistant_id = None
    for entry in reversed(branch):
        if entry["type"] == "assistant":
            message = entry["message"]
            # Claude can log several records for one assistant message.
            if assistant_id and message["id"] == assistant_id:
                messages[-1]["content"].extend(message["content"])
            else:
                messages.append({"role": "assistant", "content": list(message["content"])})
            assistant_id = message["id"]
        elif entry["type"] == "user" and not entry.get("isMeta"):
            assistant_id = None
            content = entry["message"]["content"]
            if isinstance(content, str):
                messages.append({"role": "user", "content": content})
            else:
                # Claude can mix tool results and user text in one user record.
                # Keep the results in history without counting them as user queries.
                results = [block for block in content if block["type"] == "tool_result"]
                if results:
                    messages.append({"role": "tool", "content": results})
                query = [block for block in content if block["type"] != "tool_result"]
                if query:
                    messages.append({"role": "user", "content": query})
    return messages


def assistant_text(message: dict) -> str:
    content = message["content"]
    if isinstance(content, str):
        return content
    return "".join(block["text"] for block in content if block.get("type") in {"text", "output_text"})
