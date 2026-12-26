"""Regression checks for actual read limits and discoverable command help."""

import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from agentforge.cli import main
from agentforge.errors import SkillError
from agentforge.filesystem import inventory, read_bounded
from agentforge.locks import load_lock
from agentforge.package_index import read_json
from agentforge.registry import load_bundle


class QualityFollowupTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def test_reader_reads_at_most_limit_plus_one(self):
        path = self.root / "content"
        path.write_bytes(b"12345")
        self.assertEqual(read_bounded(path, 5, "oversized"), b"12345")
        with self.assertRaisesRegex(SkillError, "oversized"):
            read_bounded(path, 4, "oversized")
        stream = io.BytesIO(b"123456789")
        read = Mock(wraps=stream.read)
        with (
            patch.object(stream, "read", read),
            patch.object(Path, "open", return_value=stream),
            self.assertRaisesRegex(SkillError, "oversized"),
        ):
            read_bounded(path, 3, "oversized")
        read.assert_called_once_with(4)
        self.assertTrue(stream.closed)

    def test_inventory_counts_bytes_actually_read(self):
        (self.root / "first").write_bytes(b"x")
        (self.root / "second").write_bytes(b"y")
        # The preflight stat reports 1 byte per file, but actual reads see 3.
        original = Path.open

        def growing_read(path, *args, **kwargs):
            if path.parent == self.root and args == ("rb",):
                return io.BytesIO(b"abc")
            return original(path, *args, **kwargs)

        with (
            patch("agentforge.filesystem.MAX_BYTES", 5),
            patch.object(Path, "open", growing_read),
            self.assertRaisesRegex(SkillError, "inspection limit"),
        ):
            inventory(self.root)

    def test_json_and_bundle_read_limits(self):
        path = self.root / "document.json"
        path.write_bytes(b"{}")
        for reader, module in (
            (load_lock, "agentforge.locks.MAX_BYTES"),
            (load_bundle, "agentforge.registry.MAX_BYTES"),
        ):
            with (
                self.subTest(reader=reader.__name__),
                patch(module, 4),
                patch.object(Path, "open", return_value=io.BytesIO(b"12345")),
                self.assertRaisesRegex(SkillError, "exceeds"),
            ):
                reader(path)
        with (
            patch.object(Path, "open", return_value=io.BytesIO(b"12345")),
            self.assertRaisesRegex(SkillError, "exceeds"),
        ):
            read_json(path, 4)

    def test_first_run_help_describes_commands_and_preview(self):
        for args, expected in (
            (["--help"], ("Check a local skill", "Compare a source skill", "demo")),
            (["install", "--help"], ("local skill directory", "preview only", "standard YAML")),
        ):
            with (
                self.subTest(args=args),
                contextlib.redirect_stdout(io.StringIO()) as result,
                self.assertRaises(SystemExit) as caught,
            ):
                main(args)
            self.assertEqual(caught.exception.code, 0)
            # argparse may wrap prose depending on the terminal width.
            normalized = " ".join(result.getvalue().split())
            for phrase in expected:
                self.assertIn(phrase, normalized)
