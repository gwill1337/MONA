"""Time alignment, missing observations and manual training exclusions."""

from collections.abc import Iterable, Sequence
from datetime import UTC, datetime

import numpy as np

ANOMALY_EXCLUSION_BEFORE_MINUTES = 5
ANOMALY_EXCLUSION_AFTER_MINUTES = 5
HIGH_USAGE_EPISODE_THRESHOLD = 80.0
MAX_TRAINING_GAP_SECONDS = 90
TICK = 30


def as_utc(value: datetime) -> datetime:
    """Treat naive timestamps as UTC."""
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def to_epoch(values: Iterable[datetime]) -> np.ndarray:
    """Convert timestamps to UTC epoch seconds."""
    return np.asarray([as_utc(value).timestamp() for value in values], dtype=float)


def known_anomaly_mask(
    ts: np.ndarray,
    cpu: np.ndarray,
    ram: np.ndarray,
    anomaly_times: Sequence[datetime],
) -> np.ndarray:
    """Mask rows around known anomalies and their contiguous high-load episodes."""
    size = len(ts)
    excluded = np.zeros(size, dtype=bool)
    times = to_epoch(value for value in anomaly_times if value is not None)
    if size == 0 or times.size == 0:
        return excluded

    starts = np.searchsorted(
        ts, times - ANOMALY_EXCLUSION_BEFORE_MINUTES * 60, side="left"
    )
    ends = np.searchsorted(
        ts, times + ANOMALY_EXCLUSION_AFTER_MINUTES * 60, side="right"
    )
    for start, end in zip(starts, ends, strict=True):
        excluded[start:end] = True

    position = np.searchsorted(ts, times, side="left")
    right = np.clip(position, 0, size - 1)
    left = np.clip(position - 1, 0, size - 1)
    nearest = np.where(
        np.abs(ts[left] - times) <= np.abs(ts[right] - times), left, right
    )
    close = np.abs(ts[nearest] - times) <= MAX_TRAINING_GAP_SECONDS

    high = (cpu >= HIGH_USAGE_EPISODE_THRESHOLD) | (ram >= HIGH_USAGE_EPISODE_THRESHOLD)
    run_bounds = np.concatenate(
        ([0], np.flatnonzero(np.diff(high.astype(np.int8))) + 1, [size])
    )
    for index in np.unique(nearest[close & high[nearest]]):
        run = np.searchsorted(run_bounds, index, side="right") - 1
        excluded[run_bounds[run] : run_bounds[run + 1]] = True

    return excluded


def grid(rows, origin: float, size: int, *, offset: int = 0):
    """Map ordered observations to fixed 30 s slots. Never backfill from the future."""
    data = np.zeros((size, 2))
    valid = np.zeros(size, bool)
    sources = {}
    for row in rows:
        i = round((as_utc(row.timestamp).timestamp() - origin) / TICK) - offset
        if 0 <= i < size and 0 <= row.cpu <= 100 and 0 <= row.ram <= 100:
            data[i] = row.cpu, row.ram
            valid[i] = True
            sources[i] = row
    return data, valid, sources


def fill(data, valid):
    indices = np.maximum.accumulate(np.where(valid, np.arange(len(valid)), -1))
    return np.where((indices >= 0)[:, None], data[indices], 0.0)
