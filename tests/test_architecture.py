"""Regression checks for the refactored boundaries."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from agentforge import cli, filesystem, locks, package_index, packages, transactions
from agentforge.workspace import TARGETS

REGISTRY = Path(__file__).resolve().parents[1] / "registry"


class ArchitectureTests(unittest.TestCase):
    def test_compatibility_exports(self):
        self.assertIs(cli.inventory, filesystem.inventory)
        self.assertIs(cli.build_lock, locks.build_lock)
        self.assertIs(packages.resolve, package_index.resolve)
        self.assertIs(packages.reconcile, transactions.reconcile)

    def test_cli_does_not_require_tk(self):
        result = subprocess.run(
            [
                sys.executable,
                "-c",
                "import sys; sys.modules['tkinter'] = None; "
                "from agentforge.cli import main; main(['--version'])",
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertTrue(result.stdout.startswith("agentforge "))

    def test_planning_never_creates_project_directories(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            lock = package_index.resolve(REGISTRY, ["release-check@1.0.0"])
            plan = transactions.plan_changes(root, lock["packages"], {}, list(TARGETS))
            self.assertEqual(len(plan), 2)
            self.assertTrue(all(change.action == "install" for change in plan))
            self.assertEqual(list(root.iterdir()), [])
