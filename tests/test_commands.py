"""End-to-end command behavior and malformed-input boundary cases."""

import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agentforge.cli import SkillError, build_lock, install, load_lock, main, manifest


class CommandTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.skill = self.root / "demo-skill"
        self.skill.mkdir()
        self.project = self.root / "project"
        self.project.mkdir()
        self.manifest_path = self.skill / "SKILL.md"
        self.valid = "---\nname: demo-skill\n\ndescription: 'Review the result'\n---\nReview it.\n"
        self.manifest_path.write_text(self.valid, encoding="utf-8")
        self.lock = self.root / "skills.lock.json"

    def command(self, *args):
        output, errors = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            status = main(list(map(str, args)))
        return status, output.getvalue(), errors.getvalue()

    def test_cli_validate_inspect_install_diff_lock_and_verify(self):
        status, out, _ = self.command("validate", self.skill)
        self.assertEqual(status, 0)
        self.assertIn("Valid portable skill", out)
        status, out, _ = self.command("inspect", self.skill)
        self.assertEqual(status, 0)
        self.assertEqual(json.loads(out)["name"], "demo-skill")
        status, out, _ = self.command("install", self.skill, "--project", self.project)
        self.assertEqual(status, 0)
        self.assertEqual(json.loads(out)[0]["status"], "would-install")
        self.assertEqual(list(self.project.iterdir()), [])
        self.assertEqual(self.command("diff", self.skill, "--project", self.project)[0], 1)
        self.assertEqual(
            self.command("install", self.skill, "--project", self.project, "--apply")[0], 0
        )
        self.assertEqual(self.command("diff", self.skill, "--project", self.project)[0], 0)
        status, out, _ = self.command("lock", self.skill)
        self.assertEqual(status, 0)
        self.lock.write_text(out, encoding="utf-8")
        self.assertEqual(
            self.command("verify-lock", self.lock, "--project", self.project, "--strict")[0], 0
        )
        (self.project / ".claude/skills/extra").mkdir()
        self.assertEqual(
            self.command("verify-lock", self.lock, "--project", self.project, "--strict")[0], 1
        )

    def test_lock_output_is_utf8_lf_and_exclusive(self):
        status, out, errors = self.command("lock", self.skill, "--output", self.lock)
        self.assertEqual((status, out, errors), (0, "", ""))
        original = self.lock.read_bytes()
        self.assertTrue(original.endswith(b"\n"))
        self.assertNotIn(b"\r", original)
        self.assertEqual(json.loads(original.decode("utf-8")), build_lock([self.skill]))
        self.manifest_path.write_text(self.valid + "\nA change.\n", encoding="utf-8")
        self.assertEqual(self.command("lock", self.skill, "--output", self.lock)[0], 2)
        self.assertEqual(self.lock.read_bytes(), original)

    def test_lock_output_invalid_source_does_not_create_file(self):
        self.manifest_path.unlink()
        self.assertEqual(self.command("lock", self.skill, "--output", self.lock)[0], 2)
        self.assertFalse(self.lock.exists())

    def test_lock_output_rejects_link_to_existing_file(self):
        target = self.root / "existing.json"
        target.write_bytes(b"protected")
        try:
            self.lock.symlink_to(target)
        except (OSError, NotImplementedError):
            self.skipTest("Symlink creation unavailable")
        self.assertEqual(self.command("lock", self.skill, "--output", self.lock)[0], 2)
        self.assertEqual(target.read_bytes(), b"protected")
        self.assertTrue(self.lock.is_symlink())

    def test_lock_output_removes_partial_file_after_write_error(self):
        original_open = Path.open

        class FailedWrite:
            def __enter__(self):
                return self

            def write(self, data):
                raise OSError("simulated disk write failure")

            def __exit__(self, *args):
                return False

        def open_path(path, *args, **kwargs):
            if path == self.lock and args == ("xb",):
                with original_open(path, "xb") as file:
                    file.write(b"partial")
                return FailedWrite()
            return original_open(path, *args, **kwargs)

        with patch.object(Path, "open", open_path):
            self.assertEqual(self.command("lock", self.skill, "--output", self.lock)[0], 2)
        self.assertFalse(self.lock.exists())

    def test_lock_output_requires_existing_parent(self):
        output = self.root / "missing-parent" / "skills.lock.json"
        self.assertEqual(self.command("lock", self.skill, "--output", output)[0], 2)
        self.assertFalse(output.parent.exists())

    def test_cli_error_has_stderr_and_no_success_json(self):
        self.manifest_path.unlink()
        status, out, error = self.command("inspect", self.skill)
        self.assertEqual((status, out), (2, ""))
        self.assertIn("Missing SKILL.md", error)

    def test_manifest_invalid_encodings_and_syntax(self):
        cases = [
            b"\xff\xfe",
            b"name: demo-skill\n",
            b"---\nname: demo-skill\n",
            self.valid.replace("'Review the result'", "'unclosed").encode(),
            self.valid.replace("'Review the result'", "").encode(),
            self.valid.replace("'Review the result'", "x" * 1025).encode(),
        ]
        for data in cases:
            with self.subTest(data=data[:50]):
                self.manifest_path.write_bytes(data)
                with self.assertRaises(SkillError):
                    manifest(self.skill)
        self.manifest_path.write_text(self.valid)
        with self.assertRaises(SkillError):
            manifest(self.skill, "unknown")

    def test_non_directory_destinations(self):
        missing = self.root / "missing"
        self.assertEqual(self.command("install", self.skill, "--project", missing)[0], 2)
        (self.project / ".agents").write_text("collision")
        self.assertEqual(self.command("install", self.skill, "--project", self.project)[0], 2)

    def test_copy_failure_cleans_partial_skill(self):
        dest = self.project / ".agents/skills/demo-skill"

        def corrupt(source, destination, **kwargs):
            (destination / "SKILL.md").write_text("different")

        with patch("agentforge.workspace.shutil.copytree", side_effect=corrupt):
            with self.assertRaisesRegex(SkillError, "Copied contents differ"):
                install(self.skill, self.project, ["codex"], True)
        self.assertFalse(dest.exists())

    def test_file_size_and_empty_lock_sources(self):
        with patch("agentforge.filesystem.MAX_BYTES", 10):
            with self.assertRaisesRegex(SkillError, "inspection limit"):
                manifest(self.skill)
        with self.assertRaises(SkillError):
            build_lock([])

    def test_lock_malformed_schema_and_entry_types(self):
        cases = [
            b"not JSON",
            b'{"schema":2,"skills":{}}',
            b'{"schema":1,"skills":{}}',
            b'{"schema":1,"skills":{"demo-skill":{}}}',
            b'{"schema":1,"skills":{"demo-skill":{"SKILL.md":10}}}',
        ]
        for data in cases:
            with self.subTest(data=data):
                self.lock.write_bytes(data)
                self.assertEqual(
                    self.command("verify-lock", self.lock, "--project", self.project)[0], 2
                )
        self.lock.write_text(json.dumps(build_lock([self.skill])))
        with patch("agentforge.locks.MAX_ENTRIES", 0):
            with self.assertRaisesRegex(SkillError, "maximum entry"):
                load_lock(self.lock)
        with patch("agentforge.locks.MAX_BYTES", 10):
            with self.assertRaisesRegex(SkillError, "Lockfile exceeds"):
                load_lock(self.lock)

    @unittest.skipUnless(hasattr(os, "mkfifo"), "FIFO unavailable on this OS")
    def test_fifo_in_skill_tree_rejected_without_reading(self):
        os.mkfifo(self.skill / "pipe")
        with self.assertRaisesRegex(SkillError, "Not a regular file"):
            manifest(self.skill)

    def test_missing_skill_directory(self):
        self.assertEqual(self.command("validate", self.root / "absent-skill")[0], 2)

    def test_optional_yaml_dependency_missing_is_explained(self):
        import sys

        with patch.dict(sys.modules, {"yaml": None}):
            status, out, errors = self.command("validate", self.skill, "--profile", "standard")
        self.assertEqual((status, out), (2, ""))
        self.assertIn("requires PyYAML", errors)
