"""Skill lockfile encoding, validation and bounded file I/O."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from pathlib import Path
from typing import Any, cast

from .errors import SkillError
from .filesystem import (
    MAX_BYTES,
    MAX_ENTRIES,
    NAME,
    executable_bits,
    linked,
    read_bounded,
    register_path,
    validate_relative_path,
)
from .skills import manifest
from .types import SkillLock


def build_lock(
    sources: Iterable[Path], profile: str = "portable", permissions: bool = False
) -> SkillLock:
    skills = {}
    executable = {}
    for source in sources:
        info = manifest(source, profile)
        if info["name"] in skills:
            raise SkillError(f"Duplicate skill: {info['name']}")
        skills[info["name"]] = info["files"]
        if permissions:
            executable[info["name"]] = executable_bits(source, info["files"])
    if not skills:
        raise SkillError("At least one skill is required")
    lock: SkillLock = {"schema": 1, "skills": skills}
    if permissions:
        lock["schema"] = 2
        lock["executable"] = executable
    # Count the worst-case line endings used by the CLI on Windows.
    serialized = json.dumps(lock, indent=2, sort_keys=True).replace("\n", "\r\n") + "\r\n"
    if len(serialized.encode("utf-8")) > MAX_BYTES:
        raise SkillError("Generated lockfile would exceed the 10 MiB size limit")
    return lock


def unique_json_fields(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise SkillError(f"Duplicate lock field: {key}")
        result[key] = value
    return result


def load_lock(path: Path) -> SkillLock:
    if linked(path) or not path.is_file():
        raise SkillError("Lockfile must be an existing, regular, nonlinked file")
    if path.stat().st_size > MAX_BYTES:
        raise SkillError("Lockfile exceeds 10 MiB")
    try:
        raw = read_bounded(path, MAX_BYTES, "Lockfile exceeds 10 MiB")
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_json_fields)
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise SkillError("Invalid UTF-8 JSON lockfile") from exc
    return validate_lock(data)


def validate_lock(data: object) -> SkillLock:
    if (
        not isinstance(data, dict)
        or type(data.get("schema")) is not int
        or data["schema"] not in (1, 2)
        or set(data)
        != ({"schema", "skills"} if data["schema"] == 1 else {"schema", "skills", "executable"})
    ):
        raise SkillError("Unsupported lockfile schema")
    skills = data["skills"]
    if not isinstance(skills, dict) or not skills:
        raise SkillError("Expected a nonempty skills mapping")
    for name, files in skills.items():
        if not isinstance(name, str) or len(name) > 64 or not NAME.fullmatch(name):
            raise SkillError(f"Invalid locked skill name: {name}")
        validate_relative_path(name)
        if not isinstance(files, dict) or "SKILL.md" not in files:
            raise SkillError(f"Missing locked manifest: {name}")
        if len(files) > MAX_ENTRIES:
            raise SkillError("Locked skill exceeds the maximum entry count")
        seen: dict[str, str] = {}
        for rel, digest in files.items():
            if not isinstance(rel, str):
                raise SkillError("Lock paths must be strings")
            parts = validate_relative_path(rel)
            register_path(parts, seen)
            if any("/".join(parts[:length]) in files for length in range(1, len(parts))):
                raise SkillError(f"Lockfile path has a file as a parent: {rel!r}")
            if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
                raise SkillError(f"Invalid SHA-256 digest: {rel}")
    if data["schema"] == 2:
        modes = data["executable"]
        if not isinstance(modes, dict) or set(modes) != set(skills):
            raise SkillError("Executable inventory must match locked skills")
        for name, flags in modes.items():
            if (
                not isinstance(flags, dict)
                or set(flags) != set(skills[name])
                or any(type(flag) is not bool for flag in flags.values())
            ):
                raise SkillError(
                    "Executable inventory must contain a boolean for every locked file"
                )
    return cast(SkillLock, data)


def write_json(data: object, output: Path | None = None) -> None:
    serialized = json.dumps(data, indent=2, sort_keys=True) + "\n"
    if len(serialized.replace("\n", "\r\n").encode("utf-8")) > MAX_BYTES:
        raise SkillError("Generated JSON exceeds the 10 MiB size limit")
    if output is None:
        print(serialized, end="")
        return
    # Exclusive creation; never truncate an existing file or link.
    handle = output.open("xb")
    try:
        with handle:
            handle.write(serialized.encode("utf-8"))
    except OSError:
        output.unlink()
        raise
