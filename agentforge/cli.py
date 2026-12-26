"""Command line entry point and compatibility exports for AgentForge."""

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .errors import SkillError
from .filesystem import (
    MAX_BYTES,
    MAX_ENTRIES,
    NAME,
    immediate_entries,
    inventory,
    linked,
    register_path,
    validate_relative_path,
)
from .locks import build_lock, load_lock, unique_json_fields, validate_lock, write_json
from .skills import catalog, manifest, portable_fields, standard_fields
from .workspace import (
    TARGETS,
    compare,
    destination,
    install,
    list_installed,
    sync_lock,
    verify_lock,
)

__all__ = [
    "SkillError",
    "MAX_BYTES",
    "MAX_ENTRIES",
    "NAME",
    "immediate_entries",
    "inventory",
    "linked",
    "register_path",
    "validate_relative_path",
    "build_lock",
    "load_lock",
    "unique_json_fields",
    "validate_lock",
    "write_json",
    "catalog",
    "manifest",
    "portable_fields",
    "standard_fields",
    "TARGETS",
    "compare",
    "destination",
    "install",
    "list_installed",
    "sync_lock",
    "verify_lock",
    "main",
]


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="agentforge",
        description="Inspect, validate, compare and explicitly install portable agent skills.",
    )
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = p.add_subparsers(dest="command", required=True)
    skill_help = {
        "validate": "Check a local skill manifest and portable paths",
        "inspect": "Show a skill manifest and file hashes as JSON",
        "install": "Preview or explicitly install a reviewed local skill",
        "diff": "Compare a source skill with installed copies",
    }
    for action, description in skill_help.items():
        cmd = sub.add_parser(action, help=description, description=description)
        cmd.add_argument("skill", type=Path, help="Path to the local skill directory")
        cmd.add_argument(
            "--profile",
            choices=["portable", "standard"],
            default="portable",
            help="Portable frontmatter (default) or optional standard YAML profile",
        )
        if action in {"install", "diff"}:
            cmd.add_argument("--project", type=Path, default=Path.cwd())
            cmd.add_argument("--target", choices=[*TARGETS, "both"], default="both")
        if action == "install":
            cmd.add_argument(
                "--apply", action="store_true", help="Write files (default: preview only)"
            )
    list_cmd = sub.add_parser("list", help="List installed project-local skill directories")
    list_cmd.add_argument("--project", type=Path, default=Path.cwd())
    list_cmd.add_argument("--target", choices=[*TARGETS, "both"], default="both")
    catalog_cmd = sub.add_parser("catalog", help="Discover and validate local source skills")
    catalog_cmd.add_argument("--source", type=Path, required=True)
    catalog_cmd.add_argument("--profile", choices=["portable", "standard"], default="portable")
    catalog_cmd.add_argument("--query", help="Filter valid items by name or description")
    lock_cmd = sub.add_parser("lock", help="Print a deterministic JSON skill lockfile")
    lock_cmd.add_argument("skills", type=Path, nargs="+")
    lock_cmd.add_argument("--profile", choices=["portable", "standard"], default="portable")
    lock_cmd.add_argument(
        "--permissions",
        action="store_true",
        help="Record owner-executable bits (POSIX only; schema 2)",
    )
    lock_cmd.add_argument(
        "--output", type=Path, help="Create a UTF-8 lockfile; never replace an existing file"
    )
    verify_cmd = sub.add_parser("verify-lock", help="Check installed skills against a lockfile")
    verify_cmd.add_argument("lockfile", type=Path)
    verify_cmd.add_argument("--project", type=Path, default=Path.cwd())
    verify_cmd.add_argument("--target", choices=[*TARGETS, "both"], default="both")
    verify_cmd.add_argument(
        "--strict",
        action="store_true",
        help="Reject any unlisted entry in selected project skill roots",
    )
    sync_cmd = sub.add_parser(
        "sync-lock", help="Restore approved skills from a local source directory"
    )
    sync_cmd.add_argument("lockfile", type=Path)
    sync_cmd.add_argument(
        "--source",
        type=Path,
        required=True,
        help="Folder containing the locked skill subdirectories",
    )
    sync_cmd.add_argument("--project", type=Path, default=Path.cwd())
    sync_cmd.add_argument("--target", choices=[*TARGETS, "both"], default="both")
    sync_cmd.add_argument(
        "--apply", action="store_true", help="Write files (default: preview only)"
    )
    from .packages import add_package_parser

    add_package_parser(sub)
    from .registry import add_registry_parser

    add_registry_parser(sub)
    doctor = sub.add_parser(
        "doctor", help="Check your local project and optional components without writing"
    )
    doctor.add_argument("--project", type=Path, default=Path.cwd())
    doctor.add_argument("--json", action="store_true", help="Machine-readable diagnostics")
    sub.add_parser("demo", help="Run a safe disposable preview, install and verification example")
    sub.add_parser("gui", help="Open the local interactive package manager (Tk required)")
    return p


def dispatch(args: argparse.Namespace) -> int:
    if args.command == "doctor":
        from .onboarding import print_doctor

        print_doctor(args.project, args.json)
        return 0
    if args.command == "demo":
        from .onboarding import demo

        print("\n".join(demo()))
        return 0
    if args.command == "gui":
        from .gui import launch

        return launch()
    if args.command == "registry":
        from .registry import registry_command

        return registry_command(args)
    if args.command == "list":
        targets = list(TARGETS) if args.target == "both" else [args.target]
        print(json.dumps(list_installed(args.project, targets), indent=2))
        return 0
    if args.command == "catalog":
        result = catalog(args.source, args.profile, args.query)
        print(json.dumps(result, indent=2))
        return 1 if any(item["status"] == "invalid" for item in result) else 0
    if args.command == "lock":
        write_json(build_lock(args.skills, args.profile, args.permissions), args.output)
        return 0
    if args.command == "package":
        from .packages import package_command

        return package_command(args)
    if args.command == "verify-lock":
        targets = list(TARGETS) if args.target == "both" else [args.target]
        verification = verify_lock(
            load_lock(args.lockfile), args.project, targets, strict=args.strict
        )
        print(json.dumps(verification, indent=2))
        return (
            1
            if any(
                item["status"] != "identical"
                for target in verification.values()
                for item in target.values()
            )
            else 0
        )
    if args.command == "sync-lock":
        targets = list(TARGETS) if args.target == "both" else [args.target]
        restored = sync_lock(
            load_lock(args.lockfile), args.source, args.project, targets, args.apply
        )
        print(json.dumps(restored, indent=2))
        return 0
    info = manifest(args.skill, args.profile)
    if args.command == "validate":
        print(f"Valid {args.profile} skill: {info['name']} ({len(info['files'])} files)")
        return 0
    if args.command == "inspect":
        print(json.dumps(info, indent=2))
        return 0
    targets = list(TARGETS) if args.target == "both" else [args.target]
    if args.command == "install":
        print(
            json.dumps(
                install(args.skill, args.project, targets, args.apply, args.profile), indent=2
            )
        )
        return 0
    differences = {
        target: compare(info["files"], destination(args.project, target, info["name"]))
        for target in targets
    }
    print(json.dumps(differences, indent=2))
    return 1 if any(v["status"] != "identical" for v in differences.values()) else 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return dispatch(args)
    except (SkillError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
