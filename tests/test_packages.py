"""Versioned registry, locked dependency resolution and safe reconciliation."""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agentforge.cli import SkillError, main
from agentforge.packages import load_package_lock, package_versions, reconcile, resolve


class PackageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.registry = self.root / "registry"
        self.registry.mkdir()
        self.project = self.root / "project"
        self.project.mkdir()
        self.make("alpha", "1.0.0", {"beta": "1.0.0"})
        self.make("alpha", "2.0.0", {"beta": "2.0.0"})
        self.make("beta", "1.0.0", {})
        self.make("beta", "2.0.0", {})
        self.targets = ["codex", "claude"]

    def make(self, name, version, requires):
        root = self.registry / name / version
        skill = root / name
        skill.mkdir(parents=True)
        (root / "package.json").write_text(
            json.dumps(
                {"name": name, "version": version, "requires": requires, "profile": "portable"}
            ),
            encoding="utf-8",
        )
        (skill / "SKILL.md").write_text(
            f"---\nname: {name}\ndescription: Test skill\n---\nVersion {version}.\n",
            encoding="utf-8",
        )
        (skill / "script.py").write_text("raise RuntimeError('never execute')", encoding="utf-8")
        return skill

    def lock(self, *requests):
        return resolve(self.registry, requests)["packages"]

    def destination(self, name, target="codex"):
        return self.project / (".agents/skills" if target == "codex" else ".claude/skills") / name

    def command(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = main(list(map(str, args)))
        return status, out.getvalue(), err.getvalue()

    def test_resolve_versions_dependencies_and_determinism(self):
        self.assertEqual(package_versions(self.registry, "alpha"), ["1.0.0", "2.0.0"])
        lock = self.lock("alpha@2.0.0")
        self.assertEqual(
            {k: v["version"] for k, v in lock.items()}, {"alpha": "2.0.0", "beta": "2.0.0"}
        )
        self.assertEqual(lock, self.lock("beta@2.0.0", "alpha@2.0.0"))
        self.assertEqual(resolve(self.registry, [])["packages"], {})

    def test_reject_conflict_cycle_invalid_version_and_missing(self):
        for requests in (
            ["alpha@1.0.0", "beta@2.0.0"],
            ["alpha@latest"],
            ["../alpha@1.0.0"],
            ["unknown@1.0.0"],
        ):
            with self.subTest(requests=requests), self.assertRaises(SkillError):
                self.lock(*requests)
        self.make("cycle", "1.0.0", {"cycle": "1.0.0"})
        with self.assertRaisesRegex(SkillError, "cycle"):
            self.lock("cycle@1.0.0")

    def test_preview_install_upgrade_remove_and_backup(self):
        old = self.lock("alpha@1.0.0")
        new = self.lock("alpha@2.0.0")
        plan = reconcile(self.registry, old, {}, self.project, self.targets)
        self.assertEqual(len(plan["changes"]), 4)
        self.assertEqual(set(x["action"] for x in plan["changes"]), {"install"})
        self.assertEqual(list(self.project.iterdir()), [])
        reconcile(self.registry, old, {}, self.project, self.targets, True)
        result = reconcile(self.registry, new, old, self.project, self.targets, True)
        self.assertEqual(set(x["action"] for x in result["changes"]), {"update"})
        backup = Path(result["backup"]) / "backup/codex/alpha/SKILL.md"
        self.assertIn("Version 1.0.0", backup.read_text())
        self.assertIn("Version 2.0.0", (self.destination("alpha") / "SKILL.md").read_text())
        removal = reconcile(self.registry, {}, new, self.project, self.targets, True)
        self.assertFalse(self.destination("alpha").exists())
        self.assertTrue((Path(removal["backup"]) / "backup/codex/alpha/SKILL.md").exists())

    def test_unmanaged_and_modified_refused(self):
        old = self.lock("alpha@1.0.0")
        new = self.lock("alpha@2.0.0")
        reconcile(self.registry, old, {}, self.project, self.targets, True)
        with self.assertRaisesRegex(SkillError, "unmanaged"):
            reconcile(self.registry, new, {}, self.project, self.targets, True)
        changed = self.destination("alpha", "claude") / "SKILL.md"
        changed.write_text("local edits")
        with self.assertRaisesRegex(SkillError, "changed"):
            reconcile(self.registry, new, old, self.project, self.targets, True)
        self.assertEqual(changed.read_text(), "local edits")
        self.assertIn("Version 1.0.0", (self.destination("alpha") / "SKILL.md").read_text())

    def test_registry_drift_prevents_writes(self):
        old = self.lock("alpha@1.0.0")
        (self.registry / "alpha/1.0.0/alpha/SKILL.md").write_text("changed")
        with self.assertRaises(SkillError):
            reconcile(self.registry, old, {}, self.project, self.targets, True)
        self.assertEqual(list(self.project.iterdir()), [])

    def test_rollback_on_second_destination_failure(self):
        old = self.lock("alpha@1.0.0")
        new = self.lock("alpha@2.0.0")
        reconcile(self.registry, old, {}, self.project, self.targets, True)
        original = Path.rename

        def rename(path, target):
            if "staged" in path.parts and target == self.destination("alpha", "claude"):
                raise OSError("simulated rename failure")
            return original(path, target)

        with patch.object(Path, "rename", rename):
            with self.assertRaisesRegex(SkillError, "Apply failed"):
                reconcile(self.registry, new, old, self.project, self.targets, True)
        for target in self.targets:
            self.assertIn(
                "Version 1.0.0", (self.destination("alpha", target) / "SKILL.md").read_text()
            )

    def test_cli_roundtrip_and_empty_removal(self):
        path = self.root / "package.lock.json"
        empty = self.root / "empty.json"
        self.assertEqual(
            self.command("package", "versions", "alpha", "--registry", self.registry)[0], 0
        )
        self.assertEqual(
            self.command(
                "package", "resolve", "alpha@1.0.0", "--registry", self.registry, "--output", path
            )[0],
            0,
        )
        self.assertEqual(self.command("package", "resolve", "--registry", self.registry)[0], 2)
        self.assertEqual(
            self.command(
                "package",
                "apply",
                path,
                "--registry",
                self.registry,
                "--project",
                self.project,
                "--apply",
            )[0],
            0,
        )
        self.assertEqual(
            self.command(
                "package", "resolve", "--empty", "--registry", self.registry, "--output", empty
            )[0],
            0,
        )
        self.assertEqual(
            self.command(
                "package",
                "apply",
                empty,
                "--previous",
                path,
                "--registry",
                self.registry,
                "--project",
                self.project,
                "--apply",
            )[0],
            0,
        )
        self.assertFalse(self.destination("alpha").exists())

    def test_verify_and_read_only_dashboard(self):
        lock = self.root / "package.json"
        output = self.root / "status.html"
        lock.write_text(json.dumps(resolve(self.registry, ["alpha@1.0.0"])))
        self.assertEqual(self.command("package", "verify", lock, "--project", self.project)[0], 1)
        reconcile(self.registry, self.lock("alpha@1.0.0"), {}, self.project, self.targets, True)
        self.assertEqual(self.command("package", "verify", lock, "--project", self.project)[0], 0)
        self.assertEqual(
            self.command(
                "package", "dashboard", lock, "--project", self.project, "--output", output
            )[0],
            0,
        )
        original = output.read_bytes()
        self.assertIn(b"AgentForge package status", original)
        self.assertIn(b"identical", original)
        self.assertEqual(
            self.command(
                "package", "dashboard", lock, "--project", self.project, "--output", output
            )[0],
            2,
        )
        self.assertEqual(output.read_bytes(), original)
        (self.destination("alpha") / "SKILL.md").write_text("changed")
        self.assertEqual(self.command("package", "verify", lock, "--project", self.project)[0], 1)

    def test_malformed_lock_rejected(self):
        path = self.root / "lock.json"
        for payload in (
            {"schema": 2, "packages": {}},
            {"schema": 1, "packages": {"bad": {}}},
            {"schema": 1, "packages": {"alpha": self.lock("alpha@1.0.0")["alpha"]}},
        ):
            path.write_text(json.dumps(payload))
            with self.assertRaises(SkillError):
                load_package_lock(path)
        path.write_text(json.dumps(resolve(self.registry, ["alpha@1.0.0"])))
        self.assertEqual(load_package_lock(path), self.lock("alpha@1.0.0"))

    def test_symlink_registry_component_rejected(self):
        try:
            (self.registry / "link").symlink_to(self.registry / "alpha", target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("Symlink creation unavailable")
        with self.assertRaises(SkillError):
            self.lock("link@1.0.0")
