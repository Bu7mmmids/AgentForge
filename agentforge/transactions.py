"""Plan, stage, apply and recover reviewed package changes."""

from __future__ import annotations

import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .errors import SkillError
from .filesystem import (
    inventory,
    linked,
)
from .package_index import metadata
from .recovery import RecoveryEntry, durable_new
from .skills import manifest
from .types import (
    ChangeAction,
    ChangeReport,
    PackageEntry,
    PackageSet,
    ReconcileReport,
)
from .workspace import compare, destination


@dataclass(frozen=True)
class PlannedChange:
    """One reviewed change to a single installed skill."""

    name: str
    target: str
    destination: Path
    action: ChangeAction


def checked_sources(registry: Path, desired: PackageSet) -> dict[str, Path]:
    """Validate every source against its approved bytes before any write."""
    sources = {}
    for name, entry in desired.items():
        source, meta = metadata(registry, name, entry["version"])
        if (
            meta["requires"] != entry["requires"]
            or meta["profile"] != entry["profile"]
            or manifest(source, entry["profile"])["files"] != entry["files"]
        ):
            raise SkillError(f"Registry package differs from reviewed lock: {name}")
        sources[name] = source
    return sources


def planned_action(
    destination_path: Path, old: PackageEntry | None, new: PackageEntry | None
) -> ChangeAction:
    """Refuse unmanaged or changed copies; determine a single safe operation."""
    exists = destination_path.exists()
    if exists:
        if old is None:
            raise SkillError(f"Refusing unmanaged installed skill: {destination_path}")
        if compare(old["files"], destination_path)["status"] != "identical":
            raise SkillError(f"Refusing changed installed skill: {destination_path}")
    if new is None:
        return "remove" if exists else "unchanged"
    if not exists:
        return "install"
    assert old is not None
    return "update" if old["files"] != new["files"] else "unchanged"


def plan_changes(
    project: Path, desired: PackageSet, previous: PackageSet, targets: list[str]
) -> list[PlannedChange]:
    """Preflight all destinations, preserving the deterministic report order."""
    plan = []
    for name in sorted(set(previous) | set(desired)):
        for target in targets:
            dest = destination(project, target, name)
            action = planned_action(dest, previous.get(name), desired.get(name))
            plan.append(PlannedChange(name, target, dest, action))
    return plan


def describe_plan(
    plan: list[PlannedChange], desired: PackageSet, previous: PackageSet
) -> list[ChangeReport]:
    return [
        {
            "name": change.name,
            "target": change.target,
            "path": str(change.destination),
            "action": change.action,
            "from_version": previous[change.name]["version"] if change.name in previous else None,
            "to_version": desired[change.name]["version"] if change.name in desired else None,
        }
        for change in plan
    ]


def stage_changes(
    changes: list[PlannedChange], staged: Path, sources: dict[str, Path], desired: PackageSet
) -> None:
    """Copy and verify new contents on the project's filesystem."""
    for change in changes:
        if change.action in ("install", "update"):
            stage = staged / change.target / change.name
            stage.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(sources[change.name], stage)
            if inventory(stage) != desired[change.name]["files"]:
                raise SkillError(f"Staged package differs: {change.name}")


Journal = list[tuple[str, Path, Path]]


def apply_changes(
    changes: list[PlannedChange],
    staged: Path,
    backups: Path,
    project: Path,
    previous: PackageSet,
    touched: Journal,
) -> None:
    """Commit staged files, journal each rename for rollback."""
    for change in changes:
        name, target, dest, action = (change.name, change.target, change.destination, change.action)
        backup = backups / target / name
        stage = staged / target / name
        # No concurrent writers are supported; recheck before each operation.
        destination(project, target, name)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if action in ("update", "remove"):
            if compare(previous[name]["files"], dest)["status"] != "identical":
                raise SkillError(f"Installed skill changed after preflight: {dest}")
            backup.parent.mkdir(parents=True, exist_ok=True)
            dest.rename(backup)
            touched.append(("backup", dest, backup))
        if action in ("install", "update"):
            if dest.exists() or linked(dest):
                raise SkillError(f"Destination appeared after preflight: {dest}")
            stage.rename(dest)
            touched.append(("install", dest, stage))


def rollback_changes(touched: Journal) -> None:
    """Reverse only journaled moves, never overwrite new content."""
    for kind, dest, other in reversed(touched):
        if kind == "install":
            dest.rename(other)
        else:
            if dest.exists() or linked(dest):
                raise SkillError(f"Cannot restore backup over new content: {dest}")
            other.rename(dest)


def execute_plan(
    project: Path,
    changes: list[PlannedChange],
    sources: dict[str, Path],
    desired: PackageSet,
    previous: PackageSet,
) -> str | None:
    """Stage, execute and recover from a failed package transaction."""
    transaction = Path(tempfile.mkdtemp(prefix=".agentforge-transaction-", dir=project))
    staged = transaction / "staged"
    backups = transaction / "backup"
    touched: Journal = []
    try:
        stage_changes(changes, staged, sources, desired)
        entries: list[RecoveryEntry] = [
            {
                "name": change.name,
                "target": change.target,
                "old": previous[change.name]["files"]
                if change.action in ("update", "remove")
                else None,
                "new": desired[change.name]["files"]
                if change.action in ("update", "install")
                else None,
            }
            for change in changes
        ]
        durable_new(transaction / "recovery.json", {"schema": 1, "entries": entries})
        apply_changes(changes, staged, backups, project, previous, touched)
        durable_new(transaction / "committed.json", {"schema": 1})
    except Exception as exc:
        try:
            rollback_changes(touched)
        except Exception as rollback:
            raise SkillError(
                f"Rollback incomplete; recovery files retained at {transaction}: {rollback}"
            ) from exc
        raise SkillError(
            f"Apply failed; staged/recovery files retained at {transaction}: {exc}"
        ) from exc
    if backups.exists():
        return str(transaction)
    try:
        shutil.rmtree(transaction)
    except OSError:
        # Installation succeeded; report the retained temporary workspace.
        return str(transaction)
    return None


def reconcile(
    registry: Path,
    desired: PackageSet,
    previous: PackageSet,
    project: Path,
    targets: list[str],
    apply: bool = False,
) -> ReconcileReport:
    """Change only explicitly managed identical installed copies. Retain old trees."""
    if linked(registry) or not registry.is_dir():
        raise SkillError("Registry must be an existing nonlinked directory")
    project = project.absolute()
    if linked(project) or not project.is_dir():
        raise SkillError("Project must be an existing regular nonlinked directory")
    sources = checked_sources(registry, desired)
    plan = plan_changes(project, desired, previous, targets)
    report = describe_plan(plan, desired, previous)
    changes = [change for change in plan if change.action != "unchanged"]
    backup = (
        execute_plan(project, changes, sources, desired, previous) if apply and changes else None
    )
    return {"applied": apply, "changes": report, "backup": backup}
