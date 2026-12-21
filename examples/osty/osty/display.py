"""Human-readable output for Osty queries. Treat all logged text as literal data."""

import json
from datetime import datetime
from pathlib import Path

from rich import box
from rich.console import Console
from rich.table import Table
from rich.text import Text

STYLES = {
    "allow": "green",
    "success": "green",
    "enabled": "green",
    "complete": "green",
    "warning": "yellow",
    "incomplete": "yellow",
    "medium": "yellow",
    "block": "bold red",
    "error": "red",
    "high": "red",
    "unknown": "dim",
    "disabled": "dim",
    "ended": "dim",
    "-": "dim",
}
GAPS = {
    "unknown_turn": "events without a known turn",
    "missing_call": "results without a call",
    "missing_result": "calls without a result",
    "unreadable_record": "unreadable records",
}


def local_time(value):
    if not value:
        return None
    stamp = datetime.fromisoformat(value).astimezone()
    today = datetime.now().date()
    if stamp.date() == today:
        return stamp.strftime("%H:%M:%S")
    return stamp.strftime("%m-%d %H:%M" if stamp.year == today.year else "%Y-%m-%d %H:%M")


def cell(value):
    label = "-" if value is None or value == "" else str(value)
    return Text(label.replace("\x1b", "\\x1b"), style=STYLES.get(label, ""))


def fields(console, items):
    grid = Table.grid(padding=(0, 2), pad_edge=False)
    grid.add_column(style="dim", justify="right")
    grid.add_column(overflow="fold")
    for key, value in items:
        grid.add_row(key, cell(value))
    console.print(grid)


def table(console, headings, rows, minimum=60):
    if console.width < minimum:
        for index, row in enumerate(rows):
            if index:
                console.print()
            fields(console, zip(headings, row))
        return
    view = Table(
        box=box.SIMPLE_HEAD,
        pad_edge=False,
        show_edge=False,
        header_style="bold",
        border_style="dim",
        padding=(0, 1),
    )
    for name in headings:
        numeric = name in {"#", "TURN", "TURNS", "EVENTS", "RISKS"}
        view.add_column(
            name,
            justify="right" if numeric else "left",
            no_wrap=name in {"TIME", "ACTIVE", "ACTION", "RESULT", "STATE", "RISK"},
            overflow="ellipsis" if name in {"SESSION", "TOOL"} else "fold",
        )
    for row in rows:
        view.add_row(*map(cell, row))
    console.print(view)


def messages(row):
    notes = list(row["blocks"].values())
    if row["reason"] and not notes:
        notes.append(row["reason"])
    if notes and row["warnings"]:
        notes = [f"Block    {note}" for note in notes]
        notes.extend(f"Warning  {note}" for note in row["warnings"].values())
    else:
        notes.extend(row["warnings"].values())
    return "\n".join(dict.fromkeys(notes))


def overview(console, command, rows):
    status = command == "status"
    headings = ["ACTIVE", "SOURCE", "SESSION"]
    headings += ["ACTIVITY", "ACTION", "RISK", "STATE"] if status else ["TURNS", "EVENTS", "STATE"]
    body, notes = [], []
    short = False
    for row in rows:
        sid = row["session_id"]
        if console.width < 105 and len(sid) > 14:
            sid = sid[:8] + "…" + sid[-4:]
            short = True
        line = [local_time(row["at"]), row["source"], sid]
        if status:
            risk = row["last_risk"]
            line += [
                row.get("tool_name") or row["kind"].replace("_", " "),
                row["action"],
                risk["action"] if risk else None,
            ]
            if risk:
                notes.append((sid, f"{local_time(risk['at'])}  {risk['action']}  {messages(risk)}"))
        else:
            line += [row["turns"], row["events"]]
        body.append([*line, row["state"]])
    table(console, headings, body, 79 if status else 64)
    console.print(f"{len(rows)} session{'s' if len(rows) != 1 else ''}", style="dim")
    if short:
        console.print("Use --json for full session IDs.", style="dim")
    if notes:
        console.print("Last risk", style="bold")
        fields(console, notes)


