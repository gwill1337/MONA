# MONA Hybrid detection and training

MONA Hybrid selects an algorithm for each resource at each point in time.
MONA Shape detects CPU pressure and MONA Trend detects RAM pressure and
growth. Once a trained profile applies, MONA Adaptive GB evaluates both
resources using separate gradient boosting classifiers.

Each episode can include multiple signals, even across a profile switch.
For example, an episode can start with `MONA Shape · CPU sustained pressure`
and later include `MONA Trend · RAM distributed growth`. The worker selects
the label per signal using the names in `mona_core/detector_names.py`.

## From a reading to an episode

1. Celery Beat schedules collection and detection separately every 30 seconds.
   `mona_core/tasks.py` writes a metric when Prometheus returns CPU and RAM for
   an active device. The two tasks can observe different collection cycles.
2. `mona_core/ml.py` groups devices, fetches recent readings and selects the
   profile and switch time. An active user model applies to covered devices.
   Other devices use automatic profiling.
3. `anomaly_core.py` aligns data to a 30-second grid and carries past values
   forward. Preserve the observation mask. A filled slot is still missing.
4. `detection.py` evaluates 120-tick windows. Hits at most 15 ticks apart
   belong to the same episode. A later hit can extend the previous episode.
   The persistence layer skips conflicting metric IDs on insert.

## Three distinct sources of model state

| State | Source | Lifecycle |
| --- | --- | --- |
| MONA Trend classifier | [Numeric artifact and training code](../../models/ram_trend/README.md) | Loaded and cached by `boosting.ram_tree` after checksum verification |
| Automatic profile | Device history and `DeviceProfile` | Eligible after seven complete days. If data is sparse, retry on a later device day |
| User-trained profiles | `TrainedModel` and `model_registry.py` | Training and activation are separate operations. The switch uses the model training timestamp |

Keep database and queue access in the callers. Device-specific profiles stay
in the database.

## MONA Trend model lifecycle

The original export depended on a local Joblib file and experiment scripts
that Git ignored. Keeping the synthetic generators, trainer and exporter in
`models/ram_trend/` lets a fresh checkout rebuild the classifier. Historical
experiments stay in a private archive for comparison.

The worker reads only `ram_trend.npz` from that directory. Runtime feature
extraction and the expected SHA-256 live in `mona_core/boosting.py`.
Training writes a separate candidate so a local run cannot replace the
shipped model.

- **Rebuild.** Compare the candidate with the shipped model. The exporter
  uses private scikit-learn tree fields, so repeat this check after upgrades.
- **Release.** Review feature order, model quality and the candidate digest.
  Run the detector and [architecture tests](../../tests/architecture/) and
  [check the worker image](infrastructure.md).
- **Rollback.** Restore the previous artifact and its matching digest together.
  Restart the workers to clear their cached model.

## Regression checks

Run `uv run --no-sync pytest -q tests/test_anomaly_core.py tests/test_ml.py tests/test_tasks.py tests/test_model_registry.py`.
Use `uv run --no-sync python -m benchmarks.run` for quick timing.
A threshold change also needs evaluation on held-out examples before rollout.
