"""Read-only adapter for the AgentForge composite action."""

import os
import sys
from pathlib import Path

# Load the package shipped alongside this action, not the consumer's code.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agentforge.cli import SkillError, linked, main


def within_checkout(workspace, relative):
    """Permit only existing, non-symlinked checkout-relative paths."""
    requested = Path(relative)
    if requested.is_absolute() or requested.drive or ".." in requested.parts:
        raise SkillError("Action paths must remain within the checkout")
    current = workspace
    for part in requested.parts:
        current = current / part
        if linked(current):
            raise SkillError(
                f"Action paths must not use symbolic links or reparse points: {current}"
            )
    if not current.exists() or not current.resolve().is_relative_to(workspace):
        raise SkillError(f"Invalid or missing checkout path: {relative}")
    return current


def run(env):
    try:
        workspace = Path(env["GITHUB_WORKSPACE"]).resolve(strict=True)
        if not workspace.is_dir():
            raise SkillError("GITHUB_WORKSPACE must be a directory")
        lockfile = within_checkout(workspace, env.get("AGENTFORGE_LOCKFILE", "skills.lock.json"))
        project = within_checkout(workspace, env.get("AGENTFORGE_PROJECT", "."))
        target = env.get("AGENTFORGE_TARGET", "both")
        if target not in {"codex", "claude", "both"}:
            raise SkillError("Unknown action target")
        strict = env.get("AGENTFORGE_STRICT", "false")
        if strict not in {"true", "false"}:
            raise SkillError("Strict input must be true or false")
        if not lockfile.is_file() or not project.is_dir():
            raise SkillError("Lockfile must be a file and project must be a directory")
        args = ["verify-lock", str(lockfile), "--project", str(project), "--target", target]
        if strict == "true":
            args.append("--strict")
        return main(args)
    except (OSError, SkillError, KeyError) as exc:
        print(f"AgentForge action: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(run(os.environ))
