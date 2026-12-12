"""Shared feature engineering and training-data cleaning for MONA anomaly models."""

from collections.abc import Iterable, Sequence
from datetime import UTC, datetime, timedelta

import numpy as np
import skops.io as sio
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler
from sqlalchemy import and_, extract, func, or_, select
from sqlalchemy.orm import Session

from mona_core import model_registry
from mona_core.config import settings
from mona_core.db import Metric

ANOMALY_EXCLUSION_BEFORE_MINUTES = 5
ANOMALY_EXCLUSION_AFTER_MINUTES = 5
HIGH_USAGE_EPISODE_THRESHOLD = 80.0
MAX_TRAINING_GAP_SECONDS = 90
MIN_BLOCK_POINTS = 5
DELTA_LAG = 5
FEATURE_COUNT = 6
TRUSTED_TYPE_PREFIXES = ("sklearn.", "numpy.")


def as_utc(value: datetime) -> datetime:
    """Treat naive timestamps as UTC."""
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def to_epoch(values: Iterable[datetime]) -> np.ndarray:
    """Convert timestamps to UTC epoch seconds."""
    return np.asarray([as_utc(value).timestamp() for value in values], dtype=float)


def build_features(cpu: np.ndarray, ram: np.ndarray) -> np.ndarray:
    """Build the (N, 6) feature matrix for one contiguous series."""
    size = len(cpu)
    if size == 0:
        return np.empty((0, FEATURE_COUNT), dtype=float)

    cpu_d1 = np.zeros(size)
    ram_d1 = np.zeros(size)
    cpu_d5 = np.zeros(size)
    ram_d5 = np.zeros(size)

    cpu_d1[1:] = np.diff(cpu)
    ram_d1[1:] = np.diff(ram)
    cpu_d5[DELTA_LAG:] = cpu[DELTA_LAG:] - cpu[:-DELTA_LAG]
    ram_d5[DELTA_LAG:] = ram[DELTA_LAG:] - ram[:-DELTA_LAG]

    return np.column_stack((cpu, ram, cpu_d1, ram_d1, cpu_d5, ram_d5))


def segment_bounds(
    ts: np.ndarray, split_mask: np.ndarray | None = None
) -> list[tuple[int, int]]:
    """Split into [start, end) ranges at time gaps and mask-state switches."""
    if len(ts) == 0:
        return []
    intervals = np.diff(ts)
    positive = intervals[intervals > 0]
    # Adapt to faster collection while keeping the historical upper bound.
    gap_limit = (
        min(MAX_TRAINING_GAP_SECONDS, 1.5 * np.median(positive))
        if positive.size
        else MAX_TRAINING_GAP_SECONDS
    )
    gaps = intervals > gap_limit
    switches = (
        split_mask[1:] != split_mask[:-1]
        if split_mask is not None
        else np.zeros(len(ts) - 1, dtype=bool)
    )
    breaks = np.flatnonzero(gaps | switches) + 1
    starts = np.concatenate(([0], breaks))
    ends = np.concatenate((breaks, [len(ts)]))
    return list(zip(starts.tolist(), ends.tolist(), strict=True))


SEASONAL_DAYS = 7
RAM_WINDOWS_SECONDS = (1800, 7200)


def hourly_cpu_history(db: Session, devices: list[str], start: datetime, end: datetime):
    """Return hourly means needed by a batch, indexed by device and UTC epoch hour."""
    hour = func.floor(extract("epoch", Metric.timestamp) / 3600)
    earliest = as_utc(start).replace(minute=0, second=0, microsecond=0)
    latest = as_utc(end).replace(minute=0, second=0, microsecond=0)
    # Restrict short scoring windows to the matching hours on previous days.
    # Adjacent ranges overlap for long training windows and can be read together.
    stop = latest + timedelta(hours=1)
    if stop - earliest >= timedelta(days=1):
        time_filter = and_(
            Metric.timestamp >= earliest - timedelta(days=SEASONAL_DAYS),
            Metric.timestamp < stop - timedelta(days=1),
        )
    else:
        time_filter = or_(
            *(
                and_(
                    Metric.timestamp >= earliest - timedelta(days=day),
                    Metric.timestamp < stop - timedelta(days=day),
                )
                for day in range(1, SEASONAL_DAYS + 1)
            )
        )
    stmt = (
        select(Metric.device, hour, func.avg(Metric.cpu))
        .where(Metric.device.in_(devices), time_filter)
        .group_by(Metric.device, hour)
    )
    profiles: dict[str, dict[int, float]] = {}
    for device, epoch_hour, mean in db.execute(stmt):
        profiles.setdefault(device, {})[int(epoch_hour)] = float(mean)
    return profiles


