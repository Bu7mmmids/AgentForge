"""Bounded filesystem inspection and cross-platform path validation."""

from __future__ import annotations

import hashlib
import os
import re
import stat
import unicodedata
from pathlib import Path

from .errors import SkillError
from .types import FileHashes

NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
MAX_BYTES = 10 * 1024 * 1024
MAX_ENTRIES = 10000
RESERVED = re.compile(r"(?:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])\Z", re.IGNORECASE)


def linked(path: Path) -> bool:
    """Reject symbolic links and Windows reparse points without following them."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0)
        & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    )


def validate_relative_path(rel: str) -> list[str]:
    parts = rel.split("/")
    if len(rel) > 1024 or len(parts) > 64:
        raise SkillError("Relative path exceeds the 1,024-character or 64-component limit")
    for part in parts:
        if (
            part in {"", ".", ".."}
            or part.endswith((" ", "."))
            or any(c in '<>:"\\|?*' or ord(c) < 32 or 0xD800 <= ord(c) <= 0xDFFF for c in part)
            or RESERVED.fullmatch(part.split(".")[0].rstrip(" "))
        ):
            raise SkillError(f"Nonportable relative path: {rel!r}")
        if len(part.encode("utf-16-le")) // 2 > 255:
            raise SkillError("Path component exceeds 255 UTF-16 code units")
    return parts


def register_path(parts: list[str], seen: dict[str, str]) -> None:
    """Detect case/normalization collisions at every path component."""
    for length in range(1, len(parts) + 1):
        actual = "/".join(parts[:length])
        key = unicodedata.normalize("NFC", actual).casefold()
        if key in seen and seen[key] != actual:
            raise SkillError(
                f"Potential cross-platform path collision: {actual!r} and {seen[key]!r}"
            )
        seen[key] = actual


def read_bounded(path: Path, limit: int, error: str) -> bytes:
    """Limit actual reads as well as preflight sizes; reject nonregular files."""
    if linked(path) or not path.is_file():
        raise SkillError(f"Expected a regular nonlinked file: {path}")
    with path.open("rb") as handle:
        raw = handle.read(limit + 1)
    if len(raw) > limit:
        raise SkillError(error)
    return raw


def hash_bounded(path: Path, limit: int, error: str) -> tuple[str, int]:
    """Hash actual bytes in bounded chunks without allocating the remaining budget."""
    if linked(path) or not path.is_file():
        raise SkillError(f"Expected a regular nonlinked file: {path}")
    digest = hashlib.sha256()
    total = 0
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(min(64 * 1024, limit - total + 1))
            if not chunk:
                break
            total += len(chunk)
            if total > limit:
                raise SkillError(error)
            digest.update(chunk)
    return digest.hexdigest(), total


def inventory(root: Path) -> FileHashes:
    if linked(root) or not root.is_dir():
        raise SkillError(f"Not a regular skill directory: {root}")
    result: FileHashes = {}
    seen: dict[str, str] = {}
    total = count = 0
    # Check each directory before descent, including Windows junctions.
    stack = [(root, "")]
    while stack:
        directory, prefix = stack.pop()
        for item in directory.iterdir():
            count += 1
            if count > MAX_ENTRIES:
                raise SkillError("Skill exceeds the 10,000-entry inspection limit")
            if linked(item):
                raise SkillError(f"Symbolic links and reparse points are not supported: {item}")
            rel = prefix + item.name
            register_path(validate_relative_path(rel), seen)
            if item.is_dir():
                stack.append((item, rel + "/"))
                continue
            if not item.is_file():
                raise SkillError(f"Not a regular file: {item}")
            remaining = MAX_BYTES - total
            error = "Skill exceeds the 10 MiB inspection limit"
            if item.stat().st_size > remaining:
                raise SkillError(error)
            digest, size = hash_bounded(item, remaining, error)
            total += size
            result[rel] = digest
    return dict(sorted(result.items()))


def immediate_entries(root: Path) -> list[Path]:
    """Enumerate a bounded directory without following linked entries."""
    if linked(root) or not root.is_dir():
        raise SkillError(f"Expected an existing regular directory: {root}")
    entries: list[Path] = []
    for item in root.iterdir():
        if len(entries) >= MAX_ENTRIES:
            raise SkillError("Directory exceeds the 10,000-entry listing limit")
        entries.append(item)
    return sorted(entries, key=lambda item: item.name)


def executable_bits(root: Path, files: FileHashes) -> dict[str, bool]:
    """Portable owner-executable bit on POSIX; never claim verification on Windows."""
    if os.name != "posix":
        raise SkillError("Executable-bit locks require a POSIX filesystem")
    if inventory(root) != files:
        raise SkillError("Files differ from the reviewed inventory")
    return {rel: bool((root / rel).stat().st_mode & stat.S_IXUSR) for rel in files}
