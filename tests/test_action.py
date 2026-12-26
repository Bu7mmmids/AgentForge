"""Tests for the read-only GitHub Actions adapter."""

import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path

from agentforge.cli import build_lock, install

SPEC = importlib.util.spec_from_file_location(
    "agentforge_action", Path(__file__).resolve().parents[1] / "action" / "verify.py"
)
ACTION = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ACTION)


class ActionAdapterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.workspace = Path(self.tmp.name)
        self.skill = self.workspace / "test-skill"
        self.skill.mkdir()
        (self.skill / "SKILL.md").write_text(
            "---\nname: test-skill\ndescription: Test skill\n---\nReview files.\n", encoding="utf-8"
        )
        self.project = self.workspace / "project"
        self.project.mkdir()
        self.lock = self.workspace / "test.lock.json"
        self.lock.write_text(json.dumps(build_lock([self.skill])), encoding="utf-8")
        self.env = {
            "GITHUB_WORKSPACE": str(self.workspace),
            "AGENTFORGE_LOCKFILE": self.lock.name,
            "AGENTFORGE_PROJECT": "project",
        }
        install(self.skill, self.project, ["codex", "claude"], True)

    def result(self, **overrides):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return ACTION.run({**self.env, **overrides})

    def test_matching_inventory(self):
        self.assertEqual(self.result(), 0)

    def test_drift_fails(self):
        (self.project / ".agents/skills/test-skill/SKILL.md").write_text("changed")
        self.assertEqual(self.result(), 1)

    def test_rejects_escape(self):
        self.assertEqual(self.result(AGENTFORGE_PROJECT=".."), 2)
        self.assertEqual(self.result(AGENTFORGE_LOCKFILE=str(self.lock)), 2)

    def test_invalid_target(self):
        self.assertEqual(self.result(AGENTFORGE_TARGET="invalid"), 2)

    def test_linked_input(self):
        link = self.workspace / "linked.json"
        try:
            link.symlink_to(self.lock)
        except OSError:
            self.skipTest("Symbolic links unavailable")
        self.assertEqual(self.result(AGENTFORGE_LOCKFILE=link.name), 2)

    def test_strict_unlisted_skill(self):
        extra = self.project / ".agents/skills/unlisted"
        extra.mkdir()
        self.assertEqual(self.result(), 0)
        self.assertEqual(self.result(AGENTFORGE_STRICT="true"), 1)
        self.assertEqual(self.result(AGENTFORGE_STRICT="true", AGENTFORGE_TARGET="claude"), 0)

    def test_invalid_strict_input(self):
        self.assertEqual(self.result(AGENTFORGE_STRICT="yes"), 2)

    def test_missing_checkout_path(self):
        self.assertEqual(self.result(AGENTFORGE_PROJECT="missing"), 2)

    def test_workspace_is_file(self):
        self.assertEqual(self.result(GITHUB_WORKSPACE=str(self.lock)), 2)

    def test_lock_must_be_regular_file(self):
        self.assertEqual(self.result(AGENTFORGE_LOCKFILE="project"), 2)
