# MONA Hybrid benchmarks

Run from the repository root after `uv sync --frozen --group dev`.
All suites run in memory without a database, a worker or archived reports.

| Command after `uv run --no-sync python -m benchmarks.run` | Scope |
| --- | --- |
| `--suite smoke` (default) | Five fixed checks and timings |
| `--suite quality` | 8 devices, 16 device-weeks, 336 paired incidents |
| `--suite full` | 112 devices, 224 device-weeks, 4,704 paired incidents |

## Smoke checks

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
These five examples run MONA Hybrid without a device profile. The RAM steps
start from a 30% background and exercise MONA Trend. The 95.5% boundary
in this example does not apply to the [high-background RAM checks](../docs/architecture/anomalies.md#context-before-and-after-training).

## Synthetic quality evaluation

```sh
uv run --no-sync python -m benchmarks.run --suite quality
uv run --no-sync python -m benchmarks.run --suite full --detector both --split validation --seed 42
```

`hybrid` (default) runs MONA Shape on CPU and MONA Trend on RAM until
day 8, then MONA Adaptive GB on both. Each profile uses only the first
seven days of that device's unmodified history. The run fails if a profile
cannot be fitted. `initial` keeps Shape and Trend for both weeks.
Both paths apply the same CPU and RAM context rules. Each intervention
starts from a copy of the clean device state at its first tick. Its decisions
never affect the next trial.
Use `both` to isolate the effect of profiling on **the same week-two
inputs**. Comparing one week with the other also changes the incidents
and background.

The default split is `validation` and the default seed is 42. The small
suite uses the first eight devices of the full suite. Use validation for
development. Reserve `--split holdout` for a frozen candidate. It uses
independent random streams from the same synthetic distribution. Neither
split imports the [MONA Trend training generators](../models/ram_trend/README.md).

### Inputs and labels

[scenarios.py](scenarios.py) simulates 14 days at 30-second intervals.
Half the devices run frequent batch jobs and half follow an interactive
daytime workload. The background includes correlated noise, scheduled CPU
load, cache growth, high RAM plateaus, short bursts and missing readings.
All background activity is labeled normal, even when usage reaches 100%.

Each device-week has three independent trials of each case. CPU cases are
steady, noisy, gradual and intermittent pressure lasting 12–50 minutes.
RAM cases are a step, smooth growth and variable growth lasting 20–90
minutes. Target levels are uniform from 91% to 100% before noise and
clipping. Start times are random within the week. Each trial raises only
the selected resource where demand exceeds the background. It keeps the
same history and observation mask. Trials never accumulate or affect training.
There is no resampling to avoid gaps, existing episodes or difficult cases.

### Reading the results

- **Recall** is credited incidents divided by all injected incidents.
  A hit requires a new episode with the injected resource present at its
  opening, from the start tick up to but excluding the end tick. Continuing
  an existing episode earns no credit. Any control opening in that interval
  vetoes credit, even on the other resource. These conservative exclusions
  appear under `Overlap`. Incidents with no observed change also stay in
  the denominator. Each incident earns at most one hit.
- **FP/wk** divides new joint CPU/RAM episodes on the entire unmodified
  background by elapsed device-weeks. Hits up to 15 ticks apart merge,
  including across the week boundary. Incident branches add no exposure.
  Coverage is the fraction of scheduled ticks with an observation.
- **p50/p95** measure minutes from injection onset to the first credited
  opening among hits only. A dash means no hits. Delays exclude collection,
  scheduling and delivery time. The benchmark counts stored-episode
  openings in memory. It does not simulate checkpoint writes or
  [Prometheus alert grouping](../docs/architecture/infrastructure.md#anomaly-alerts).

[replay.py](replay.py) evaluates the runtime CPU and RAM scorers in batches
on aligned inputs. [Tests](../tests/test_benchmarks.py) check episode
starts against the public detector and verify counting on hand-built cases.
The benchmark measures synthetic pressure under these labeling assumptions.
It cannot establish production recall, precision or alert volume. Multiple
trials share devices and background. The number of incidents alone does
not describe statistical uncertainty.

Use `--format json` for machine-readable summaries and per-device evidence.
Ticks are zero-based from device startup. Delays are null for misses.
Record the source revision with the command and output when comparing runs.
The runner writes only to stdout. Keep optional reports in the ignored
`benchmarks/results/` directory and explicitly allow new source files in
the root `.gitignore`.
