"""Explicit recovery of interrupted, locally reviewed package transactions."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import TypedDict, cast

from .errors import SkillError
from .filesystem import MAX_BYTES, inventory, linked
from .locks import validate_lock
from .package_index import name_ok, read_json
from .types import FileHashes
from .workspace import TARGETS, destination


class RecoveryEntry(TypedDict):
    name: str
    target: str
    old: FileHashes | None
    new: FileHashes | None


def durable_new(path: Path, data: object) -> None:
    raw = (json.dumps(data, sort_keys=True, indent=2) + "\n").encode("utf-8")
    if len(raw) > MAX_BYTES:
        raise SkillError("Recovery plan exceeds 10 MiB")
    with path.open("xb") as handle:
        handle.write(raw)
        handle.flush()
        os.fsync(handle.fileno())


def transaction_path(project: Path, name: str) -> Path:
    if not re.fullmatch(r"\.agentforge-transaction-[a-zA-Z0-9_-]{1,64}", name):
        raise SkillError("Use the transaction directory name within the project")
    root = project.absolute() / name
    if linked(project) or not project.is_dir() or linked(root) or not root.is_dir():
        raise SkillError("Expected an existing nonlinked transaction in the project")
    return root


def recovery_entries(root: Path) -> list[RecoveryEntry]:
    if linked(root / "committed.json") or (root / "committed.json").exists():
        raise SkillError("Transaction is already committed; retain its backups for manual review")
    data = read_json(root / "recovery.json")
    if (
        not isinstance(data, dict)
        or set(data) != {"schema", "entries"}
        or type(data["schema"]) is not int
        or data["schema"] != 1
    ):
        raise SkillError("Invalid recovery plan")
    entries = data["entries"]
    if not isinstance(entries, list) or not 0 < len(entries) <= 400:
        raise SkillError("Invalid recovery entry count")
    seen = set()
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != {"name", "target", "old", "new"}:
            raise SkillError("Invalid recovery entry")
        name = entry["name"]
        target = entry["target"]
        name_ok(name)
        if not isinstance(target, str) or target not in TARGETS or (name, target) in seen:
            raise SkillError("Invalid or duplicate recovery target")
        seen.add((name, target))
        old, new = entry["old"], entry["new"]
        if old == new:
            raise SkillError("Recovery entry has no change")
        for files in (old, new):
            if files is not None:
                validate_lock({"schema": 1, "skills": {name: files}})
    return cast(list[RecoveryEntry], entries)


def child(root: Path, *parts: str) -> Path:
    path = root
    for part in parts:
        path = path / part
        if linked(path) or (path.exists() and not path.is_dir()):
            raise SkillError(f"Unsafe recovery directory: {path}")
    return path


def state(path: Path) -> FileHashes | None:
    return inventory(path) if path.exists() else None


def recovery_moves(
    project: Path, root: Path, entries: list[RecoveryEntry]
) -> list[tuple[Path, Path]]:
    """Review all paths and bytes before moving any directory; keep all recovered content."""
    moves = []
    for entry in reversed(entries):
        name, target, old, new = entry["name"], entry["target"], entry["old"], entry["new"]
        dest = destination(project, target, name)
        backup = child(root, "backup", target, name)
        stage = child(root, "staged", target, name)
        installed, saved, staged = state(dest), state(backup), state(stage)
        if saved is not None and saved != old:
            raise SkillError(f"Recovery backup differs from plan: {backup}")
        if staged is not None and staged != new:
            raise SkillError(f"Staged recovery content differs from plan: {stage}")
        if installed == old and saved is None:
            continue
        if old is not None and saved != old:
            raise SkillError(f"Missing original recovery backup: {dest}")
        if installed is not None:
            if installed != new or staged is not None:
                raise SkillError(f"Refusing to move unexpected installed content: {dest}")
            moves.append((dest, stage))
        if old is not None:
            moves.append((backup, dest))
    return moves


def recover(project: Path, transaction: str, apply: bool = False) -> dict[str, object]:
    """Preview or reverse a recorded interrupted operation; no files are deleted."""
    root = transaction_path(project, transaction)
    moves = recovery_moves(project, root, recovery_entries(root))
    if apply:
        for source, output in moves:
            if linked(output) or output.exists():
                raise SkillError(f"Recovery would overwrite existing content: {output}")
            output.parent.mkdir(parents=True, exist_ok=True)
            source.rename(output)
    return {
        "applied": apply,
        "transaction": str(root),
        "moves": [{"from": str(a), "to": str(b)} for a, b in moves],
    }
