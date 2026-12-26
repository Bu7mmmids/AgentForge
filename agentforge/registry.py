"""Explicit, content-pinned registry bundles. No implicit network or skill execution."""

from __future__ import annotations

import argparse
import base64
import binascii
import hashlib
import json
import re
import shutil
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, NoReturn, cast

from .errors import SkillError
from .filesystem import MAX_BYTES, immediate_entries, linked, read_bounded
from .locks import unique_json_fields, validate_lock, write_json
from .package_index import metadata, name_ok, require_map, resolve, version_ok
from .skills import manifest
from .types import BundleEntry, BundleFile, BundleRecords, PackageMetadata

MAX_RECORDS = 100
REPO = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,38}/[A-Za-z0-9_][A-Za-z0-9_.-]{0,99}\Z")
HEX = re.compile(r"[0-9a-f]{64}\Z")
COMMIT = re.compile(r"[0-9a-f]{40}\Z")


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def parse_bundle(raw: bytes) -> BundleRecords:
    if len(raw) > MAX_BYTES:
        raise SkillError("Registry bundle exceeds 10 MiB")
    try:
        obj = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_json_fields)
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise SkillError("Invalid registry bundle JSON") from exc
    if (
        not isinstance(obj, dict)
        or set(obj) != {"schema", "entries"}
        or type(obj["schema"]) is not int
        or obj["schema"] != 1
        or not isinstance(obj["entries"], list)
        or not 0 < len(obj["entries"]) <= MAX_RECORDS
    ):
        raise SkillError("Expected registry bundle schema 1 with 1–100 package versions")
    records: BundleRecords = {}
    for entry in obj["entries"]:
        if not isinstance(entry, dict) or set(entry) != {
            "name",
            "version",
            "requires",
            "profile",
            "files",
        }:
            raise SkillError("Invalid registry bundle entry")
        name, version = entry["name"], entry["version"]
        name_ok(name)
        version_ok(version)
        require_map(entry["requires"])
        if entry["profile"] not in ("portable", "standard") or (name, version) in records:
            raise SkillError("Duplicate package version or unknown profile")
        files = entry["files"]
        if not isinstance(files, dict):
            raise SkillError("Expected registry file mapping")
        hashes = {}
        total = 0
        for path, item in files.items():
            if (
                not isinstance(item, dict)
                or set(item) != {"sha256", "data"}
                or not isinstance(item["data"], str)
            ):
                raise SkillError("Invalid bundle file")
            try:
                payload = base64.b64decode(item["data"], validate=True)
            except (ValueError, binascii.Error) as exc:
                raise SkillError("Invalid bundle file encoding") from exc
            total += len(payload)
            if total > MAX_BYTES or digest(payload) != item["sha256"]:
                raise SkillError("Registry file checksum or size mismatch")
            hashes[path] = item["sha256"]
        validate_lock({"schema": 1, "skills": {name: hashes}})
        records[name, version] = cast(BundleEntry, entry)
    validate_bundle_dependencies(records)
    return records


def validate_bundle_dependencies(records: BundleRecords) -> None:
    """Check each root independently because a bundle may contain many versions."""
    for entry in records.values():
        for name, version in entry["requires"].items():
            if (name, version) not in records:
                raise SkillError("Bundle dependency missing: " + name)
    for root in records:
        validate_dependency_root(records, root)


def validate_dependency_root(records: BundleRecords, root: tuple[str, str]) -> None:
    chosen: dict[str, str] = {}
    active: set[str] = set()

    def visit(key: tuple[str, str]) -> None:
        name, version = key
        if name in active or (name in chosen and chosen[name] != version):
            raise SkillError("Bundle dependency cycle or conflict: " + name)
        if name in chosen:
            return
        chosen[name] = version
        active.add(name)
        for dep in records[key]["requires"].items():
            visit(dep)
        active.remove(name)

    visit(root)


def load_bundle(path: Path) -> BundleRecords:
    if linked(path) or not path.is_file() or path.stat().st_size > MAX_BYTES:
        raise SkillError("Expected a bounded, nonlinked registry bundle file")
    return parse_bundle(read_bounded(path, MAX_BYTES, "Registry bundle exceeds 10 MiB"))


def make_bundle(registry: Path) -> bytes:
    entries: list[BundleEntry] = []
    encoded_total = 0
    for name_dir in immediate_entries(registry):
        if linked(name_dir):
            raise SkillError("Linked registry entries are not supported")
        if not name_dir.is_dir():
            continue
        name_ok(name_dir.name)
        for version_dir in immediate_entries(name_dir):
            if linked(version_dir) or not version_dir.is_dir():
                raise SkillError("Invalid registry version directory")
            source, meta = metadata(registry, name_dir.name, version_dir.name)
            info = manifest(source, meta["profile"])
            files: dict[str, BundleFile] = {}
            for path, expected in info["files"].items():
                payload = read_bounded(
                    source / path, MAX_BYTES, "Registry source file exceeds 10 MiB"
                )
                if digest(payload) != expected:
                    raise SkillError("Source changed while producing bundle")
                encoded = base64.b64encode(payload).decode("ascii")
                encoded_total += len(encoded) + len(path.encode("utf-8")) + 100
                if encoded_total > MAX_BYTES:
                    raise SkillError("Registry bundle exceeds 10 MiB")
                files[path] = {"sha256": expected, "data": encoded}
            entries.append({**meta, "files": files})
            if len(entries) > MAX_RECORDS:
                raise SkillError("Registry contains more than 100 versions")
    raw = (json.dumps({"schema": 1, "entries": entries}, sort_keys=True, indent=2) + "\n").encode(
        "utf-8"
    )
    parse_bundle(raw)
    return raw


