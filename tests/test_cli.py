import json
import os
import tempfile
import unittest
from pathlib import Path

from agentforge.cli import (
    SkillError,
    build_lock,
    compare,
    destination,
    install,
    load_lock,
    manifest,
    verify_lock,
)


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
        (self.skill / "SKILL.md").write_text(
            self.text.replace("description:", "extra: x\ndescription:")
        )
        with self.assertRaises(SkillError):
            manifest(self.skill)

    def test_duplicate_field(self):
        (self.skill / "SKILL.md").write_text(
            self.text.replace("description:", "name: other\ndescription:")
        )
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
        self.assertTrue(
            all(
                r["status"] == "unchanged"
                for r in install(self.skill, self.project, ["codex", "claude"], True)
            )
        )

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
        self.assertTrue(
            (destination(self.project, "codex", self.skill.name) / "script.py").is_file()
        )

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
        self.assertEqual(
            verify_lock(data, self.project, ["codex"])["codex"][self.skill.name]["status"],
            "identical",
        )
        (destination(self.project, "claude", self.skill.name) / "SKILL.md").write_text("changed")
        self.assertEqual(
            verify_lock(data, self.project, ["claude"])["claude"][self.skill.name]["status"],
            "drift",
        )

    def test_lock_duplicate_skill(self):
        with self.assertRaises(SkillError):
            build_lock([self.skill, self.skill])

    def test_lock_rejects_invalid_name_and_path(self):
        lock = self.base / "skills.lock.json"
        for name, path in [("../outside", "SKILL.md"), ("example-skill", "../escape")]:
            with self.subTest(name=name, path=path):
                lock.write_text(
                    json.dumps(
                        {"schema": 1, "skills": {name: {"SKILL.md": "a" * 64, path: "a" * 64}}}
                    )
                )
                with self.assertRaises(SkillError):
                    load_lock(lock)

    def test_lock_rejects_duplicate_keys(self):
        lock = self.base / "skills.lock.json"
        lock.write_text('{"schema": 1,"schema": 1,"skills": {}}')
        with self.assertRaises(SkillError):
            load_lock(lock)

    def test_lock_reports_missing_skill(self):
        data = build_lock([self.skill])
        self.assertEqual(
            verify_lock(data, self.project, ["codex"])["codex"][self.skill.name]["status"],
            "missing",
        )

    def test_strict_detects_only_unlisted_selected_target(self):
        install(self.skill, self.project, ["codex", "claude"], True)
        root = destination(self.project, "claude", self.skill.name).parent
        (root / "unreviewed").mkdir()
        (root / "unreviewed" / "script.py").write_text("raise RuntimeError('never execute')")
        (root / "loose.txt").write_text("unexpected")
        data = build_lock([self.skill])
        self.assertNotIn("unreviewed", verify_lock(data, self.project, ["claude"])["claude"])
        result = verify_lock(data, self.project, ["codex", "claude"], strict=True)
        self.assertEqual(result["claude"]["unreviewed"]["status"], "unlisted")
        self.assertEqual(result["claude"]["loose.txt"]["status"], "unlisted")
        self.assertEqual(set(result["codex"]), {self.skill.name})

    def test_strict_reports_symlink_without_following(self):
        install(self.skill, self.project, ["codex"], True)
        root = destination(self.project, "codex", self.skill.name).parent
        try:
            (root / "unlisted-link").symlink_to(self.base, target_is_directory=True)
        except OSError:
            self.skipTest("Symbolic links unavailable")
        result = verify_lock(build_lock([self.skill]), self.project, ["codex"], strict=True)
        self.assertEqual(result["codex"]["unlisted-link"]["status"], "unlisted")

    def test_strict_missing_root_still_reports_missing(self):
        result = verify_lock(build_lock([self.skill]), self.project, ["codex"], strict=True)
        self.assertEqual(result["codex"][self.skill.name]["status"], "missing")

    def test_nonportable_names_rejected_by_lock_parser(self):
        lock = self.base / "skills.lock.json"
        for name in (
            "CON.txt",
            "folder/NUL",
            "COM¹.log",
            "bad?.txt",
            "name.",
            "name ",
            "a\\b",
            "a:b",
            "a/../b",
        ):
            with self.subTest(name=name):
                lock.write_text(
                    json.dumps(
                        {
                            "schema": 1,
                            "skills": {self.skill.name: {"SKILL.md": "a" * 64, name: "b" * 64}},
                        }
                    )
                )
                with self.assertRaises(SkillError):
                    load_lock(lock)

    def test_casefold_and_normalization_collisions_rejected(self):
        lock = self.base / "skills.lock.json"
        for left, right in (("Docs/a.txt", "docs/b.txt"), ("caf\u00e9/a.txt", "cafe\u0301/b.txt")):
            with self.subTest(left=left, right=right):
                lock.write_text(
                    json.dumps(
                        {
                            "schema": 1,
                            "skills": {
                                self.skill.name: {
                                    "SKILL.md": "a" * 64,
                                    left: "b" * 64,
                                    right: "c" * 64,
                                }
                            },
                        }
                    )
                )
                with self.assertRaises(SkillError):
                    load_lock(lock)

    def test_lock_rejects_file_as_parent(self):
        lock = self.base / "skills.lock.json"
        lock.write_text(
            json.dumps(
                {
                    "schema": 1,
                    "skills": {
                        self.skill.name: {
                            "SKILL.md": "a" * 64,
                            "docs": "b" * 64,
                            "docs/file.txt": "c" * 64,
                        }
                    },
                }
            )
        )
        with self.assertRaises(SkillError):
            load_lock(lock)

    def test_inventory_rejects_nonportable_name_when_filesystem_permits(self):
        invalid = self.skill / "bad:name"
        if os.name == "nt":
            self.skipTest("Windows reserves the name before AgentForge can inspect it")
        invalid.write_text("content")
        with self.assertRaises(SkillError):
            build_lock([self.skill])

    def test_inventory_entry_count_bound(self):
        from unittest.mock import patch

        (self.skill / "extra").mkdir()
        with patch("agentforge.filesystem.MAX_ENTRIES", 1):
            with self.assertRaises(SkillError):
                build_lock([self.skill])

    def test_reparse_point_detection(self):
        from types import SimpleNamespace
        from unittest.mock import patch

        from agentforge.cli import linked

        with patch.object(
            Path, "lstat", return_value=SimpleNamespace(st_mode=0o040755, st_file_attributes=0x400)
        ):
            self.assertTrue(linked(self.skill))

    def test_reserved_skill_name_rejected_in_lock(self):
        lock = self.base / "skills.lock.json"
        lock.write_text(json.dumps({"schema": 1, "skills": {"con": {"SKILL.md": "a" * 64}}}))
        with self.assertRaises(SkillError):
            load_lock(lock)

    def test_lock_path_depth_length_and_surrogate_limits(self):
        from agentforge.cli import validate_relative_path

        for rel in ("a/" * 65 + "file", "a" * 256, "\ud800", "😀" * 128):
            with self.subTest(relative=repr(rel)):
                with self.assertRaises(SkillError):
                    validate_relative_path(rel)

    def test_lock_rejects_nonregular_and_linked_file(self):
        with self.assertRaises(SkillError):
            load_lock(self.project)
        target = self.base / "lock.json"
        target.write_text(json.dumps(build_lock([self.skill])), encoding="utf-8")
        path = self.base / "linked.json"
        try:
            path.symlink_to(target)
        except OSError:
            self.skipTest("Symbolic links unavailable")
        with self.assertRaises(SkillError):
            load_lock(path)

    def test_build_lock_rejects_overlimit_serialization(self):
        from unittest.mock import patch

        # Source is smaller than the canonical, formatted lock document.
        with patch("agentforge.locks.MAX_BYTES", 100):
            with self.assertRaisesRegex(SkillError, "Generated lockfile"):
                build_lock([self.skill])
