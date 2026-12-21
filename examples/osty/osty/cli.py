import argparse
import asyncio
import json
import sys
from pathlib import Path

import yaml
from pydantic import ValidationError

from . import history, skills
from .audit import audit
from .piccolo import DecisionError
from .schema import AUDIT_INPUTS, HOME, Settings, encode, load_settings


def register_commands(commands):
    """Register session, log, and Skill commands with a shared JSON output option."""
    def output(group, name, help_text):
        command = group.add_parser(name, help=help_text)
        command.add_argument("--json", action="store_true")
        return command

    for name in ("sessions", "status", "trace"):
        command = output(
            commands,
            name,
            {
                "sessions": "list recorded sessions",
                "status": "show latest events and known risk",
                "trace": "show one session in chronological order",
            }[name],
        )
        command.add_argument("--source")
        if name == "trace":
            command.add_argument("session")
            command.add_argument("--turn", type=int)
            command.add_argument(
                "--full", action="store_true", help="include raw tool data, possibly sensitive"
            )
            command.add_argument("--action", choices=("block", "warning", "allow"))
        else:
            command.add_argument("--session")
    logs = commands.add_parser("logs", help="manage local logs").add_subparsers(required=True)
    clear = output(logs, "clear", "preview or remove all decision logs and session records")
    clear.add_argument("--yes", action="store_true", help="delete instead of preview")
    skill = commands.add_parser("skill", help="manage Skill directories").add_subparsers(
        dest="operation", required=True
    )
    listing = output(skill, "list", "list discovered Skills")
    listing.add_argument("--disabled", action="store_true")
    output(skill, "show", "show Skill metadata").add_argument("path", type=Path)
    output(skill, "disable", "back up and move a Skill").add_argument("path", type=Path)
    output(skill, "enable", "restore a disabled Skill").add_argument("id")
    check = output(skill, "check", "send Skill text files to Piccolo for review")
    selection = check.add_mutually_exclusive_group(required=True)
    selection.add_argument("path", nargs="?", type=Path)
    selection.add_argument("--all", action="store_true")


def run_command(args):
    if args.command == "logs":
        return history.clear(args.yes)
    if args.command != "skill":
        return history.query(args)
    match args.operation:
        case "list":
            return (
                list(skills.disabled()) if args.disabled else [skills.describe(p) for p in skills.discover()]
            )
        case "show":
            return skills.describe(skills.directory(args.path))
        case "disable":
            return skills.disable(skills.directory(args.path))
        case "enable":
            return skills.enable(args.id)
        case "check":
            paths = skills.discover() if args.all else [skills.directory(args.path)]
            return asyncio.run(skills.check_all(paths, load_settings(args.config)))


def display(args, data):
    """Print complete JSON records or a command-specific terminal view."""
    if args.json:
        print(encode(data))
        return
    # Keep Rich off the hook and JSON paths.
    from .display import render

    render(args, data)


def main() -> int:
    """Parse CLI arguments, dispatch commands, and report execution errors."""
    parser = argparse.ArgumentParser(prog="osty")
    parser.add_argument("--config", type=Path, default=HOME / "config.yaml")
    parser.add_argument("--no-log", action="store_true")
    commands = parser.add_subparsers(dest="command", required=True)
    audit_command = commands.add_parser("audit", help="audit one JSON payload from stdin")
    scenes = audit_command.add_subparsers(dest="scene", required=True)
    for scene in AUDIT_INPUTS:
        scenes.add_parser(scene)
    commands.add_parser("check-config", help="validate the YAML configuration")
    schema = commands.add_parser("schema", help="print the configuration or audit input JSON Schema")
    schema.add_argument("scene", nargs="?", choices=AUDIT_INPUTS)
    commands.add_parser("event-settings", help="print the enabled events and context needs")
    register_commands(commands)
    args = parser.parse_args()

    if args.command == "schema":
        model = Settings if args.scene is None else AUDIT_INPUTS[args.scene]
        print(json.dumps(model.model_json_schema(), ensure_ascii=False, indent=2))
        return 0

    try:
        if args.command in {"sessions", "status", "trace", "logs", "skill"}:
            display(args, run_command(args))
            return 0
        config = args.config.expanduser().absolute()
        settings = load_settings(config)

        if args.command == "check-config":
            print("Configuration valid.")
        elif args.command == "event-settings":
            print(
                encode(
                    {
                        "events": {
                            model.kind: {
                                "enabled": True,
                                "history": settings.needs_history(model.kind),
                            }
                            for model in AUDIT_INPUTS.values()
                        },
                    }
                )
            )
        elif args.command == "audit":
            event = AUDIT_INPUTS[args.scene].model_validate_json(sys.stdin.read(), strict=True)
            print(encode(asyncio.run(audit(event, settings, write_log=not args.no_log))))
    except (DecisionError, OSError, ValueError, KeyError, TypeError, yaml.YAMLError) as error:
        # Validation and parser messages can echo credentials from the input.
        # Report field paths or error types without printing the rejected payload.
        if isinstance(error, ValidationError):
            fields = ", ".join(
                ".".join(map(str, issue["loc"])) for issue in error.errors(include_input=False)
            )
            print(f"osty: invalid fields: {fields}", file=sys.stderr)
        elif isinstance(error, (OSError, DecisionError)) or (
            args.command == "skill" and type(error) is ValueError
        ):
            print(f"osty: {error}", file=sys.stderr)
        else:
            print(f"osty: {type(error).__name__}", file=sys.stderr)
        return 1
    return 0
