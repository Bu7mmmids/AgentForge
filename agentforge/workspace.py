"""Plan and reconcile project-local skill directories."""

from __future__ import annotations

import os
import shutil
from collections.abc import Iterable
from pathlib import Path

from .errors import SkillError
from .filesystem import (
    NAME,
    executable_bits,
    immediate_entries,
    inventory,
    linked,
    validate_relative_path,
)
from .skills import manifest
from .types import Diff, FileHashes, SkillLock

TARGETS = {"codex": ".agents/skills", "claude": ".claude/skills"}


def destination(project: Path, target: str, name: str) -> Path:
    """Construct a project-local destination, including for direct Python callers."""
    if target not in TARGETS:
        raise SkillError(f"Unknown target: {target!r}; choose codex or claude")
    if name:
        if len(name) > 64 or not NAME.fullmatch(name):
            raise SkillError(f"Invalid skill name: {name!r}")
        validate_relative_path(name)
    project = project.absolute()
    if not project.is_dir() or linked(project):
        raise SkillError(f"Project must be an existing regular directory: {project}")
    current = project
    for part in (*TARGETS[target].split("/"), name):
        current = current / part
        if linked(current):
            raise SkillError(f"Refusing linked destination: {current}")
        if current.exists() and not current.is_dir():
            raise SkillError(f"Destination component is not a directory: {current}")
    return current


def compare(source: FileHashes, dest: Path) -> Diff:
    if not dest.exists():
        return {"status": "missing", "added": sorted(source), "removed": [], "changed": []}
    installed = inventory(dest)
    added = sorted(source.keys() - installed.keys())
    removed = sorted(installed.keys() - source.keys())
    changed = sorted(k for k in source.keys() & installed.keys() if source[k] != installed[k])
    return {
        "status": "drift" if added or removed or changed else "identical",
        "added": added,
        "removed": removed,
        "changed": changed,
    }


def install(
    source: Path,
    project: Path,
    targets: Iterable[str],
    apply: bool = False,
    profile: str = "portable",
) -> list[dict[str, str]]:
    info = manifest(source, profile)
    plan = []
    for target in targets:
        dest = destination(project, target, info["name"])
        diff = compare(info["files"], dest)
        if diff["status"] == "drift":
            raise SkillError(f"Existing skill differs; no overwrite: {dest}")
        plan.append((dest, diff["status"]))
    if apply:
        created = []
        try:
            for dest, status in plan:
                if status == "missing":
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.mkdir(exist_ok=False)
                    created.append(dest)
                    shutil.copytree(source, dest, dirs_exist_ok=True)
                    if inventory(dest) != info["files"]:
                        raise SkillError("Copied contents differ from inspected files")
        except Exception:
            for dest in reversed(created):
                shutil.rmtree(dest)
            raise
    return [
        {
            "destination": str(dest),
            "status": ("installed" if apply else "would-install")
            if status == "missing"
            else "unchanged",
        }
        for dest, status in plan
    ]


def list_installed(project: Path, targets: Iterable[str]) -> dict[str, list[dict[str, str]]]:
    """List installed project-local directories without inspecting skill contents."""
    result: dict[str, list[dict[str, str]]] = {}
    for target in targets:
        root = destination(project, target, "").absolute()
        result[target] = []
        if not root.exists():
            continue
        for item in immediate_entries(root):
            if linked(item):
                status = "unsupported-link"
            elif not item.is_dir():
                status = "unsupported-entry"
            else:
                try:
                    if len(item.name) > 64 or not NAME.fullmatch(item.name):
                        raise SkillError("Unsupported skill name")
                    validate_relative_path(item.name)
                except SkillError:
                    status = "unsupported-name"
                else:
                    status = (
                        "missing-or-unsupported-manifest"
                        if linked(item / "SKILL.md") or not (item / "SKILL.md").is_file()
                        else "present"
                    )
            result[target].append({"name": item.name, "path": str(item), "status": status})
    return result


def require_permission_support(data: SkillLock) -> None:
    if "executable" in data and os.name != "posix":
        raise SkillError("Executable-bit locks require a POSIX filesystem")


def compare_locked(data: SkillLock, name: str, dest: Path) -> Diff:
    files = data["skills"][name]
    result = compare(files, dest)
    if result["status"] == "identical" and "executable" in data:
        actual = executable_bits(dest, files)
        changed = sorted(
            rel for rel, flag in data["executable"][name].items() if actual[rel] != flag
        )
        if changed:
            result["status"] = "drift"
            result["changed"] = changed
    return result


def verify_lock(
    data: SkillLock, project: Path, targets: Iterable[str], strict: bool = False
) -> dict[str, dict[str, Diff]]:
    require_permission_support(data)
    result = {}
    for target in targets:
        expected = data["skills"]
        entries = {
            name: compare_locked(data, name, destination(project, target, name))
            for name in sorted(expected)
        }
        if strict:
            # destination() validates every existing component without following links.
            root = destination(project, target, next(iter(expected))).parent
            if root.exists():
                for item in immediate_entries(root):
                    if item.name not in expected:
                        # Never enumerate, hash, or execute an unlisted entry.
                        entries[item.name] = {
                            "status": "unlisted",
                            "added": [],
                            "removed": [],
                            "changed": [],
                        }
        result[target] = entries
    return result


def sync_lock(
    data: SkillLock, sources: Path, project: Path, targets: Iterable[str], apply: bool = False
) -> list[dict[str, str]]:
    """Preview or restore an approved inventory from local skill source folders."""
    require_permission_support(data)
    targets = tuple(targets)
    if linked(sources) or not sources.is_dir():
        raise SkillError("Source root must be an existing, regular, nonlinked directory")
    plan = []
    # Complete the source and destination preflight before any project writes.
    for name, files in sorted(data["skills"].items()):
        source = sources / name
        if compare_locked(data, name, source)["status"] != "identical":
            raise SkillError(f"Local source differs from the approved inventory: {name}")
        for target in targets:
            dest = destination(project, target, name)
            status = compare_locked(data, name, dest)["status"]
            if status == "drift":
                raise SkillError(f"Existing skill differs; no overwrite: {dest}")
            plan.append((name, target, source, dest, files, status))
    if apply:
        created = []
        try:
            for name, _target, source, dest, _files, status in plan:
                if status == "missing":
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.mkdir(exist_ok=False)
                    created.append(dest)
                    shutil.copytree(source, dest, dirs_exist_ok=True)
                    if compare_locked(data, name, dest)["status"] != "identical":
                        raise SkillError(
                            f"Copied contents differ from the approved inventory: {name}"
                        )
        except Exception:
            # Only remove skill directories created by this invocation.
            # Parent layout directories may remain; existing skills are never removed.
            for dest in reversed(created):
                shutil.rmtree(dest)
            raise
    return [
        {
            "skill": name,
            "target": target,
            "destination": str(dest),
            "status": ("installed" if apply else "would-install")
            if status == "missing"
            else "unchanged",
        }
        for name, target, source, dest, files, status in plan
    ]
