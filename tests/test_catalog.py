"""Exercise local catalog discovery and project list without running skills."""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agentforge.cli import SkillError, catalog, install, list_installed, main


class CatalogTests(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name)
        self.sources = self.root / "sources"
        self.sources.mkdir()
        self.project = self.root / "project"
        self.project.mkdir()
        for name, desc in (("alpha", "Review changes"), ("beta", "Write documentation")):
            skill = self.sources / name
            skill.mkdir()
            (skill / "SKILL.md").write_text(
                f"---\nname: {name}\ndescription: {desc}\n---\nReview it.\n"
            )
            (skill / "script.py").write_text("raise RuntimeError('must never execute')")

    def command(self, *args):
        output, errors = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            status = main(list(map(str, args)))
        return status, output.getvalue(), errors.getvalue()

    def test_catalog_search_and_validation(self):
        self.assertEqual([x["name"] for x in catalog(self.sources)], ["alpha", "beta"])
        self.assertEqual(
            [x["name"] for x in catalog(self.sources, query="DOCUMENTATION")], ["beta"]
        )
        malformed = self.sources / "broken"
        malformed.mkdir()
        status, out, err = self.command("catalog", "--source", self.sources, "--query", "alpha")
        self.assertEqual((status, err), (1, ""))
        self.assertEqual(
            [(x["name"], x["status"]) for x in json.loads(out)],
            [("alpha", "valid"), ("broken", "invalid")],
        )

    def test_list_empty_then_installed(self):
        self.assertEqual(
            list_installed(self.project, ["codex", "claude"]), {"codex": [], "claude": []}
        )
        install(self.sources / "alpha", self.project, ["claude"], True)
        status, out, err = self.command("list", "--project", self.project)
        self.assertEqual((status, err), (0, ""))
        self.assertEqual(json.loads(out)["claude"][0]["name"], "alpha")
        self.assertEqual(json.loads(out)["claude"][0]["status"], "present")
        self.assertEqual(json.loads(out)["codex"], [])

    def test_list_reports_invalid_entries_without_reading(self):
        installed = self.project / ".agents/skills"
        installed.mkdir(parents=True)
        (installed / "file.txt").write_text("private")
        (installed / "missing").mkdir()
        (installed / "INVALID").mkdir()
        with patch(
            "agentforge.workspace.inventory", side_effect=AssertionError("must not inspect")
        ):
            result = list_installed(self.project, ["codex"])["codex"]
        self.assertEqual(
            {x["name"]: x["status"] for x in result},
            {
                "INVALID": "unsupported-name",
                "file.txt": "unsupported-entry",
                "missing": "missing-or-unsupported-manifest",
            },
        )

    def test_list_target_and_catalog_missing(self):
        self.assertEqual(self.command("catalog", "--source", self.root / "missing")[0], 2)
        self.assertEqual(
            json.loads(self.command("list", "--target", "claude", "--project", self.project)[1]),
            {"claude": []},
        )

    def test_linked_entries_are_never_traversed(self):
        installed = self.project / ".agents/skills"
        installed.mkdir(parents=True)
        try:
            (self.sources / "linked").symlink_to(self.sources / "alpha", target_is_directory=True)
            (installed / "linked").symlink_to(self.sources / "alpha", target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("Symlink creation unavailable")
        self.assertEqual([x["name"] for x in catalog(self.sources)], ["alpha", "beta"])
        self.assertEqual(
            list_installed(self.project, ["codex"])["codex"][0]["status"], "unsupported-link"
        )

    def test_listing_bound(self):
        with patch("agentforge.filesystem.MAX_ENTRIES", 1):
            with self.assertRaisesRegex(SkillError, "listing limit"):
                catalog(self.sources)
