import os
import json
import tempfile
import unittest
from pathlib import Path
from agentforge.cli import SkillError, compare, destination, install, manifest, build_lock, load_lock, verify_lock


class AgentForgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.skill = self.base / "example-skill"
        self.skill.mkdir()
        self.project = self.base / "project"
        self.project.mkdir()
        self.text = "---\nname: example-skill\ndescription: A test skill\n---\nReview the report.\n"
        (self.skill / "SKILL.md").write_text(self.text, encoding="utf-8")

    def test_valid_manifest(self):
        self.assertEqual(manifest(self.skill)["name"], "example-skill")

    def test_missing_manifest(self):
        (self.skill / "SKILL.md").unlink()
        with self.assertRaises(SkillError):
            manifest(self.skill)

    def test_mismatched_name(self):
        (self.skill / "SKILL.md").write_text(self.text.replace("example-skill", "other"))
        with self.assertRaises(SkillError):
            manifest(self.skill)

    def test_unsupported_fields(self):
        (self.skill / "SKILL.md").write_text(self.text.replace("description:", "extra: x\ndescription:"))
        with self.assertRaises(SkillError):
            manifest(self.skill)

    def test_duplicate_field(self):
        (self.skill / "SKILL.md").write_text(self.text.replace("description:", "name: other\ndescription:"))
        with self.assertRaises(SkillError):
            manifest(self.skill)

    def test_empty_body(self):
        (self.skill / "SKILL.md").write_text(self.text.split("Review")[0])
        with self.assertRaises(SkillError):
            manifest(self.skill)

    def test_preview_no_writes(self):
        result = install(self.skill, self.project, ["codex", "claude"])
        self.assertEqual([r["status"] for r in result], ["would-install"] * 2)
        self.assertEqual(list(self.project.iterdir()), [])

    def test_install_and_repeat(self):
        result = install(self.skill, self.project, ["codex", "claude"], True)
        self.assertEqual([r["status"] for r in result], ["installed"] * 2)
        for target in ("codex", "claude"):
            dest = destination(self.project, target, self.skill.name)
            self.assertEqual(compare(manifest(self.skill)["files"], dest)["status"], "identical")
        self.assertTrue(all(r["status"] == "unchanged" for r in install(self.skill, self.project, ["codex", "claude"], True)))

    def test_existing_conflict(self):
        install(self.skill, self.project, ["claude"], True)
        dest = destination(self.project, "claude", self.skill.name)
        (dest / "SKILL.md").write_text("local content")
        with self.assertRaises(SkillError):
            install(self.skill, self.project, ["codex", "claude"], True)
        self.assertFalse(destination(self.project, "codex", self.skill.name).exists())
        self.assertEqual((dest / "SKILL.md").read_text(), "local content")

    def test_drift_classification(self):
        install(self.skill, self.project, ["codex"], True)
        dest = destination(self.project, "codex", self.skill.name)
        (dest / "local.txt").write_text("local")
        (self.skill / "new.txt").write_text("new")
        (dest / "SKILL.md").write_text("changed")
        result = compare(manifest(self.skill)["files"], dest)
        self.assertEqual(result["added"], ["new.txt"])
        self.assertEqual(result["removed"], ["local.txt"])
        self.assertEqual(result["changed"], ["SKILL.md"])

    def test_source_symlink_rejected(self):
        try:
            (self.skill / "link").symlink_to(self.project, target_is_directory=True)
        except OSError:
            self.skipTest("Symbolic links unavailable")
        with self.assertRaises(SkillError):
            manifest(self.skill)

    def test_destination_symlink_rejected(self):
        try:
            (self.project / ".agents").symlink_to(self.base, target_is_directory=True)
        except OSError:
            self.skipTest("Symbolic links unavailable")
        with self.assertRaises(SkillError):
            install(self.skill, self.project, ["codex"], True)

    def test_copies_bundled_file_without_execution(self):
        (self.skill / "script.py").write_text("raise RuntimeError('never execute me')")
        install(self.skill, self.project, ["codex"], True)
        self.assertTrue((destination(self.project, "codex", self.skill.name) / "script.py").is_file())

    def test_bundled_examples(self):
        root = Path(__file__).resolve().parents[1] / "skills"
        for skill in root.iterdir():
            with self.subTest(skill=skill):
                self.assertEqual(manifest(skill)["name"], skill.name)

    def test_lock_roundtrip_and_drift(self):
        install(self.skill, self.project, ["codex", "claude"], True)
        lock = self.base / "skills.lock.json"
        lock.write_text(json.dumps(build_lock([self.skill]), sort_keys=True), encoding="utf-8")
        data = load_lock(lock)
        self.assertEqual(verify_lock(data, self.project, ["codex"])["codex"][self.skill.name]["status"], "identical")
        (destination(self.project, "claude", self.skill.name) / "SKILL.md").write_text("changed")
        self.assertEqual(verify_lock(data, self.project, ["claude"])["claude"][self.skill.name]["status"], "drift")

    def test_lock_duplicate_skill(self):
        with self.assertRaises(SkillError):
            build_lock([self.skill, self.skill])

    def test_lock_rejects_invalid_name_and_path(self):
        lock = self.base / "skills.lock.json"
        for name, path in [("../outside", "SKILL.md"), ("example-skill", "../escape")]:
            with self.subTest(name=name, path=path):
                lock.write_text(json.dumps({"schema": 1, "skills": {name: {"SKILL.md": "a"*64, path: "a"*64}}}))
                with self.assertRaises(SkillError):
                    load_lock(lock)

    def test_lock_rejects_duplicate_keys(self):
        lock = self.base / "skills.lock.json"
        lock.write_text('{"schema": 1,"schema": 1,"skills": {}}')
        with self.assertRaises(SkillError):
            load_lock(lock)

    def test_lock_reports_missing_skill(self):
        data = build_lock([self.skill])
        self.assertEqual(verify_lock(data, self.project, ["codex"])["codex"][self.skill.name]["status"], "missing")
