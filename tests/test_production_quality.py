"""Guard public APIs and exercise failure paths without network or real GUI."""

import contextlib
import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

from agentforge.errors import SkillError
from agentforge.gui import Selection, Session, launch
from agentforge.onboarding import demo, print_doctor
from agentforge.package_index import load_package_lock, read_json, resolve
from agentforge.recovery import durable_new, recover, recovery_entries
from agentforge.registry import fetch_bundle, make_bundle, parse_bundle, unpack_bundle
from agentforge.transactions import reconcile
from agentforge.workspace import destination


class ProductionQualityTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.project = self.root / "project"
        self.project.mkdir()
        self.registry = Path(__file__).resolve().parents[1] / "registry"
        self.lock = resolve(self.registry, ["release-check@1.0.0"])["packages"]
        self.hashes = self.lock["release-check"]["files"]

    def test_destination_rejects_unsafe_direct_library_inputs(self):
        for target, name in (
            ("invalid", "release-check"),
            ("codex", "../outside"),
            ("claude", str(self.root / "outside")),
            ("claude", "CON"),
            ("claude", "con"),
            ("codex", "a" * 65),
        ):
            with self.subTest(target=target, name=name), self.assertRaises(SkillError):
                destination(self.project, target, name)
        self.assertEqual(destination(self.project, "codex", ""), self.project / ".agents/skills")
        self.assertFalse(any(self.project.iterdir()))

    def test_unpack_revalidates_direct_records_before_writing(self):
        records = parse_bundle(make_bundle(self.registry))
        entry = records["release-check", "1.0.0"]
        unsafe = {
            **entry,
            "files": {**entry["files"], "../../../../escape": entry["files"]["SKILL.md"]},
        }
        output = self.root / "unpacked"
        with self.assertRaises(SkillError):
            unpack_bundle({("release-check", "1.0.0"): unsafe}, output, True)
        with self.assertRaisesRegex(SkillError, "record keys"):
            unpack_bundle({("wrong-name", "1.0.0"): entry}, output, True)
        self.assertFalse(output.exists())
        self.assertFalse((self.root / "escape").exists())

    def test_doctor_prints_target_paths_without_writes(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            print_doctor(self.project, False)
        for target in ("codex", "claude"):
            self.assertIn(str(destination(self.project, target, "")), out.getvalue())
        self.assertFalse(any(self.project.iterdir()))

    def test_demo_refuses_unexpected_results(self):
        with patch("agentforge.onboarding.sync_lock", return_value=[]):
            with self.assertRaisesRegex(SkillError, "preview"):
                demo()
        fake = {"claude": {"demo-skill": {"status": "missing"}}}
        with patch("agentforge.onboarding.verify_lock", return_value=fake):
            with self.assertRaisesRegex(SkillError, "verification"):
                demo()
        fake["claude"]["demo-skill"]["status"] = "identical"
        with patch("agentforge.onboarding.verify_lock", return_value=fake):
            with self.assertRaisesRegex(SkillError, "deliberate change"):
                demo()

    def test_gui_invalid_target_and_empty_review(self):
        desired = self.root / "desired.json"
        desired.write_text(json.dumps({"schema": 1, "packages": self.lock}), encoding="utf-8")
        gui = Session()
        invalid = Selection(self.registry, self.project, desired, None, "invalid")
        for operation in (gui.preview, gui.verify):
            with self.assertRaisesRegex(SkillError, "Invalid target"):
                operation(invalid)
        empty = self.root / "empty.json"
        gui.create_lock(self.registry, "--empty", empty)
        with self.assertRaisesRegex(SkillError, "Empty desired lock"):
            gui.preview(Selection(self.registry, self.project, empty, None))
        self.assertFalse(any(self.project.iterdir()))

    def test_gui_launch_without_tk(self):
        with patch.dict("sys.modules", {"tkinter": None}):
            with self.assertRaisesRegex(SkillError, "Tk support"):
                launch()

    def test_recovery_rejects_malformed_or_duplicate_plan(self):
        tx = self.project / ".agentforge-transaction-qa"
        tx.mkdir()
        plan = tx / "recovery.json"
        row = {"name": "release-check", "target": "codex", "old": self.hashes, "new": None}
        invalid = [
            {"schema": True, "entries": [row]},
            {"schema": 1, "entries": []},
            {"schema": 1, "entries": [None]},
            {"schema": 1, "entries": [row, row]},
            {"schema": 1, "entries": [{**row, "new": self.hashes}]},
        ]
        for data in invalid:
            plan.write_text(json.dumps(data), encoding="utf-8")
            with self.subTest(data=data), self.assertRaises(SkillError):
                recovery_entries(tx)
        with self.assertRaises(SkillError):
            recover(self.project, ".agentforge-transaction-absent")
        with patch("agentforge.recovery.MAX_BYTES", 1), self.assertRaises(SkillError):
            durable_new(tx / "too-big.json", {})
        self.assertFalse((tx / "too-big.json").exists())

    def test_recovery_refuses_unexpected_backup_and_stage(self):
        tx = self.project / ".agentforge-transaction-qa"
        tx.mkdir()
        entry = {"name": "release-check", "target": "codex", "old": self.hashes, "new": None}
        durable_new(tx / "recovery.json", {"schema": 1, "entries": [entry]})
        with self.assertRaisesRegex(SkillError, "Missing original"):
            recover(self.project, tx.name)
        for dirname, message in (("backup", "backup differs"), ("staged", "Staged recovery")):
            folder = tx / dirname / "codex" / "release-check"
            folder.mkdir(parents=True)
            file = folder / "SKILL.md"
            file.write_text("unexpected bytes", encoding="utf-8")
            with self.subTest(dirname=dirname), self.assertRaisesRegex(SkillError, message):
                recover(self.project, tx.name, True)
            self.assertEqual(file.read_text(encoding="utf-8"), "unexpected bytes")
            file.unlink()
            folder.rmdir()
        self.assertFalse(destination(self.project, "codex", "release-check").exists())

    def test_json_and_registry_errors_are_actionable(self):
        bad = self.root / "bad.json"
        bad.write_bytes(b"not-json")
        with self.assertRaisesRegex(SkillError, "Invalid JSON"):
            read_json(bad)
        with self.assertRaisesRegex(SkillError, "bounded"):
            read_json(bad, 1)
        with self.assertRaises(SkillError):
            parse_bundle(b"not-json")
        output = self.root / "bundle.json"
        with patch("agentforge.registry.urllib.request.build_opener") as opener:
            opener.return_value.open.side_effect = urllib.error.URLError("offline")
            with self.assertRaisesRegex(SkillError, "Registry download failed"):
                fetch_bundle("owner/repo", "a" * 40, "b" * 64, output)
        self.assertFalse(output.exists())

    def test_dependency_cycles_and_selection_limits(self):
        path = self.root / "lock.json"
        changed = json.loads(json.dumps(self.lock))
        changed["release-check"]["requires"] = {"release-check": "1.0.0"}
        path.write_text(json.dumps({"schema": 1, "packages": changed}), encoding="utf-8")
        with self.assertRaisesRegex(SkillError, "Dependency cycle"):
            load_package_lock(path)
        with patch("agentforge.package_index.MAX_PACKAGES", 0):
            with self.assertRaisesRegex(SkillError, "selection exceeds"):
                resolve(self.registry, ["release-check@1.0.0"])
        with self.assertRaisesRegex(SkillError, "NAME@"):
            resolve(self.registry, ["release-check"])

    def test_staging_and_cleanup_failures_preserve_state(self):
        with (
            patch("agentforge.transactions.inventory", return_value={}),
            self.assertRaisesRegex(SkillError, "Staged package differs"),
        ):
            reconcile(self.registry, self.lock, {}, self.project, ["codex"], True)
        self.assertFalse(destination(self.project, "codex", "release-check").exists())
        with patch("agentforge.transactions.shutil.rmtree", side_effect=OSError("cleanup blocked")):
            result = reconcile(self.registry, self.lock, {}, self.project, ["codex"], True)
        self.assertTrue(result["applied"])
        self.assertTrue(result["backup"])
        self.assertTrue(destination(self.project, "codex", "release-check").exists())
