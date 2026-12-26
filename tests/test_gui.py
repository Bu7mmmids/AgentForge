import tempfile
import unittest
from pathlib import Path

from agentforge.cli import SkillError
from agentforge.gui import Selection, Session


class GUISessionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.registry = Path(__file__).resolve().parents[1] / "registry"
        self.project = self.root / "project"
        self.project.mkdir()
        self.lock = self.root / "desired.json"
        self.session = Session()
        self.session.create_lock(self.registry, "release-check@1.0.0", self.lock)
        self.selection = Selection(self.registry, self.project, self.lock, None)

    def test_preview_apply_verify(self):
        with self.assertRaises(SkillError):
            self.session.apply(self.selection)
        preview = self.session.preview(self.selection)
        self.assertFalse(preview["applied"])
        self.assertFalse(any(self.project.iterdir()))
        self.assertTrue(self.session.apply(self.selection)["applied"])
        self.assertTrue(
            all(x["status"] == "identical" for x in self.session.verify(self.selection))
        )

    def test_changed_lock_rejected(self):
        self.session.preview(self.selection)
        other = self.root / "other.json"
        Session().create_lock(self.registry, "decision-record@1.0.0", other)
        self.lock.write_bytes(other.read_bytes())
        with self.assertRaises(SkillError):
            self.session.apply(self.selection)
        self.assertFalse(any(self.project.iterdir()))

    def test_update_remove_with_previous_lock(self):
        self.session.preview(self.selection)
        self.session.apply(self.selection)
        empty = self.root / "empty.json"
        self.session.create_lock(self.registry, "--empty", empty)
        chosen = Selection(self.registry, self.project, empty, self.lock)
        preview = self.session.preview(chosen)
        self.assertTrue(all(item["action"] == "remove" for item in preview["changes"]))
        result = self.session.apply(chosen)
        self.assertTrue(Path(result["backup"]).is_dir())

    def test_target_change_requires_new_preview(self):
        self.session.preview(self.selection)
        changed = Selection(self.registry, self.project, self.lock, None, "claude")
        with self.assertRaises(SkillError):
            self.session.apply(changed)
        self.assertFalse(any(self.project.iterdir()))

    def test_lock_not_overwritten_and_empty_explicit(self):
        with self.assertRaises(OSError):
            self.session.create_lock(self.registry, "decision-record@1.0.0", self.lock)
        with self.assertRaises(SkillError):
            self.session.create_lock(self.registry, "", self.root / "blank.json")
