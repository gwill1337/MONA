# MONA Trend

MONA Trend combines RAM step detection with a global classifier. This
directory contains the classifier and the code to reproduce it.

MONA Trend supplies the base RAM decision before a device profile applies.
MONA Adaptive GB supplies it afterward. In both modes MONA Hybrid uses
[separate rules for a high RAM baseline](../../docs/architecture/anomalies.md#context-before-and-after-training).
Rebuilding this classifier leaves those rules and per-device profiles unchanged.

The runtime reads `ram_trend.npz` from this directory. It contains numeric
tree nodes and a scalar bias. The expected SHA-256 in `mona_core/detectors/boosting.py`
is `dbb18491eb4fa222451c9b730384ffd1404708867371ef4b8915af9a87ad4e57`.
The model loader disables pickle and caches the verified result.

## Rebuild from the repository root

```sh
uv sync --frozen --group dev
uv run --no-sync python models/ram_trend/train.py --smoke
uv run --no-sync python models/ram_trend/train.py --workers 4
```

The smoke run fits five synthetic devices into `local/smoke.npz`. The full
run fits 90 devices from each of five families and writes `local/candidate.npz`.
It compares every node and the bias with the shipped artifact. Move any
previous output aside before repeating the same command. Both outputs stay
out of Git and Docker. Neither command replaces the runtime file.

## Reproduction notes

- `telemetry.py` and `fleets.py` generate background readings and observation masks.
- `train.py` adds synthetic events and computes features. The order of CPU
  and RAM random draws preserves the original RAM samples. Only RAM is fitted.
- `export_ram.py` converts the fitted estimator directly to numeric arrays.
  The historical `resource_cycle5.joblib` is unnecessary for this recipe.
- The reference rebuild used Python 3.14.6, NumPy 2.5.2, SciPy 1.18.1 and
  scikit-learn 1.9.0. It produced 265,072 samples and a byte-identical file.
  Other platforms and dependency versions can affect the result.

Keep feature order aligned with `ram_margin` in `mona_core/detectors/boosting.py`.
A candidate mismatch is a reason to investigate. Never update the pinned
digest automatically. See the [release and rollback guidance](../../docs/architecture/ml-pipeline.md#mona-trend-model-lifecycle).
