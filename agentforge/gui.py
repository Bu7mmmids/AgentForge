"""Tk desktop package manager; explicit reviewed local changes only."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from .types import PackageLock, PackageSet, PackageStatus, ReconcileReport

if TYPE_CHECKING:
    import tkinter as tk

from .errors import SkillError
from .locks import write_json
from .package_index import load_package_lock, resolve
from .reporting import verify_packages
from .transactions import reconcile
from .workspace import TARGETS


@dataclass(frozen=True)
class Selection:
    registry: Path
    project: Path
    desired: Path
    previous: Path | None
    target: str = "both"

    def inputs(self) -> tuple[PackageSet, PackageSet, list[str]]:
        if self.target not in (*TARGETS, "both"):
            raise SkillError("Invalid target")
        desired = load_package_lock(self.desired)
        previous = load_package_lock(self.previous) if self.previous else {}
        if not desired and not previous:
            raise SkillError("Empty desired lock requires a previous lock")
        targets = list(TARGETS) if self.target == "both" else [self.target]
        return desired, previous, targets


class Session:
    """An apply requires inputs and a plan identical to the last successful preview."""

    def __init__(self) -> None:
        self.approved: tuple[Selection, PackageSet, PackageSet, ReconcileReport] | None = None

    def preview(self, selection: Selection) -> ReconcileReport:
        self.approved = None
        desired, previous, targets = selection.inputs()
        report = reconcile(selection.registry, desired, previous, selection.project, targets)
        self.approved = (selection, desired, previous, report)
        return report

    def apply(self, selection: Selection) -> ReconcileReport:
        approved, self.approved = self.approved, None
        desired, previous, targets = selection.inputs()
        report = reconcile(selection.registry, desired, previous, selection.project, targets)
        if approved != (selection, desired, previous, report):
            raise SkillError("Inputs or plan changed. Preview again before applying.")
        return reconcile(
            selection.registry, desired, previous, selection.project, targets, apply=True
        )

    def create_lock(self, registry: Path, requests: str, output: Path) -> PackageLock:
        self.approved = None
        tokens = requests.split()
        # Empty set is intentional only when the exact word --empty is entered.
        if tokens == ["--empty"]:
            tokens = []
        elif not tokens:
            raise SkillError("Enter NAME@VERSION selections or --empty.")
        data = resolve(registry, tokens)
        write_json(data, output)
        return data

    def verify(self, selection: Selection) -> list[PackageStatus]:
        if selection.target not in (*TARGETS, "both"):
            raise SkillError("Invalid target")
        desired = load_package_lock(selection.desired)
        targets = list(TARGETS) if selection.target == "both" else [selection.target]
        return verify_packages(desired, selection.project, targets)


def build_window(root: tk.Tk) -> Session:
    """Construct the desktop only when Tk is available."""
    from .gui_view import DesktopWindow

    return DesktopWindow(root).session


def launch() -> int:
    try:
        import tkinter as tk
    except ImportError as exc:
        raise SkillError("The graphical interface requires Python with Tk support.") from exc
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        raise SkillError("A graphical desktop with Tk is required.") from exc
    build_window(root)
    root.mainloop()
    return 0
