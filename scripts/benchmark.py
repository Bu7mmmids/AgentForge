"""Exercise a bounded synthetic skill in a disposable project; no network or agent execution."""

import argparse
import json
import platform
import statistics
import tempfile
import time
import tracemalloc
from pathlib import Path

from agentforge import __version__
from agentforge.filesystem import MAX_BYTES, inventory
from agentforge.locks import build_lock
from agentforge.workspace import TARGETS, sync_lock, verify_lock


def benchmark(file_count: int, bytes_per_file: int, *, trace_memory: bool = True) -> dict:
    if not 1 <= file_count <= 1000 or not 1 <= bytes_per_file <= 1024 * 1024:
        raise ValueError("Use 1–1000 files and 1–1048576 bytes per file")
    if file_count * bytes_per_file > MAX_BYTES - 1024:
        raise ValueError("Synthetic payload must fit within the skill size limit")
    with tempfile.TemporaryDirectory(prefix="agentforge-benchmark-") as temporary:
        root = Path(temporary).resolve()
        skill = root / "benchmark-skill"
        skill.mkdir()
        (skill / "SKILL.md").write_text(
            "---\nname: benchmark-skill\ndescription: Synthetic benchmark\n---\nReview.\n",
            encoding="utf-8",
        )
        payload = b"x" * bytes_per_file
        for number in range(file_count):
            (skill / f"file-{number:04}.txt").write_bytes(payload)
        project = root / "project"
        project.mkdir()
        targets = list(TARGETS)
        timings = {}
        if trace_memory:
            tracemalloc.start()
        try:
            start = time.perf_counter()
            hashes = inventory(skill)
            lock = build_lock([skill])
            timings["inventory_and_lock"] = time.perf_counter() - start
            if len(hashes) != file_count + 1:
                raise RuntimeError("Unexpected inventory size")
            start = time.perf_counter()
            preview = sync_lock(lock, root, project, targets)
            timings["preview"] = time.perf_counter() - start
            if len(preview) != 2 or any(project.iterdir()):
                raise RuntimeError("Preview did not preserve the empty project")
            start = time.perf_counter()
            sync_lock(lock, root, project, targets, apply=True)
            timings["apply"] = time.perf_counter() - start
            start = time.perf_counter()
            result = verify_lock(lock, project, targets, strict=True)
            timings["verify"] = time.perf_counter() - start
            if set(result) != set(targets) or any(
                set(entries) != {"benchmark-skill"}
                or entries["benchmark-skill"]["status"] != "identical"
                for entries in result.values()
            ):
                raise RuntimeError("Verification did not match both installed copies")
            peak = tracemalloc.get_traced_memory()[1] if trace_memory else None
        finally:
            if trace_memory:
                tracemalloc.stop()
    return {
        "agentforge": __version__,
        "python": platform.python_version(),
        "platform": platform.system(),
        "files": file_count,
        "payload_bytes": file_count * bytes_per_file,
        "seconds": {key: round(value, 4) for key, value in timings.items()},
        "peak_traced_python_bytes": peak,
        "verified_targets": targets,
    }


def benchmark_repeated(file_count: int, bytes_per_file: int, repeat: int) -> dict:
    """Measure latency without tracing; measure memory in a separate verified run."""
    if not 1 <= repeat <= 20:
        raise ValueError("Use 1–20 repetitions")
    samples = []
    for _ in range(repeat):
        sample = benchmark(file_count, bytes_per_file, trace_memory=False)
        samples.append(sample["seconds"])
    report = benchmark(file_count, bytes_per_file)
    medians = {}
    for key in samples[0]:
        medians[key] = round(statistics.median(sample[key] for sample in samples), 4)
    report["seconds"] = medians
    report["timing_samples"] = samples
    report["timing_repetitions"] = repeat
    report["timing_memory_traced"] = False
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--files", type=int, default=128)
    parser.add_argument("--bytes-per-file", type=int, default=32768)
    parser.add_argument(
        "--repeat", type=int, default=1, help="Untraced timing repetitions (1–20)"
    )
    args = parser.parse_args()
    print(json.dumps(benchmark_repeated(args.files, args.bytes_per_file, args.repeat), indent=2))
