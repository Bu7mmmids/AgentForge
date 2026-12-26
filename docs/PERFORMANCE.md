# Disposable performance smoke exercise

From the source checkout, run:

```sh
python -m scripts.benchmark
python -m scripts.benchmark --files 512 --bytes-per-file 16384
```

The first case creates 128 synthetic files (4 MiB payload); the second creates
512 files (8 MiB). The script measures inventory and lock, read-only preview,
installation to both agent layouts, and strict verification, using a temporary
directory. It rejects workloads outside its file/byte limits and cleans up on
exit. The reported peak is traced Python allocations, not total process RSS.

Timing varies with storage, OS, Python and instrumentation. Use repeated runs on
the same hardware for comparisons; these are smoke measurements, not production
latency guarantees. No real agent is executed and no network is needed.
CI exercises a small instance to detect functional regressions, without an
arbitrary wall-clock threshold. No independent performance assessment is claimed.
