"""Regression tests for production-readiness controls and first-run experience."""

import contextlib
import io
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agentforge.cli import main
from agentforge.errors import SkillError
from agentforge.locks import build_lock, validate_lock
from agentforge.onboarding import demo, doctor
from agentforge.package_index import resolve
from agentforge.presentation import summarize
from agentforge.recovery import recover
from agentforge.transactions import reconcile
from agentforge.workspace import destination, sync_lock, verify_lock

REGISTRY = Path(__file__).resolve().parents[1] / "registry"


class ReadinessTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.project = self.root / "project"
        self.project.mkdir()
        self.source = self.root / "release-check"
        shutil.copytree(REGISTRY / "release-check/1.0.0/release-check", self.source)
        self.targets = ["codex", "claude"]

    def test_strict_scan_is_bounded(self):
        lock = build_lock([self.source])
        sync_lock(lock, self.root, self.project, ["codex"], apply=True)
        target = destination(self.project, "codex", "")
        (target / "extra").touch()
        with patch("agentforge.filesystem.MAX_ENTRIES", 1), self.assertRaises(SkillError):
            verify_lock(lock, self.project, ["codex"], strict=True)

    @unittest.skipUnless(os.name == "posix", "POSIX owner-executable bit")
    def test_permissions_detect_drift_and_refuse_restore(self):
        script = self.source / "example.sh"
        script.write_text("#!/bin/sh\nexit 0\n")
        script.chmod(0o755)
        lock = build_lock([self.source], permissions=True)
        self.assertEqual(lock["schema"], 2)
        self.assertEqual(validate_lock(lock), lock)
        sync_lock(lock, self.root, self.project, self.targets, True)
        dest = destination(self.project, "codex", self.source.name) / script.name
        self.assertTrue(dest.stat().st_mode & 0o100)
        dest.chmod(0o644)
        self.assertEqual(
            verify_lock(lock, self.project, ["codex"])["codex"][self.source.name]["changed"],
            [script.name],
        )
        with self.assertRaises(SkillError):
            sync_lock(lock, self.root, self.project, self.targets, True)
        self.assertFalse(dest.stat().st_mode & 0o100)
        script.chmod(0o644)
        with self.assertRaises(SkillError):
            sync_lock(lock, self.root, self.project, self.targets, True)

    def test_malformed_mode_lock_rejected(self):
        lock = build_lock([self.source])
        for modes in ({}, {"release-check": {"SKILL.md": 1}}, {"release-check": {}}, None):
            with self.subTest(modes=modes), self.assertRaises(SkillError):
                validate_lock({**lock, "schema": 2, "executable": modes})
        with self.assertRaises(SkillError):
            validate_lock({"schema": 1, "skills": {1: {}}})

    def test_doctor_demo_and_summary(self):
        self.assertFalse(doctor(self.project)["network_required"])
        self.assertEqual(list(self.project.iterdir()), [])
        self.assertIn("Cleanup: temporary project removed", demo())
        self.assertEqual(list(self.project.iterdir()), [])
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main(["doctor", "--project", str(self.project), "--json"]), 0)
        self.assertEqual(json.loads(out.getvalue())["project"], str(self.project))
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main(["demo"]), 0)
        self.assertIn("Drift:", out.getvalue())
        self.assertIn("Preview", summarize({"applied": False, "changes": []}))
        self.assertIn(
            "IDENTICAL", summarize([{"status": "identical", "name": "a", "target": "codex"}])
        )
        self.assertIn(
            "review", summarize({"packages": {"a": {"version": "1", "files": {}}}}).lower()
        )

    def package(self):
        return resolve(REGISTRY, ["release-check@1.0.0"])["packages"]

    def interrupted(self, old, new, after, target="codex"):
        original = Path.rename
        dest = destination(self.project, target, "release-check")

        def rename(path, output):
            value = original(path, output)
            if (after == "backup" and path == dest) or (
                after == "install" and Path(output) == dest
            ):
                raise KeyboardInterrupt("simulated process interruption after rename")
            return value

        with patch.object(Path, "rename", rename), self.assertRaises(KeyboardInterrupt):
            reconcile(REGISTRY, new, old, self.project, self.targets, True)
        return next(self.project.glob(".agentforge-transaction-*"))

    def test_recover_interrupted_install(self):
        new = self.package()
        tx = self.interrupted({}, new, "install")
        dest = destination(self.project, "codex", "release-check")
        self.assertTrue(dest.exists())
        plan = recover(self.project, tx.name)
        self.assertEqual(len(plan["moves"]), 1)
        self.assertTrue(dest.exists())
        self.assertTrue(recover(self.project, tx.name, True)["applied"])
        self.assertFalse(dest.exists())
        self.assertEqual(recover(self.project, tx.name)["moves"], [])
        self.assertTrue((tx / "staged/codex/release-check/SKILL.md").is_file())

    def test_recover_interrupted_removal(self):
        old = self.package()
        reconcile(REGISTRY, old, {}, self.project, self.targets, True)
        tx = self.interrupted(old, {}, "backup")
        dest = destination(self.project, "codex", "release-check")
        self.assertFalse(dest.exists())
        self.assertEqual(len(recover(self.project, tx.name)["moves"]), 1)
        recover(self.project, tx.name, True)
        self.assertTrue(dest.exists())
        self.assertEqual(recover(self.project, tx.name)["moves"], [])

    def test_recovery_rejects_changed_content_and_bad_paths(self):
        tx = self.interrupted({}, self.package(), "install")
        dest = destination(self.project, "codex", "release-check")
        (dest / "SKILL.md").write_text("user edits")
        with self.assertRaises(SkillError):
            recover(self.project, tx.name, True)
        self.assertEqual((dest / "SKILL.md").read_text(), "user edits")
        with self.assertRaises(SkillError):
            recover(self.project, "../" + tx.name, True)
        data = json.loads((tx / "recovery.json").read_text())
        data["entries"][0]["target"] = "../outside"
        (tx / "recovery.json").write_text(json.dumps(data))
        with self.assertRaises(SkillError):
            recover(self.project, tx.name, True)

    def test_committed_backup_cannot_be_recovered_automatically(self):
        old = self.package()
        reconcile(REGISTRY, old, {}, self.project, self.targets, True)
        result = reconcile(REGISTRY, {}, old, self.project, self.targets, True)
        tx = Path(result["backup"])
        with self.assertRaisesRegex(SkillError, "committed"):
            recover(self.project, tx.name, True)

    def test_real_process_exit_and_recovery_cli(self):
        import subprocess
        import sys

        code = """
import os, sys
from pathlib import Path
from unittest.mock import patch
from agentforge.package_index import resolve
from agentforge.transactions import reconcile
from agentforge.workspace import destination
registry, project = map(Path, sys.argv[1:])
lock = resolve(registry, ['release-check@1.0.0'])['packages']
original = Path.rename
dest = destination(project, 'codex', 'release-check')
def rename(path, target):
    result = original(path, target)
    if target == dest:
        os._exit(77)
    return result
with patch.object(Path, 'rename', rename):
    reconcile(registry, lock, {}, project, ['codex', 'claude'], True)
"""
        result = subprocess.run(
            [sys.executable, "-c", code, str(REGISTRY), str(self.project)], check=False
        )
        self.assertEqual(result.returncode, 77)
        tx = next(self.project.glob(".agentforge-transaction-*"))
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(
                main(["package", "recover", tx.name, "--project", str(self.project)]), 0
            )
        self.assertEqual(len(json.loads(out.getvalue())["moves"]), 1)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(
                main(["package", "recover", tx.name, "--project", str(self.project), "--apply"]), 0
            )
        self.assertFalse(destination(self.project, "codex", "release-check").exists())

    def test_recovery_upgrade_after_install(self):
        registry = self.root / "registry"
        shutil.copytree(REGISTRY, registry)
        root = registry / "release-check"
        shutil.copytree(root / "1.0.0", root / "2.0.0")
        meta = root / "2.0.0/package.json"
        data = json.loads(meta.read_text())
        data["version"] = "2.0.0"
        meta.write_text(json.dumps(data))
        (root / "2.0.0/release-check/SKILL.md").write_text(
            "---\nname: release-check\ndescription: New version\n---\nNew body.\n"
        )
        old = resolve(registry, ["release-check@1.0.0"])["packages"]
        new = resolve(registry, ["release-check@2.0.0"])["packages"]
        reconcile(registry, old, {}, self.project, self.targets, True)
        original = Path.rename
        dest = destination(self.project, "codex", "release-check")

        def rename(path, output):
            result = original(path, output)
            if output == dest:
                raise KeyboardInterrupt()
            return result

        with patch.object(Path, "rename", rename), self.assertRaises(KeyboardInterrupt):
            reconcile(registry, new, old, self.project, self.targets, True)
        tx = next(self.project.glob(".agentforge-transaction-*"))
        self.assertIn("New body", (dest / "SKILL.md").read_text())
        self.assertEqual(len(recover(self.project, tx.name)["moves"]), 2)
        recover(self.project, tx.name, True)
        self.assertNotIn("New body", (dest / "SKILL.md").read_text())
        self.assertEqual(recover(self.project, tx.name)["moves"], [])

    def test_install_rolls_back_first_target_on_second_failure(self):
        from agentforge.workspace import install

        real_copy = shutil.copytree

        def fail(source, dest, **kwargs):
            if ".claude" in dest.parts:
                raise OSError("injected failure")
            return real_copy(source, dest, **kwargs)

        with (
            patch("agentforge.workspace.shutil.copytree", side_effect=fail),
            self.assertRaises(OSError),
        ):
            install(self.source, self.project, self.targets, True)
        for target in self.targets:
            self.assertFalse(destination(self.project, target, self.source.name).exists())

    def test_summary_details_and_human_doctor(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main(["doctor", "--project", str(self.project)]), 0)
        self.assertIn("Project layout: OK", out.getvalue())
        self.assertIn(
            "INSTALL",
            summarize(
                {
                    "changes": [
                        {"action": "install", "name": "skill", "target": "codex", "path": "here"}
                    ],
                    "backup": "backup",
                    "applied": True,
                }
            ),
        )
        self.assertIn(
            "changed: script",
            summarize(
                [{"status": "drift", "name": "skill", "target": "codex", "changed": ["script"]}]
            ),
        )
        self.assertIn("JSON", summarize(None))
