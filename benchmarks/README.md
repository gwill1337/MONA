# MONA Hybrid smoke benchmark

From the repository root run `uv run --no-sync python -m benchmarks.run`.
The runner calls the public detector in memory with fixed readings. It checks
the opening count and channel, skips the first timing per case and reports
the median of 25 calls. Timing excludes input construction and database I/O.

| Scenario | Expected openings |
| --- | --- |
| Steady load | 0 |
| Sustained CPU plateau | 1 CPU |
| Held RAM step at 95.4% | 0 |
| Held RAM step at 95.5% | 1 RAM |
| Sparse high readings | 0 |

Use the same hardware, interpreter and dependencies when comparing timings.
These five examples exercise MONA Shape and MONA Trend. Evaluating MONA
Adaptive GB, fleet-wide quality or production latency requires separate runs.

Git tracks only `README.md`, `__init__.py` and `run.py` here by default.
Update the root `.gitignore` when adding a new scenario file. The runner
writes to standard output. Save optional reports in `benchmarks/results/`,
which Git ignores. Keep raw telemetry and experimental models private.
The MONA Trend training recipe lives in
[models/ram_trend](../models/ram_trend/README.md).
