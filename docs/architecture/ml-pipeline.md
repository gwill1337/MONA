# MONA Hybrid detection and training

MONA Hybrid combines a base decision for each resource with device history.
MONA Shape handles CPU and MONA Trend handles RAM until a profile applies.
MONA Adaptive GB then supplies both base decisions using separate classifiers.
Context runs in both modes. It can add CPU signals and takes over RAM decisions
when the historical mean is high. See [what qualifies as an anomaly](anomalies.md)
for the decision rules and examples.

Each episode can include multiple signals, even across a profile switch.
For example, an episode can start with `MONA Shape · CPU sustained pressure`
and later include `MONA Trend · RAM distributed growth`. The worker selects
the label per signal using the names in `mona_core/detectors/detector_names.py`.

## From a reading to an episode

1. Celery Beat schedules collection and detection separately every 30 seconds.
   `mona_core/tasks.py` writes a metric when Prometheus returns CPU and RAM for
   an active device. The two tasks can observe different collection cycles.
2. `mona_core/detectors/ml.py` groups devices, fetches recent readings and selects the
   profile and switch time. An active user model applies to covered devices.
   Other devices use automatic profiling.
3. `anomaly_core.py` aligns data to a 30-second grid and carries past values
   forward. Preserve the observation mask. A filled slot is still missing.
4. `detection.py` evaluates 120-tick windows. The [context layer](../../mona_core/detectors/context.py)
   combines those decisions with [longer windows](../../mona_core/detectors/context_windows.py).
5. Hits at most 15 ticks apart belong to the same episode. A later hit can
   extend the previous episode. The persistence layer skips conflicting
   metric IDs on insert. A task's `anomalies_found` counts new rows only.
6. The [Prometheus collector](infrastructure.md#anomaly-alerts) reads stored
   episodes independently. Alert timing has no effect on detection or training.

## Context and restart behavior

- **CPU** retains all base hits. A dense 12-minute window can also signal a
  sharp increase relative to recent load, sustained pressure over 45 minutes
  or clipping at full utilization. Similar runs followed by recovery can
  defer a supplemental signal. An overrun can still qualify.
- **RAM** uses the base decision until at least 24 readings establish a high
  background (84% or more). At high background, critical pressure can signal
  immediately after confirmation. Once 360 previous observations are available
  in the day ending one hour earlier, a quiet upward shift, smooth growth or
  persistent reversals above historical jitter can also qualify.
- A contextual decision carries the `MONA Hybrid` label. Opening score and
  metric ID come from the first hit. Later evidence can add reasons and
  extend the end time.

### Checkpoints and replay

Each `detection_states` row is keyed by **device name**. Its nullable
`first_metric_id` identifies the history used to build it. The worker commits
the checkpoint and episode updates in one transaction. The latest stored
episode supplies its ID, last hit and reasons. Changing a profile affects
unconsumed slots on a normal resume.

[Checkpoint storage](../../mona_core/detectors/context_store.py) combines
versioned JSON metadata with a binary observation window. It retains up to
3,100 slots, including the validity mask, and compacts pending updates after
120 slots. The metadata includes the cursor, source metric ID, profile switch
time and recovered CPU runs. Restore checks the checksum, device, history,
cadence, time boundary and sample values before using the state.

The worker fetches up to 180 recent readings per device. Devices with no
reading in the five-minute detection lookback are skipped. It handles current
histories together, then releases their locks before processing devices with
missing or invalidated checkpoints, a changed first metric or more than
90 minutes of lag individually. A failed restore also triggers a rebuild.
Replays start at the first retained reading in the current history and process
roughly one day at a time. Only recent hits can open or extend an episode.

### Late data and device identity

The SQLAlchemy `SessionLocal` before-flush handler in
[`db/events.py`](../../mona_core/db/events.py) checks the earliest affected timestamp per
device. It invalidates a checkpoint when a reading at or before its boundary
is inserted, edited or deleted. Moving a reading checks both histories.
Writers and detectors acquire the same ordered PostgreSQL transaction locks.
Use ORM objects for metric writes. Bulk DML and direct database writes bypass
this handler and require explicit invalidation.

- The publication cutoff is the later of the five-minute lookback and the
  saved boundary when rebuilding an existing checkpoint. Earlier hits restore
  context without creating historical episodes. A fresh hit can open an
  episode even if an earlier unpublished hit occurred nearby.
- Rebuilds use the currently selected profile and its effective switch.
  Checkpoints do not archive past manual activations. Correcting a measurement
  does not by itself retrain an existing profile.
- Deleting the first metric sets the checkpoint reference to null and retains
  the boundary. The associated automatic profile is deleted. Deleting an
  opening metric also deletes its anomaly through the metric foreign key.
- Registering a previously used name with existing metrics or state clears its
  checkpoint and sets `devices.history_start`. Detection and training use the
  new history. An older manual model cannot take over the new device.
  Old readings remain available for display.

### Schema upgrades

Run `alembic upgrade head` before starting the new workers. Revision
`ab821e3ad420` introduces checkpoints, `e4912af70c61` keys them by device
and adds the history boundary, and `14be367eaf90` indexes the two timestamps
used for alerting. Stop workers before downgrading. Reversing the index
migration drops only those indexes. Reversing the device-key migration
rekeys checkpoints and schedules replay. Reversing the original checkpoint
migration removes the table.

## Three distinct sources of model state

| State | Source | Lifecycle |
| --- | --- | --- |
| MONA Trend classifier | [Numeric artifact and training code](../../models/ram_trend/README.md) | Loaded and cached by `boosting.ram_tree` after checksum verification |
| Automatic profile | Device history and `DeviceProfile` | Eligible after seven complete days. If data is sparse, retry on a later device day |
| User-trained profiles | `TrainedModel` and `model_registry.py` | Training and activation are separate operations. The switch uses the model training timestamp |

Keep database and queue access in the callers. Device-specific profiles stay
in the database.

Both training paths require at least 179 usable readings and 60 overlapping
one-hour windows with at least 108 observed slots out of 120. Training fits
one classifier per resource on historical windows and simulated incidents.

- **Auto** first uses the seven days starting at the first retained reading.
  After a sparse week the worker retries at most once per completed device
  day with a trailing seven-day window. It reuses a successful profile keyed
  by the first metric. Automatic training does not mask known openings.
- **Manual** uses the requested 1.5–168 hours (default 24). It excludes five
  minutes on either side of recorded openings and contiguous high-usage
  runs around them. An active model takes precedence for covered devices.
  Other devices continue in Auto. The registry retains the ten newest
  manual models plus the active one if older.

## MONA Trend model lifecycle

The original export depended on a local Joblib file and experiment scripts
that Git ignored. Keeping the synthetic generators, trainer and exporter in
`models/ram_trend/` lets a fresh checkout rebuild the classifier. Historical
experiments stay in a private archive for comparison.

The worker reads only `ram_trend.npz` from that directory. Runtime feature
extraction and the expected SHA-256 live in `mona_core/detectors/boosting.py`.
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

Run `uv run --no-sync pytest -q tests/test_anomaly_core.py tests/test_context.py tests/test_ml.py tests/test_tasks.py tests/test_model_registry.py`.
Use `uv run --no-sync python -m benchmarks.run` for quick timing.
A threshold change also needs evaluation on held-out examples before rollout.