def safe_parent(path: Path) -> None:
    # Guard every existing ancestor, not just the immediate directory.
    parent = path.absolute().parent
    if not parent.is_dir() or any(linked(part) for part in (parent, *parent.parents)):
        raise SkillError("Output parent must be an existing nonlinked directory")
    if linked(path) or path.exists():
        raise SkillError("Output already exists")


def write_new(path: Path, raw: bytes) -> None:
    safe_parent(path)
    with path.open("xb") as handle:
        handle.write(raw)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(
        self, req: urllib.request.Request, fp: Any, code: int, msg: str, headers: Any, newurl: str
    ) -> NoReturn:
        raise SkillError("Registry redirects are not allowed")


def fetch_bundle(repo: str, commit: str, expected: str, output: Path) -> BundleRecords:
    """Fetch only a fixed raw GitHub path at an explicit immutable commit."""
    if not REPO.fullmatch(repo) or not COMMIT.fullmatch(commit) or not HEX.fullmatch(expected):
        raise SkillError(
            "Use owner/repo, a 40-character lowercase commit SHA and a 64-character SHA-256"
        )
    safe_parent(output)
    url = f"https://raw.githubusercontent.com/{repo}/{commit}/registry/bundle.json"
    request = urllib.request.Request(
        url, headers={"Accept": "application/json", "User-Agent": "AgentForge"}
    )
    try:
        # No credentials, no redirect, HTTPS certificate verification from urllib defaults.
        with urllib.request.build_opener(NoRedirect()).open(request, timeout=20) as response:
            raw = response.read(MAX_BYTES + 1)
    except (urllib.error.URLError, TimeoutError) as exc:
        raise SkillError(f"Registry download failed: {exc}") from exc
    if len(raw) > MAX_BYTES or digest(raw) != expected:
        raise SkillError("Downloaded bundle differs from the pinned SHA-256")
    records = parse_bundle(raw)
    write_new(output, raw)
    return records


def catalog_bundle(records: BundleRecords) -> list[PackageMetadata]:
    return [bundle_metadata(entry) for _, entry in sorted(records.items())]


def bundle_metadata(entry: BundleEntry) -> PackageMetadata:
    return {
        "name": entry["name"],
        "version": entry["version"],
        "requires": entry["requires"],
        "profile": entry["profile"],
    }


def unpack_bundle(
    records: BundleRecords, output: Path, apply: bool = False
) -> list[PackageMetadata]:
    # Treat direct library calls like CLI inputs: validate paths and hashes before
    # creating any directories, rather than relying on the caller to parse first.
    raw = json.dumps(
        {"schema": 1, "entries": list(records.values())}, ensure_ascii=False, separators=(",", ":")
    ).encode("utf-8")
    validated = parse_bundle(raw)
    if validated != records:
        raise SkillError("Registry record keys do not match reviewed package metadata")
    records = validated
    safe_parent(output)
    report = catalog_bundle(records)
    if not apply:
        return report
    output.mkdir()  # exclusive creation; never modify an existing registry
    try:
        for (name, version), entry in sorted(records.items()):
            root = output / name / version
            source = root / name
            source.mkdir(parents=True)
            write_json(bundle_metadata(entry), root / "package.json")
            for rel, item in entry["files"].items():
                file = source / rel
                file.parent.mkdir(parents=True, exist_ok=True)
                with file.open("xb") as handle:
                    handle.write(base64.b64decode(item["data"], validate=True))
            info = manifest(source, entry["profile"])
            if info["files"] != {p: v["sha256"] for p, v in entry["files"].items()}:
                raise SkillError("Unpacked content differs from registry bundle")
        for name, version in records:
            resolve(output, [f"{name}@{version}"])
    except Exception:
        shutil.rmtree(output)
        raise
    return report


def add_registry_parser(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    p = sub.add_parser(
        "registry", help="Publish, inspect and explicitly fetch pinned GitHub registry bundles"
    )
    commands = p.add_subparsers(dest="registry_command", required=True)
    pack = commands.add_parser("pack", help="Build a deterministic bundle from a local registry")
    pack.add_argument("--registry", type=Path, required=True)
    pack.add_argument("--output", type=Path, required=True)
    fetch = commands.add_parser(
        "fetch", help="Download a verified bundle only; does not install skills"
    )
    fetch.add_argument("--repo", required=True)
    fetch.add_argument("--commit", required=True)
    fetch.add_argument("--sha256", required=True)
    fetch.add_argument("--output", type=Path, required=True)
    inspect = commands.add_parser("inspect", help="List bundle package versions and dependencies")
    inspect.add_argument("bundle", type=Path)
    unpack = commands.add_parser("unpack", help="Preview or extract a new local registry")
    unpack.add_argument("bundle", type=Path)
    unpack.add_argument("--output", type=Path, required=True)
    unpack.add_argument("--apply", action="store_true")


def registry_command(args: argparse.Namespace) -> int:
    if args.registry_command == "pack":
        raw = make_bundle(args.registry)
        write_new(args.output, raw)
        write_json({"sha256": digest(raw), "bytes": len(raw)})
    elif args.registry_command == "fetch":
        write_json(catalog_bundle(fetch_bundle(args.repo, args.commit, args.sha256, args.output)))
    elif args.registry_command == "inspect":
        write_json(catalog_bundle(load_bundle(args.bundle)))
    else:
        write_json(
            {
                "applied": args.apply,
                "entries": unpack_bundle(load_bundle(args.bundle), args.output, args.apply),
            }
        )
    return 0
