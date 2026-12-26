"""Regression tests for bounded streaming hashes and nested inventory paths."""

import hashlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from agentforge.errors import SkillError
from agentforge.filesystem import hash_bounded, inventory


class InventoryPerformanceTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def test_streaming_hash_and_exact_budget(self):
        data = bytes(range(256)) * 600
        path = self.root / "content"
        path.write_bytes(data)
        stream = io.BytesIO(data)
        read = Mock(wraps=stream.read)
        with (
            patch.object(stream, "read", read),
            patch.object(Path, "open", return_value=stream),
        ):
            digest, size = hash_bounded(path, len(data), "oversized")
        self.assertEqual(digest, hashlib.sha256(data).hexdigest())
        self.assertEqual(size, len(data))
        self.assertTrue(stream.closed)
        self.assertGreater(len(read.call_args_list), 2)
        self.assertLessEqual(max(call.args[0] for call in read.call_args_list), 65536)

    def test_empty_and_single_byte_overflow(self):
        path = self.root / "empty"
        path.touch()
        self.assertEqual(hash_bounded(path, 0, "oversized"), (hashlib.sha256(b"").hexdigest(), 0))
        with patch.object(Path, "open", return_value=io.BytesIO(b"x")):
            with self.assertRaisesRegex(SkillError, "oversized"):
                hash_bounded(path, 0, "oversized")

    def test_nested_inventory_and_nonregular_file(self):
        child = self.root / "α" / "docs"
        child.mkdir(parents=True)
        (child / "README.md").write_bytes(b"abc")
        self.assertEqual(
            inventory(self.root), {"α/docs/README.md": hashlib.sha256(b"abc").hexdigest()}
        )
        with self.assertRaisesRegex(SkillError, "regular nonlinked file"):
            hash_bounded(child, 10, "oversized")
