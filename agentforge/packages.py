"""Package CLI adapter and compatibility exports."""

from __future__ import annotations

import argparse
from pathlib import Path

from .errors import SkillError
from .locks import write_json
from .package_index import (
    MAX_PACKAGES,
    VERSION,
    load_package_lock,
    metadata,
    name_ok,
    package_path,
    package_versions,
    read_json,
    require_map,
    resolve,
    version_ok,
)
from .recovery import recover
from .reporting import dashboard, verify_packages
from .transactions import reconcile
from .workspace import TARGETS

__all__ = [
    "metadata",
    "name_ok",
    "require_map",
    "resolve",
    "version_ok",
    "load_package_lock",
    "package_versions",
    "read_json",
    "package_path",
    "MAX_PACKAGES",
    "VERSION",
    "reconcile",
    "dashboard",
    "verify_packages",
    "add_package_parser",
    "package_command",
]


def add_package_parser(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    package = sub.add_parser("package", help="Resolve and reconcile versioned offline packages")
    commands = package.add_subparsers(dest="package_command", required=True)
    versions = commands.add_parser("versions", help="List locally available exact versions")
    versions.add_argument("name")
    versions.add_argument("--registry", type=Path, required=True)
    resolver = commands.add_parser("resolve", help="Resolve packages into a reviewable lock")
    resolver.add_argument("requests", nargs="*")
    resolver.add_argument("--empty", action="store_true", help="Explicitly resolve an empty set")
    resolver.add_argument("--registry", type=Path, required=True)
    resolver.add_argument("--output", type=Path)
    apply = commands.add_parser("apply", help="Preview or reconcile reviewed package locks")
    apply.add_argument("lock", type=Path)
    apply.add_argument("--previous", type=Path, help="Previously applied and reviewed package lock")
    apply.add_argument("--registry", type=Path, required=True)
    apply.add_argument("--project", type=Path, default=Path.cwd())
    apply.add_argument("--target", choices=[*TARGETS, "both"], default="both")
    apply.add_argument(
        "--apply", action="store_true", help="Explicitly write; old content retained"
    )
    recovery = commands.add_parser(
        "recover", help="Preview recovery of an interrupted v0.7 package transaction"
    )
    recovery.add_argument("transaction", help="Transaction directory name inside the project")
    recovery.add_argument("--project", type=Path, default=Path.cwd())
    recovery.add_argument(
        "--apply", action="store_true", help="Explicitly restore reviewed old state"
    )
    for command in ("verify", "dashboard"):
        check = commands.add_parser(
            command,
            help="Verify locked packages"
            if command == "verify"
            else "Write a read-only HTML integrity dashboard",
        )
        check.add_argument("lock", type=Path)
        check.add_argument("--project", type=Path, default=Path.cwd())
        check.add_argument("--target", choices=[*TARGETS, "both"], default="both")
        if command == "dashboard":
            check.add_argument("--output", type=Path, required=True)


def package_command(args: argparse.Namespace) -> int:
    if args.package_command == "versions":
        write_json(package_versions(args.registry, args.name))
    elif args.package_command == "recover":
        write_json(recover(args.project, args.transaction, args.apply))
    elif args.package_command == "resolve":
        if bool(args.requests) == bool(args.empty):
            raise SkillError("Provide packages or --empty, but not both")
        write_json(resolve(args.registry, args.requests), args.output)
    elif args.package_command in ("verify", "dashboard"):
        targets = list(TARGETS) if args.target == "both" else [args.target]
        result = verify_packages(load_package_lock(args.lock), args.project, targets)
        if args.package_command == "dashboard":
            dashboard(result, args.output)
        else:
            write_json(result)
        return 1 if any(item["status"] != "identical" for item in result) else 0
    else:
        desired = load_package_lock(args.lock)
        previous = load_package_lock(args.previous) if args.previous else {}
        if not desired and not previous:
            raise SkillError("Empty desired set requires a nonempty previous lock")
        targets = list(TARGETS) if args.target == "both" else [args.target]
        write_json(reconcile(args.registry, desired, previous, args.project, targets, args.apply))
    return 0
