"""Realistic YAML frontmatter and refusal cases for the optional parser."""

import importlib.util
import tempfile
import unittest
from pathlib import Path

from agentforge.cli import SkillError, build_lock, install, manifest


@unittest.skipUnless(importlib.util.find_spec("yaml"), "Optional PyYAML extra not installed")
class StandardProfileTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "example-skill"
        self.root.mkdir()
        self.project = Path(self.tmp.name) / "project"
        self.project.mkdir()

    def write(self, front):
        p = self.root / "SKILL.md"
        p.write_text(
            "---\n" + front + "\n---\n# Instructions\nReview the provided files.\n",
            encoding="utf-8",
        )
        return p

    def test_standard_fields_and_multiline_description(self):
        p = self.write(
            """name: example-skill
description: >
  Review project documentation.
  Use when a maintainer requests a release review.
license: MIT
compatibility: Python 3.10+
metadata:
  author: example
  version: "1.0"
allowed-tools: Read
""".rstrip()
        )
        before = p.read_bytes()
        info = manifest(self.root, "standard")
        self.assertIn("release review", info["description"])
        self.assertEqual(info["metadata"]["version"], "1.0")
        self.assertEqual(info["allowed-tools"], "Read")
        install(self.root, self.project, ["codex", "claude"], True, "standard")
        self.assertEqual(
            (self.project / ".agents/skills/example-skill/SKILL.md").read_bytes(), before
        )
        self.assertEqual(
            build_lock([self.root], "standard")["skills"]["example-skill"], info["files"]
        )
        self.assertEqual(p.read_bytes(), before)
        with self.assertRaises(SkillError):
            manifest(self.root)

    def test_standard_duplicate_fields(self):
        for extra in ["name: other", "metadata:\n  version: '1'\n  version: '2'"]:
            self.write("name: example-skill\ndescription: Test\n" + extra)
            with self.subTest(extra=extra), self.assertRaises(SkillError):
                manifest(self.root, "standard")

    def test_unknown_extensions_and_nonstrings(self):
        for extra in [
            "unknown-key: x",
            "metadata:\n  version: 1",
            "metadata:\n  1: x",
            "compatibility: 42",
            "allowed-tools: [Read]",
        ]:
            self.write("name: example-skill\ndescription: Test\n" + extra)
            with self.subTest(extra=extra), self.assertRaises(SkillError):
                manifest(self.root, "standard")

    def test_malformed_and_unsafe_yaml(self):
        for desc in ["[unclosed", "!!python/object:builtins.object {}", "&shared Test"]:
            self.write("name: example-skill\ndescription: " + desc)
            with self.subTest(desc=desc), self.assertRaises(SkillError):
                manifest(self.root, "standard")

    def test_standard_limits(self):
        for extra in [
            "compatibility: " + "x" * 501,
            "metadata: " + "[" * 10 + "x" + "]" * 10,
            "license: " + "x" * 65536,
        ]:
            self.write("name: example-skill\ndescription: Test\n" + extra)
            with self.subTest(extra=extra[:20]), self.assertRaises(SkillError):
                manifest(self.root, "standard")

    def test_yaml_document_must_be_mapping(self):
        self.write("- item\n- another")
        with self.assertRaisesRegex(SkillError, "Expected a YAML mapping"):
            manifest(self.root, "standard")
