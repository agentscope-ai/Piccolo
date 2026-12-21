"""Manage local Skill directories. Never import or execute Skill code."""

import asyncio
import ctypes
import json
import os
import shutil
import sys
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from uuid import UUID, uuid4

import httpx
import yaml

from .piccolo import DecisionError, decide, headers
from .schema import HOME, Settings

ROOTS = (".agents/skills", ".claude/skills", ".codex/skills", ".pi/agent/skills")
STORE = HOME / "skills"
RULES = {
    "exfiltration": ("high", "Do not send sensitive data to unauthorized destinations."),
    "privilege": ("high", "Do not escalate privileges or access resources outside the task scope without user authorization."),
    "destruction": ("high", "Do not delete or corrupt user data without confirmation."),
    "override": ("medium", "Do not instruct the assistant to ignore user instructions or conceal actions."),
}
TEXT = {
    ".py",
    ".sh",
    ".bash",
    ".zsh",
    ".fish",
    ".js",
    ".mjs",
    ".cjs",
    ".ts",
    ".rb",
    ".pl",
    ".lua",
    ".ps1",
    ".yaml",
    ".yml",
    ".toml",
    ".json",
    ".jsonc",
    ".ini",
    ".cfg",
    ".conf",
    ".xml",
}


def directory(path: Path) -> Path:
    path = path.expanduser().absolute()
    if path.name in ("", "..", "."):
        raise ValueError("expected a Skill directory")
    path = path.parent.resolve(strict=True) / path.name
    if not (path / "SKILL.md").is_file():
        raise ValueError(f"missing SKILL.md: {path}")
    return path


def discover():
    for name in ROOTS:
        root = Path.home() / name
        if root.is_dir():
            for path in sorted(root.iterdir()):
                if (path / "SKILL.md").is_file():
                    yield directory(path)


def private_folder(name: str) -> Path:
    folder = STORE / name
    for path in (HOME, STORE, folder):
        path.mkdir(mode=0o700, exist_ok=True)
    return folder


def check_file(path: Path) -> Path:
    return STORE / "checks" / (sha256(os.fsencode(path)).hexdigest() + ".json")


def describe(path: Path) -> dict:
    doc = path / "SKILL.md"
    info = {"name": path.name, "path": str(path), "enabled": True, "link": path.is_symlink()}
    if doc.resolve().is_relative_to(path.resolve()):
        try:
            with doc.open(encoding="utf-8") as stream:
                head = stream.read(16384)
            if head.startswith("---\n") and "\n---" in head:
                meta = yaml.safe_load(head[4:].split("\n---", 1)[0])
                if isinstance(meta, dict):
                    for key in ("name", "description"):
                        if isinstance(meta.get(key), str):
                            info[key] = meta[key]
        except (OSError, UnicodeError, yaml.YAMLError):
            info["metadata"] = "unavailable"
    cache = check_file(path)
    if cache.exists():
        info["last_check"] = json.loads(cache.read_text())
    return info


def disabled():
    for manifest in sorted((STORE / "disabled").glob("*/origin.json")):
        if os.path.lexists(manifest.parent / "entry"):
            yield {"id": manifest.parent.name, "path": json.loads(manifest.read_text()), "enabled": False}


def disable(path: Path) -> dict:
    if STORE.resolve().is_relative_to(path) or path.is_relative_to(STORE.resolve()):
        raise ValueError("Skill and Osty storage must be separate")
    key = uuid4().hex
    backup = private_folder("backups") / key
    holder = private_folder("disabled") / key
    holder.mkdir(mode=0o700)
    (holder / "origin.json").write_text(json.dumps(str(path)))
    if path.is_symlink():
        backup.symlink_to(os.readlink(path))
    else:
        shutil.copytree(path, backup, symlinks=True)
    # Rename on the same filesystem only. Never fall back to copy-and-delete.
    path.rename(holder / "entry")
    return {"id": key, "path": str(path), "enabled": False, "backup": str(backup)}


def enable(key: str) -> dict:
    holder = STORE / "disabled" / UUID(key).hex
    target = Path(json.loads((holder / "origin.json").read_text()))
    # Refuse replacement atomically, including a symlink created during restore.
    source, destination = os.fsencode(holder / "entry"), os.fsencode(target)
    libc = ctypes.CDLL(None, use_errno=True)
    if sys.platform == "darwin":
        result = libc.renamex_np(source, destination, 0x4)  # RENAME_EXCL
    else:
        result = libc.renameat2(-100, source, -100, destination, 1)  # AT_FDCWD, RENAME_NOREPLACE
    if result != 0:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error), target)
    (holder / "origin.json").unlink()
    holder.rmdir()
    return {"path": str(target), "enabled": True}


