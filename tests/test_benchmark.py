"""The smoke exercise is bounded and checks both agent layouts."""

import unittest

from scripts.benchmark import benchmark


class BenchmarkTests(unittest.TestCase):
    def test_small_workload(self):
        result = benchmark(3, 128)
        self.assertEqual(result["files"], 3)
        self.assertEqual(result["payload_bytes"], 384)
        self.assertEqual(set(result["verified_targets"]), {"codex", "claude"})
        self.assertEqual(
            set(result["seconds"]), {"inventory_and_lock", "preview", "apply", "verify"}
        )
        self.assertGreater(result["peak_traced_python_bytes"], 0)

    def test_out_of_bounds_inputs(self):
        for files, size in [(0, 1), (1001, 1), (1, 0), (1, 1048577), (1000, 1048576)]:
            with self.subTest(files=files, size=size), self.assertRaises(ValueError):
                benchmark(files, size)
