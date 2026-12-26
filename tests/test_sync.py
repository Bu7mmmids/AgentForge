"""Restore an approved batch without replacing or executing skills."""

import contextlib
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agentforge.cli import (
    SkillError,
    build_lock,
    destination,
    install,
    main,
    sync_lock,
    verify_lock,
)


class SyncTests(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name)
        self.sources = self.root / "sources"
        self.sources.mkdir()
        self.project = self.root / "project"
        self.project.mkdir()
        self.skills = []
        for name in ("alpha", "beta"):
            skill = self.sources / name
            skill.mkdir()
            (skill / "SKILL.md").write_text(
                f"---\nname: {name}\ndescription: Approved skill\n---\nReview results.\n",
                encoding="utf-8",
            )
            (skill / "script.py").write_text("raise RuntimeError('must never execute')")
            self.skills.append(skill)
        self.lock = build_lock(self.skills)

    def test_preview_apply_repeat_and_verify(self):
        plan = sync_lock(self.lock, self.sources, self.project, ["codex", "claude"])
        self.assertEqual([x["status"] for x in plan], ["would-install"] * 4)
        self.assertEqual(list(self.project.iterdir()), [])
        result = sync_lock(self.lock, self.sources, self.project, ["codex", "claude"], apply=True)
        self.assertEqual([x["status"] for x in result], ["installed"] * 4)
        report = verify_lock(self.lock, self.project, ["codex", "claude"], strict=True)
        self.assertTrue(
            all(x["status"] == "identical" for target in report.values() for x in target.values())
        )
        repeat = sync_lock(self.lock, self.sources, self.project, ["codex", "claude"], apply=True)
        self.assertEqual([x["status"] for x in repeat], ["unchanged"] * 4)

    def test_source_conflict_prevents_any_writes(self):
        (self.skills[1] / "SKILL.md").write_text("changed")
        with self.assertRaisesRegex(SkillError, "Local source differs"):
            sync_lock(self.lock, self.sources, self.project, ["codex", "claude"], apply=True)
        self.assertEqual(list(self.project.iterdir()), [])

    def test_destination_conflict_preserves_existing_content(self):
        install(self.skills[1], self.project, ["claude"], True)
        dest = destination(self.project, "claude", "beta")
        (dest / "SKILL.md").write_text("existing")
        with self.assertRaisesRegex(SkillError, "no overwrite"):
            sync_lock(self.lock, self.sources, self.project, ["codex", "claude"], True)
        self.assertFalse(destination(self.project, "codex", "alpha").exists())
        self.assertEqual((dest / "SKILL.md").read_text(), "existing")

    def test_copy_error_rolls_back_new_skills_only(self):
        install(self.skills[0], self.project, ["codex"], True)
        real_copy = shutil.copytree

        def copy(source, dest, **kwargs):
            if source.name == "beta":
                (dest / "partial").write_text("partial")
                raise OSError("test write error")
            return real_copy(source, dest, **kwargs)

        with patch("agentforge.workspace.shutil.copytree", side_effect=copy):
            with self.assertRaises(OSError):
                sync_lock(self.lock, self.sources, self.project, ["codex", "claude"], True)
        self.assertTrue(destination(self.project, "codex", "alpha").is_dir())
        self.assertFalse(destination(self.project, "claude", "alpha").exists())
        self.assertFalse(destination(self.project, "codex", "beta").exists())

    def test_post_copy_integrity_detects_changes_and_rolls_back(self):
        def corrupt(source, dest, **kwargs):
            (dest / "SKILL.md").write_text("changed")

        with patch("agentforge.workspace.shutil.copytree", side_effect=corrupt):
            with self.assertRaisesRegex(SkillError, "Copied contents differ"):
                sync_lock(self.lock, self.sources, self.project, ["codex"], True)
        self.assertFalse(destination(self.project, "codex", "alpha").exists())

    def test_wrong_source_root_rejected(self):
        with self.assertRaises(SkillError):
            sync_lock(self.lock, self.root / "missing", self.project, ["codex"], True)

    def test_cli_sync_single_target(self):
        lockfile = self.root / "skills.lock.json"
        lockfile.write_text(json.dumps(self.lock))
        with contextlib.redirect_stdout(io.StringIO()) as out:
            status = main(
                [
                    "sync-lock",
                    str(lockfile),
                    "--source",
                    str(self.sources),
                    "--project",
                    str(self.project),
                    "--target",
                    "codex",
                    "--apply",
                ]
            )
        self.assertEqual(status, 0)
        self.assertEqual(
            [x["status"] for x in json.loads(out.getvalue())], ["installed", "installed"]
        )
        self.assertFalse((self.project / ".claude").exists())
