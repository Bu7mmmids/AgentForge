# Disposable performance smoke exercise

From the source checkout, run:

```sh
python -m scripts.benchmark --files 1000 --bytes-per-file 1024 --repeat 5
python -m scripts.benchmark --files 8 --bytes-per-file 1048576 --repeat 5
```

The first case stresses many small files; the second hashes 8 MiB of larger
files. The script measures inventory and lock, read-only preview, installation
to both agent layouts, and strict verification, using a temporary directory.
It rejects workloads outside its file/byte limits and cleans up on exit.
Timing samples and medians exclude memory tracing. A separate verified run
reports peak traced Python allocations, not total process RSS.

Inventory carries validated relative path prefixes through traversal rather than
recomputing them from the root for each file. SHA-256 is computed in chunks of
at most 64 KiB, including detection of actual reads exceeding the remaining
aggregate budget. Link, regular-file, entry-count, byte-count and portable-path
checks remain in place. The existing concurrent filesystem modification caveat
still applies.

For regression analysis, run each workload on the same hardware, OS, Python,
and storage, alternating revisions if possible. Compare medians and raw samples;
investigate a repeatable regression greater than 5%. CI runs both workloads and
verifies their behavior, but does not enforce a noisy shared-runner wall-clock
threshold. No agent execution, network access, production latency guarantee, or
independent performance assessment is implied.