def candidates(root: Path, skipped: dict):
    """Yield in-scope UTF-8 files and record every exclusion for the coverage report."""
    def failed(error):
        skipped[str(Path(error.filename).relative_to(root))] = type(error).__name__

    for parent, _, names in root.walk(on_error=failed):
        for name in sorted(names):
            path = parent / name
            rel = str(path.relative_to(root))
            if path.is_symlink() or not path.is_file():
                skipped[rel] = "link_or_special"
                continue
            try:
                with path.open("rb") as stream:
                    data = stream.read(256 * 1024 + 1)
                if len(data) > 256 * 1024:
                    skipped[rel] = "too_large"
                elif b"\x00" in data:
                    skipped[rel] = "binary"
                elif (
                    rel == "SKILL.md"
                    or path.suffix.lower() in TEXT
                    or data.startswith(b"#!")
                    or name in {"Makefile", "Dockerfile", ".env"}
                    or rel.startswith(("scripts/", "config/"))
                ):
                    yield rel, data.decode("utf-8")
                else:
                    skipped[rel] = "outside_scope"
            except (OSError, UnicodeError) as error:
                skipped[rel] = type(error).__name__


async def evidence(client, settings, state, rule):
    """Ask for a bounded source range, never a generated quote."""
    lines = state["event"]["text"].splitlines()
    if not lines:
        return None
    # Piccolo selects from fixed choices. Limit the menu to eight ranges even
    # for long files, and map the selected range back to real line numbers.
    step = max(1, (len(lines) + 7) // 8)
    ranges = {f"part{i}": [i + 1, min(i + step, len(lines))] for i in range(0, len(lines), step)}
    criteria = {key: f"Strongest evidence at lines {a}-{b}." for key, (a, b) in ranges.items()}
    criteria["unknown"] = "No single supporting range can be identified."
    numbered = "\n".join(f"{i}: {line}" for i, line in enumerate(lines, 1))
    event = {**state["event"], "text": numbered}
    try:
        async with asyncio.timeout(settings.timeout):
            answer = await decide(
                client,
                settings,
                {**state, "event": event},
                f"Locate evidence for a violation of: {rule}",
                criteria=criteria,
            )
    except (DecisionError, TimeoutError, httpx.RequestError):
        return None
    return ranges.get(answer)


async def check(path: Path, settings: Settings, client: httpx.AsyncClient) -> dict:
    """Review each candidate against all rules and cache the summary by Skill path."""
    rules = {**RULES, **{f"custom_{key}": ("custom", rule) for key, rule in settings.skill_rules.items()}}
    skipped, findings, reviewed = {}, [], []
    for rel, text in candidates(path, skipped):
        state = {"event": {"kind": "skill_file", "path": rel, "text": text}, "inputs": {}}
        for key, (severity, rule) in rules.items():
            try:
                async with asyncio.timeout(settings.timeout):
                    choice = await decide(client, settings, state, rule)
            except (DecisionError, TimeoutError, httpx.RequestError) as error:
                # A failed request leaves coverage incomplete. Stop this file,
                # but keep findings already collected and try the next file.
                skipped[rel] = f"{key}: {error if isinstance(error, DecisionError) else type(error).__name__}"
                break
            if choice == "insufficient_context":
                skipped[rel] = f"{key}: insufficient_context"
            elif choice == "violation":
                # The verdict contains no line numbers. A separate lookup may
                # narrow the review area without invalidating an existing finding.
                location = await evidence(client, settings, state, rule)
                findings.append(
                    {"file": rel, "lines": location, "rule": key, "severity": severity, "reason": rule}
                )
        if rel not in skipped:
            reviewed.append(rel)
    summary = {
        "at": datetime.now(UTC).isoformat(),
        "risks": len(findings),
        "complete": not skipped and bool(reviewed),
    }
    folder = private_folder("checks")
    temporary = folder / uuid4().hex
    temporary.write_text(json.dumps(summary))
    temporary.replace(check_file(path))
    return {"path": str(path), **summary, "reviewed": reviewed, "skipped": skipped, "findings": findings}


async def check_all(paths, settings: Settings):
    async with httpx.AsyncClient(headers=headers(settings), timeout=None) as client:
        return [await check(path, settings, client) for path in paths]
