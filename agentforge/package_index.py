"""Exact version resolution and validation of reviewed package locks."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from pathlib import Path
from typing import Any, cast

from .errors import SkillError
from .filesystem import (
    MAX_BYTES,
    NAME,
    immediate_entries,
    linked,
    read_bounded,
    validate_relative_path,
)
from .locks import unique_json_fields, validate_lock
from .skills import manifest
from .types import (
    PackageLock,
    PackageMetadata,
    PackageSet,
)

VERSION = re.compile(r"(?:0|[1-9][0-9]{0,5})\.(?:0|[1-9][0-9]{0,5})\.(?:0|[1-9][0-9]{0,5})\Z")
MAX_PACKAGES = 100


def name_ok(name: object) -> None:
    if not isinstance(name, str) or len(name) > 64 or not NAME.fullmatch(name):
        raise SkillError(f"Invalid package name: {name!r}")
    validate_relative_path(name)


def version_ok(version: object) -> None:
    if not isinstance(version, str) or not VERSION.fullmatch(version):
        raise SkillError(f"Expected exact numeric MAJOR.MINOR.PATCH version: {version!r}")


def require_map(value: object) -> dict[str, str]:
    if not isinstance(value, dict) or len(value) > MAX_PACKAGES:
        raise SkillError("Dependencies must be a mapping of names to exact versions")
    for name, version in value.items():
        name_ok(name)
        version_ok(version)
    return cast(dict[str, str], value)


def read_json(path: Path, limit: int = MAX_BYTES) -> Any:
    if linked(path) or not path.is_file() or path.stat().st_size > limit:
        raise SkillError(f"Expected a bounded, regular JSON file: {path}")
    try:
        raw = read_bounded(path, limit, f"JSON file exceeds size limit: {path}")
        return json.loads(raw.decode("utf-8"), object_pairs_hook=unique_json_fields)
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise SkillError(f"Invalid JSON file: {path}") from exc


def package_path(registry: Path, name: str, version: str) -> Path:
    name_ok(name)
    version_ok(version)
    root = registry.absolute()
    for path in (root, root / name, root / name / version):
        if linked(path) or not path.is_dir():
            raise SkillError(f"Missing or unsupported package directory: {path}")
    return root / name / version


def metadata(registry: Path, name: str, version: str) -> tuple[Path, PackageMetadata]:
    root = package_path(registry, name, version)
    data = read_json(root / "package.json", 65536)
    if (
        not isinstance(data, dict)
        or set(data) != {"name", "version", "requires", "profile"}
        or data["name"] != name
        or data["version"] != version
        or data["profile"] not in ("portable", "standard")
    ):
        raise SkillError(f"Invalid package metadata: {root}")
    require_map(data["requires"])
    return root / name, cast(PackageMetadata, data)


def resolve(registry: Path, requests: Iterable[str]) -> PackageLock:
    """Resolve exact versions and dependencies; reject conflicts/cycles."""
    if linked(registry) or not registry.is_dir():
        raise SkillError("Registry must be an existing nonlinked directory")
    packages: PackageSet = {}
    active: set[str] = set()

    def visit(name: str, version: str) -> None:
        name_ok(name)
        version_ok(version)
        if name in active:
            raise SkillError(f"Dependency cycle at {name}")
        if name in packages:
            if packages[name]["version"] != version:
                raise SkillError(f"Conflicting versions for {name}")
            return
        if len(packages) + len(active) >= MAX_PACKAGES:
            raise SkillError("Package selection exceeds 100 packages")
        active.add(name)
        source, data = metadata(registry, name, version)
        for dep, required in sorted(data["requires"].items()):
            visit(dep, required)
        info = manifest(source, data["profile"])
        packages[name] = {
            "version": version,
            "requires": data["requires"],
            "profile": data["profile"],
            "files": info["files"],
        }
        active.remove(name)

    for request in requests:
        name, sep, version = request.partition("@")
        if not sep:
            raise SkillError("Use NAME@MAJOR.MINOR.PATCH")
        visit(name, version)
    return {"schema": 1, "packages": dict(sorted(packages.items()))}


def load_package_lock(path: Path) -> PackageSet:
    data = read_json(path)
    if (
        not isinstance(data, dict)
        or set(data) != {"schema", "packages"}
        or type(data["schema"]) is not int
        or data["schema"] != 1
        or not isinstance(data["packages"], dict)
        or len(data["packages"]) > MAX_PACKAGES
    ):
        raise SkillError("Unsupported package lock schema")
    packages = cast(PackageSet, data["packages"])
    for name, entry in packages.items():
        name_ok(name)
        if (
            not isinstance(entry, dict)
            or set(entry) != {"version", "requires", "profile", "files"}
            or entry["profile"] not in ("portable", "standard")
        ):
            raise SkillError(f"Invalid package entry: {name}")
        version_ok(entry["version"])
        require_map(entry["requires"])
        validate_lock({"schema": 1, "skills": {name: entry["files"]}})
    active: set[str] = set()
    complete: set[str] = set()

    def check(name: str) -> None:
        if name in active:
            raise SkillError(f"Dependency cycle at {name}")
        if name in complete:
            return
        active.add(name)
        for dep, version in packages[name]["requires"].items():
            if dep not in packages or packages[dep]["version"] != version:
                raise SkillError(f"Missing or conflicting locked dependency: {dep}")
            check(dep)
        active.remove(name)
        complete.add(name)

    for name in packages:
        check(name)
    return packages


def package_versions(registry: Path, name: str) -> list[str]:
    name_ok(name)
    if linked(registry) or not registry.is_dir():
        raise SkillError("Registry must be an existing nonlinked directory")
    versions = []
    for path in immediate_entries(registry / name):
        if not linked(path) and path.is_dir() and VERSION.fullmatch(path.name):
            metadata(registry, name, path.name)
            versions.append(path.name)
    return sorted(versions, key=lambda v: tuple(map(int, v.split("."))))
