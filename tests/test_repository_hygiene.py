"""Regression checks for documentation and immutable CI action references."""

import re
import unittest
from pathlib import Path

from agentforge import __version__

ROOT = Path(__file__).resolve().parents[1]


class RepositoryHygieneTests(unittest.TestCase):
    def test_package_version_matches_release_docs(self):
        pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        trial = (ROOT / "docs" / "TRIAL.md").read_text(encoding="utf-8")
        changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn(f'version = "{__version__}"', pyproject)
        self.assertIn(f"agentforge_local-{__version__}-py3-none-any.whl", trial)
        self.assertIn(f"## {__version__}", changelog)

    def test_documentation_local_links_resolve(self):
        documents = [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md"))]
        for document in documents:
            for link in re.findall(r"\]\(([^)]+)\)", document.read_text(encoding="utf-8")):
                path = link.split("#", 1)[0]
                if not path or "://" in path:
                    continue
                with self.subTest(document=document.name, link=link):
                    self.assertTrue((document.parent / path).exists(), link)

    def test_external_workflow_actions_use_immutable_refs(self):
        for workflow in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
            source = workflow.read_text(encoding="utf-8")
            for action in re.findall(r"(?m)^\s*- uses:\s*([^\s#]+)", source):
                if action.startswith("./"):
                    continue
                with self.subTest(workflow=workflow.name, action=action):
                    self.assertRegex(action, r"^[\w.-]+/[\w./-]+@[0-9a-f]{40}$")

    def test_checkout_does_not_persist_credentials(self):
        for workflow in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
            source = workflow.read_text(encoding="utf-8")
            checkouts = re.findall(r"(?m)^\s*- uses: actions/checkout@[^\n]+", source)
            self.assertTrue(checkouts, workflow.name)
            for match in re.finditer(r"(?m)^([ ]*)- uses: actions/checkout@[^\n]+\n", source):
                following = source[match.end() :]
                indent = match.group(1)
                with self.subTest(workflow=workflow.name):
                    self.assertTrue(
                        following.startswith(
                            indent + "  with:\n" + indent + "    persist-credentials: false\n"
                        )
                    )

    def test_candidate_signing_requires_manual_main_build(self):
        source = (ROOT / ".github" / "workflows" / "attested-candidate.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn("on:\n  workflow_dispatch:\n", source)
        self.assertIn("if: github.ref == 'refs/heads/main'", source)
        self.assertNotIn("contents: write", source)
        self.assertNotIn("pull_request", source)
        self.assertIn("id-token: write", source)
        self.assertIn("attestations: write", source)
        self.assertLess(
            source.index("python scripts/check_wheel.py"), source.index("actions/attest@")
        )
        self.assertLess(
            source.index("gh attestation verify"), source.index("actions/upload-artifact@")
        )
