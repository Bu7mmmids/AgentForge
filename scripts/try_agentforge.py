"""Try a published AgentForge CLI in an isolated temporary project.

Run this script with the Python interpreter that has AgentForge installed.
The example creates no files in the current project and executes no skills.
"""

import subprocess
import sys
import tempfile
from pathlib import Path


def run(args, cwd, expected=0):
    command = [sys.executable, "-m", "agentforge", *map(str, args)]
    print("+ agentforge", *args, flush=True)
    result = subprocess.run(command, cwd=cwd, capture_output=True)
    print(result.stdout.decode("utf-8", errors="replace"), end="")
    if result.stderr:
        print(result.stderr.decode("utf-8", errors="replace"), file=sys.stderr, end="")
    if result.returncode != expected:
        raise RuntimeError(f"Expected exit {expected}; got {result.returncode}")
    return result.stdout


def trial():
    with tempfile.TemporaryDirectory(prefix="agentforge-trial-") as temporary:
        root = Path(temporary)
        sources = root / "skills"
        skill = sources / "release-check"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_bytes(
            b"---\nname: release-check\ndescription: Review a release checklist\n---\n"
            b"Check version, tests, and release notes.\n"
        )
        project = root / "consumer"
        project.mkdir()
        lock = root / "skills.lock.json"
        run(["--version"], root)
        run(["validate", skill], root)
        run(["inspect", skill], root)
        lock.write_bytes(run(["lock", skill], root))
        common = [lock, "--source", sources, "--project", project]
        run(["sync-lock", *common], root)
        if any(project.iterdir()):
            raise RuntimeError("Preview unexpectedly wrote files")
        run(["sync-lock", *common, "--apply"], root)
        verify = [lock, "--project", project, "--strict"]
        run(["verify-lock", *verify], root)
        installed = project / ".claude/skills/release-check/SKILL.md"
        installed.write_bytes(b"Deliberate trial change\n")
        run(["verify-lock", *verify], root, expected=1)
        run(["sync-lock", *common, "--apply"], root, expected=2)
        if installed.read_bytes() != b"Deliberate trial change\n":
            raise RuntimeError("Conflicting content was overwritten")
        print("PASS: preview, restore, strict verification, drift detection and no overwrite.")
        print("Temporary project will be removed automatically.")


if __name__ == "__main__":
    trial()
