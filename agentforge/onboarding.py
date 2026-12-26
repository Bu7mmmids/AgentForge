"""Read-only diagnostics and a disposable first-run demonstration."""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
from pathlib import Path

from .errors import SkillError
from .locks import build_lock
from .workspace import TARGETS, destination, sync_lock, verify_lock


def doctor(project: Path) -> dict[str, object]:
    """Check project layout without installing or scanning skill contents."""
    return {
        "python": sys.version.split()[0],
        "project": str(project.absolute()),
        "targets": {target: str(destination(project, target, "")) for target in TARGETS},
        "yaml_available": importlib.util.find_spec("yaml") is not None,
        "tkinter_available": importlib.util.find_spec("tkinter") is not None,
        "network_required": False,
    }


def demo() -> list[str]:
    """Use only temporary data; execute no skills."""
    with tempfile.TemporaryDirectory(prefix="agentforge-demo-") as temp:
        root = Path(temp).resolve()
        source = root / "demo-skill"
        source.mkdir()
        (source / "SKILL.md").write_text(
            "---\nname: demo-skill\ndescription: Disposable review example\n---\nReview a change.\n",
            encoding="utf-8",
        )
        project = root / "project"
        project.mkdir()
        lock = build_lock([source])
        targets = list(TARGETS)
        preview = sync_lock(lock, root, project, targets)
        if len(preview) != 2 or any(project.iterdir()):
            raise SkillError("Demo preview unexpectedly wrote files")
        sync_lock(lock, root, project, targets, apply=True)
        result = verify_lock(lock, project, targets, strict=True)
        if any(
            data["status"] != "identical" for target in result.values() for data in target.values()
        ):
            raise SkillError("Demo verification failed")
        (destination(project, "claude", "demo-skill") / "SKILL.md").write_text(
            "changed", encoding="utf-8"
        )
        if verify_lock(lock, project, targets)["claude"]["demo-skill"]["status"] != "drift":
            raise SkillError("Demo did not detect a deliberate change")
    return [
        "Preview: no writes",
        "Install: both agent layouts",
        "Verify: integrity passed",
        "Drift: deliberate change detected",
        "Cleanup: temporary project removed",
    ]


def print_doctor(project: Path, as_json: bool) -> None:
    result = doctor(project)
    if as_json:
        print(json.dumps(result, indent=2))
        return
    print(f"Python: {result['python']}")
    print(f"Project: {result['project']}")
    print("Project layout: OK")
    for target in TARGETS:
        print(f"  {target}: {destination(project, target, '')}")
    print(f"Optional YAML parser: {'available' if result['yaml_available'] else 'not installed'}")
    print(
        f"Optional Tk module: {'available (display not checked)' if result['tkinter_available'] else 'not installed'}"
    )
    print("No network access or project writes. Try: agentforge demo")