def seasonal_cpu_level(hour: int, hourly_cpu: dict[int, float]) -> float | None:
    prior = [
        hourly_cpu[h]
        for day in range(1, SEASONAL_DAYS + 1)
        if (h := hour - 24 * day) in hourly_cpu
    ]
    return float(np.median(prior)) if len(prior) >= 2 else None


def history_features(
    ts: np.ndarray,
    cpu: np.ndarray,
    ram: np.ndarray,
    hourly_cpu: dict[int, float] | None,
) -> np.ndarray:
    """Build model inputs for a contiguous series using only past observations."""
    features = build_features(cpu, ram)
    if hourly_cpu is None:
        return features  # Stored six-feature model.
    if hourly_cpu:
        hours = (ts // 3600).astype(int)
        unique_hours, positions = np.unique(hours, return_inverse=True)
        offsets = np.zeros(len(unique_hours))
        for index, hour in enumerate(unique_hours):
            expected = seasonal_cpu_level(int(hour), hourly_cpu)
            if expected is not None:
                offsets[index] = 50 - expected
        features[:, 0] += offsets[positions]

    # Twice the difference between the newer and older half-window means
    # estimates total percentage-point growth for a linear trend.
    cumulative = np.r_[0.0, np.cumsum(ram)]
    stop = np.arange(1, len(ts) + 1)
    trends = []
    for seconds in RAM_WINDOWS_SECONDS:
        start = np.searchsorted(ts, ts - seconds, side="right")
        middle = np.searchsorted(ts, ts - seconds / 2, side="right")
        ready = (ts - ts[0] >= seconds) & (middle > start) & (stop > middle)
        trend = np.zeros(len(ts))
        lo, mid, hi = start[ready], middle[ready], stop[ready]
        trend[ready] = 2 * (
            (cumulative[hi] - cumulative[mid]) / (hi - mid)
            - (cumulative[mid] - cumulative[lo]) / (mid - lo)
        )
        trends.append(trend)
    return np.column_stack((features, *trends))


def build_features_segmented(
    ts: np.ndarray,
    cpu: np.ndarray,
    ram: np.ndarray,
    hourly_cpu: dict[int, float] | None = None,
) -> np.ndarray:
    """Build features for every row without deltas crossing time gaps."""
    width = (
        FEATURE_COUNT
        if hourly_cpu is None
        else FEATURE_COUNT + len(RAM_WINDOWS_SECONDS)
    )
    features = np.empty((len(ts), width), dtype=float)
    for start, end in segment_bounds(ts):
        features[start:end] = history_features(
            ts[start:end], cpu[start:end], ram[start:end], hourly_cpu
        )
    return features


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


def training_blocks(
    ts: np.ndarray,
    cpu: np.ndarray,
    ram: np.ndarray,
    keep: np.ndarray,
    hourly_cpu: dict[int, float] | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Build features from kept rows; return them with the source row indices."""
    blocks: list[np.ndarray] = []
    used: list[np.ndarray] = []
    excluded = ~keep
    for start, end in segment_bounds(ts, excluded):
        if not excluded[start] and end - start >= MIN_BLOCK_POINTS:
            blocks.append(
                history_features(
                    ts[start:end], cpu[start:end], ram[start:end], hourly_cpu
                )
            )
            used.append(np.arange(start, end))

    if not blocks:
        width = (
            FEATURE_COUNT
            if hourly_cpu is None
            else FEATURE_COUNT + len(RAM_WINDOWS_SECONDS)
        )
        return np.empty((0, width), dtype=float), np.empty(0, dtype=int)
    return np.vstack(blocks), np.concatenate(used)


def fit_detector(features: np.ndarray) -> tuple[IsolationForest, StandardScaler]:
    """Fit the scaler and Isolation Forest on a training matrix."""
    scaler = StandardScaler()
    scaled = scaler.fit_transform(features)

    model = IsolationForest(
        n_estimators=200,
        contamination=settings.contamination,
        random_state=42,
    )
    model.fit(scaled)
    return model, scaler


def dump_model(model: IsolationForest, scaler: StandardScaler) -> bytes:
    """Serialize a (model, scaler) pair."""
    return sio.dumps((model, scaler))


def load_model(data: bytes) -> tuple[IsolationForest, StandardScaler]:
    """Deserialize a (model, scaler) pair, trusting only sklearn and numpy types."""
    trusted = [
        name
        for name in sio.get_untrusted_types(data=data)
        if name.startswith(TRUSTED_TYPE_PREFIXES)
    ]
    return sio.loads(data, trusted=trusted)


def load_active_model(
    db: Session,
) -> tuple[IsolationForest, StandardScaler] | tuple[None, None]:
    """Load the active (model, scaler) pair, or (None, None) in auto-mode."""
    record = model_registry.get_active(db)
    if record is None:
        return None, None
    return load_model(record.model_data)