def trace(console, rows, full):
    fields(
        console,
        [
            ("Session", rows[0]["session_id"]),
            ("Source", ", ".join(dict.fromkeys(r["source"] for r in rows))),
        ],
    )
    body, details = [], []
    multiple = len({r["source"] for r in rows}) > 1
    for number, row in enumerate(rows, 1):
        event = row["kind"].replace("_", " ").capitalize()
        if multiple:
            event = f"{row['source']} · {event}"
        body.append(
            [
                number,
                local_time(row["at"]),
                row["turn"],
                event,
                row.get("tool_name"),
                row["action"],
                row.get("result"),
            ]
        )
        if note := messages(row):
            details.append((f"#{number}", note))
        if full:
            for key, label in (("tool_call", "Call"), ("response", "Result")):
                if key in row:
                    value = row[key]
                    text = (
                        value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=2)
                    )
                    details.append((f"#{number} {label}", text or '""'))
    table(console, ["#", "TIME", "TURN", "EVENT", "TOOL", "ACTION", "RESULT"], body, 65)
    blocked = sum(r["action"] == "block" for r in rows)
    warnings = sum(r["action"] == "warning" for r in rows)
    console.print(f"Events {len(rows)}  ·  Blocked {blocked}  ·  Warnings {warnings}", style="dim")
    if details:
        console.print()
        fields(console, details)


def short_path(path):
    home = str(Path.home()) + "/"
    return "~/" + path[len(home) :] if path.startswith(home) else path


def skills(console, args, data):
    if args.operation == "list":
        if args.disabled:
            table(
                console, ["RESTORE ID", "ORIGINAL PATH"], [(r["id"], short_path(r["path"])) for r in data]
            )
        else:
            body = []
            for row in data:
                check = row.get("last_check", {})
                state = ("complete" if check["complete"] else "incomplete") if check else None
                body.append(
                    [
                        row["name"],
                        "enabled",
                        local_time(check.get("at")),
                        state,
                        check.get("risks"),
                        short_path(row["path"]),
                    ]
                )
            table(console, ["NAME", "STATE", "CHECKED", "COVERAGE", "RISKS", "PATH"], body, 70)
    elif args.operation == "check":
        for report in data:
            console.print(Text(short_path(report["path"]), style="bold"))
            fields(
                console,
                [
                    ("Coverage", "complete" if report["complete"] else "incomplete"),
                    ("Risks", report["risks"]),
                    ("Reviewed", ", ".join(report["reviewed"])),
                ],
            )
            for finding in report["findings"]:
                location = finding["file"]
                if finding["lines"]:
                    location += ":" + "-".join(map(str, finding["lines"]))
                fields(
                    console,
                    [
                        ("Severity", finding["severity"]),
                        ("File", location),
                        ("Rule", finding["rule"]),
                        ("Reason", finding["reason"]),
                    ],
                )
            for name, why in report["skipped"].items():
                fields(console, [("Skipped", f"{name} ({why})")])
    else:
        items = [("State", "enabled" if data["enabled"] else "disabled")]
        for key in ("name", "description", "path", "link", "metadata", "id", "backup"):
            if key in data:
                items.append((key.capitalize(), data[key]))
        if check := data.get("last_check"):
            items += [
                ("Last check", local_time(check["at"])),
                ("Risks", check["risks"]),
                ("Coverage", "complete" if check["complete"] else "incomplete"),
            ]
        fields(console, items)


def render(args, data):
    console = Console(markup=False, highlight=False)
    if not data:
        console.print("No records.", style="dim")
    elif args.command == "logs":
        action = "Removed" if data["cleared"] else "Would remove"
        console.print(f"{action} {data['files']} log files.")
        if not data["cleared"]:
            console.print("Use osty logs clear --yes to confirm.", style="dim")
    elif args.command == "skill":
        skills(console, args, data)
    else:
        if args.command == "trace":
            trace(console, data, args.full)
        else:
            overview(console, args.command, data)
        gaps = sorted({gap for row in data for gap in row["gaps"]})
        if gaps:
            console.print(Text("Gaps · " + ", ".join(GAPS.get(g, g) for g in gaps), style="yellow"))
