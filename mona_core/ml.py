import logging
from collections import defaultdict
from datetime import UTC, datetime, timedelta

import numpy as np
from celery import group
from sqlalchemy import DateTime, String, column, func, select, true, values
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session
from sqlalchemy.sql import FromClause

from mona_core.anomaly_core import (
    ANOMALY_EXCLUSION_AFTER_MINUTES,
    FEATURE_COUNT,
    MAX_TRAINING_GAP_SECONDS,
    as_utc,
    build_features_segmented,
    fit_detector,
    hourly_cpu_history,
    known_anomaly_mask,
    load_model,
    seasonal_cpu_level,
    to_epoch,
    training_blocks,
)
from mona_core.celery_conf import TASK_EXPIRES_SECONDS, app
from mona_core.config import settings
from mona_core.db import Anomaly, Metric, SessionLocal
from mona_core.model_registry import get_active

logger = logging.getLogger(__name__)

DETECTION_LOOKBACK_MINUTES = 5
WEAK_COMBINED_LIMIT = 80
AUTO_CHUNK_SIZE = 50
USER_MODEL_CHUNK_SIZE = 200
ANOMALY_HISTORY_MARGIN = timedelta(
    minutes=ANOMALY_EXCLUSION_AFTER_MINUTES,
    seconds=MAX_TRAINING_GAP_SECONDS,
)


def _describe_reason(
    cpu: float,
    ram: float,
    cpu_d1: float,
    ram_d1: float,
    cpu_d5: float,
    ram_d5: float,
) -> str | None:
    """Explain a detected anomaly; None when no single factor stands out."""
    parts: list[str] = []

    if cpu > 85:
        parts.append(f"high cpu={cpu:.1f}%")
    if ram > 85:
        parts.append(f"high ram={ram:.1f}%")

    if abs(cpu_d1) > 20:
        sign = "▲" if cpu_d1 > 0 else "▼"
        parts.append(f"sudden cpu change {sign}{abs(cpu_d1):.1f}%")
    if abs(ram_d1) > 15:
        sign = "▲" if ram_d1 > 0 else "▼"
        parts.append(f"sudden ram change {sign}{abs(ram_d1):.1f}%")

    if abs(cpu_d5) > 30:
        parts.append(f"cpu changed by {cpu_d5:+.1f}% over 5 samples")
    if abs(ram_d5) > 20:
        parts.append(f"ram changed by {ram_d5:+.1f}% over 5 samples")

    return ", ".join(parts) or None


def _load_user_model(db: Session):
    """Load the active user model, falling back to auto-mode if it cannot be read."""
    try:
        record = get_active(db)
        if record is not None:
            return load_model(record.model_data), set(record.trained_devices)
    except Exception:
        logger.exception("Cannot load the active user model; using auto-mode")
    return None, set()


def _fetch_chunk_metrics(db: Session, devices: list[str]) -> dict[str, list]:
    """Fetch the latest `settings.window` metrics per device in one batch query."""
    if not devices:
        return {}

    fields = (
        Metric.id,
        Metric.device,
        Metric.cpu,
        Metric.ram,
        Metric.timestamp,
    )
    newest = (Metric.timestamp.desc(), Metric.id.desc())
    latest: FromClause
    if db.get_bind().dialect.name == "postgresql":
        requested = values(column("device", String), name="requested").data(
            [(device,) for device in dict.fromkeys(devices)]
        )
        latest = (
            select(*fields)
            .where(Metric.device == requested.c.device)
            .order_by(*newest)
            .limit(settings.window)
            .correlate(requested)
            .lateral("latest")
        )
        stmt = select(latest).select_from(requested.join(latest, true()))
    else:
        # SQLite has no LATERAL joins.
        latest = (
            select(
                *fields,
                func.row_number()
                .over(partition_by=Metric.device, order_by=newest)
                .label("rn"),
            )
            .where(Metric.device.in_(devices))
            .subquery()
        )
        stmt = select(*(latest.c[f.key] for f in fields)).where(
            latest.c.rn <= settings.window
        )

    rows = db.execute(stmt.order_by(latest.c.device, latest.c.timestamp, latest.c.id))
    by_device: dict[str, list] = defaultdict(list)
    for row in rows:
        by_device[row.device].append(row)
    return by_device


def _fetch_known_anomalies(
    db: Session,
    history_starts: dict[str, datetime],
) -> dict[str, list[datetime]]:
    """Read only the anomaly history needed by each device's training window."""
    if not history_starts:
        return {}

    bounds = (
        values(
            column("device", String),
            column("since", DateTime(timezone=True)),
        )
        .data(list(history_starts.items()))
        .cte("bounds")
    )
    rows = db.execute(
        select(Anomaly.device, Anomaly.timestamp)
        .join(bounds, Anomaly.device == bounds.c.device)
        .where(Anomaly.timestamp >= bounds.c.since)
    )

    known_by_device: dict[str, list[datetime]] = defaultdict(list)
    for device, timestamp in rows:
        known_by_device[device].append(timestamp)
    return known_by_device


def _score_device(
    device: str,
    rows: list,
    cutoff_new: float,
    user_detector,
    trained_devices: set[str],
    known_times: list[datetime],
    hourly_cpu: dict[int, float] | None = None,
) -> tuple[str, list[dict]] | None:
    """Run anomaly detection on one device's metric series; None if skipped."""
    if len(rows) < settings.min_points:
        logger.debug(
            "%s: not enough metric points (%d/%d)",
            device,
            len(rows),
            settings.min_points,
        )
        return None

    ts = to_epoch(row.timestamp for row in rows)
    cpu = np.asarray([row.cpu for row in rows], dtype=float)
    ram = np.asarray([row.ram for row in rows], dtype=float)
    profile = hourly_cpu or {}
    uses_original_features = (
        user_detector is not None
        and device in trained_devices
        and getattr(user_detector[1], "n_features_in_", None) == FEATURE_COUNT
    )
    features = build_features_segmented(
        ts, cpu, ram, None if uses_original_features else profile
    )

    recent_mask = ts >= cutoff_new
    recent_indices = np.flatnonzero(recent_mask).tolist()
    if not recent_indices:
        return None

    excluded_count = 0
    if user_detector is not None and device in trained_devices:
        mode = "user_model"
        model, scaler = user_detector
        train_count = 0
    else:
        mode = "auto"
        excluded = known_anomaly_mask(ts, cpu, ram, known_times)
        excluded_count = int((excluded & ~recent_mask).sum())

        x_train, _ = training_blocks(ts, cpu, ram, ~recent_mask & ~excluded, profile)
        train_count = len(x_train)
        if train_count < settings.min_points:
            logger.debug(
                "%s: not enough clean contiguous points for auto-mode (%d/%d)",
                device,
                train_count,
                settings.min_points,
            )
            return None

        model, scaler = fit_detector(x_train)

    scaled = scaler.transform(features[recent_indices])
    scores = model.decision_function(scaled)
    predictions = np.where(scores < 0, -1, 1)

    logger.debug(
        "%s | mode=%s | total=%d | train=%d | excluded_known_anomaly=%d | checked=%d | predicted_anomalies=%d",
        device,
        mode,
        len(rows),
        train_count,
        excluded_count,
        len(recent_indices),
        int(np.count_nonzero(predictions == -1)),
    )

    candidates: list[dict] = []
    for position, index in enumerate(recent_indices):
        if predictions[position] != -1:
            continue
        score = float(scores[position])
        if score >= settings.score_threshold:
            continue

        row = rows[index]
        reason = _describe_reason(
            row.cpu, row.ram, *(float(v) for v in features[index, 2:6])
        )
        if not uses_original_features:
            rise_30m, rise_2h = features[index, 6:]
            if rise_30m >= 4 or rise_2h >= 8:
                trend = (
                    f"rising RAM (30 min: {rise_30m:+.1f} pp, 2 h: {rise_2h:+.1f} pp)"
                )
                reason = f"{reason}, {trend}" if reason else trend
            if profile and reason is None and features[index, 0] >= 65:
                expected = seasonal_cpu_level(int(ts[index] // 3600), profile)
                if expected is not None:
                    reason = (
                        f"CPU above seasonal level ({row.cpu:.1f}% vs {expected:.1f}%)"
                    )
        if reason is None:
            if row.cpu < WEAK_COMBINED_LIMIT and row.ram < WEAK_COMBINED_LIMIT:
                continue
            reason = f"combined anomaly (cpu={row.cpu:.1f}%, ram={row.ram:.1f}%)"

        candidates.append(
            {
                "metric_id": row.id,
                "cpu": row.cpu,
                "ram": row.ram,
                "timestamp": as_utc(row.timestamp),
                "reason": reason,
                "score": round(score, 4),
                "device": row.device,
            }
        )

    return mode, candidates


def _detect_chunk(
    db: Session,
    devices: list[str],
    cutoff_new: float,
    user_detector=None,
    trained_devices: set[str] | None = None,
    *,
    load_user: bool = False,
) -> dict:
    """Detect and persist anomalies for a batch of devices using batch DB queries."""
    if load_user:
        user_detector, trained_devices = _load_user_model(db)
    trained_set = trained_devices or set()

    by_device = _fetch_chunk_metrics(db, devices)
    history_starts = {
        device: as_utc(rows[0].timestamp) - ANOMALY_HISTORY_MARGIN
        for device, rows in by_device.items()
        if len(rows) >= settings.min_points
        and as_utc(rows[-1].timestamp).timestamp() >= cutoff_new
        and (user_detector is None or device not in trained_set)
    }
    known_by_device = _fetch_known_anomalies(db, history_starts)

    active = {
        device: rows
        for device, rows in by_device.items()
        if rows and as_utc(rows[-1].timestamp).timestamp() >= cutoff_new
    }
    profiles = (
        hourly_cpu_history(
            db,
            list(active),
            min(rows[0].timestamp for rows in active.values()),
            max(rows[-1].timestamp for rows in active.values()),
        )
        if active
        else {}
    )

    modes: set[str] = set()
    candidates: list[dict] = []
    devices_checked = 0

    for device in devices:
        rows = by_device.get(device)
        if not rows:
            continue
        scored = _score_device(
            device,
            rows,
            cutoff_new,
            user_detector,
            trained_set,
            known_by_device.get(device, []),
            profiles.get(device),
        )
        if scored is None:
            continue
        mode, device_candidates = scored
        modes.add(mode)
        devices_checked += 1
        candidates.extend(device_candidates)

    inserted_count = 0
    if candidates:
        inserted_ids = db.scalars(
            insert(Anomaly)
            .on_conflict_do_nothing(index_elements=["metric_id"])
            .returning(Anomaly.metric_id),
            candidates,
        )
        inserted_count = len(inserted_ids.all())
        db.commit()
        logger.info(
            "Saved %d new anomalies across %d checked devices",
            inserted_count,
            devices_checked,
        )

    return {
        "status": "ok",
        "mode": "mixed" if len(modes) > 1 else next(iter(modes), "auto"),
        "devices_checked": devices_checked,
        "anomalies_found": inserted_count,
    }


@app.task(name="ml.detect_chunk")
def detect_chunk(devices: list[str], cutoff_epoch: float):
    """Process one chunk of devices in a worker task."""
    db = SessionLocal()
    try:
        return _detect_chunk(db, devices, cutoff_epoch, load_user=True)
    except Exception:
        db.rollback()
        logger.exception("Server error during detect_chunk")
        return {"status": "error", "error": "Server error"}
    finally:
        db.close()


@app.task(name="ml.detect_anomalies")
def detect_anomalies():
    """Dispatch chunked detection tasks or run inline when devices fit in one chunk."""
    db = SessionLocal()
    try:
        cutoff_new = (
            datetime.now(UTC) - timedelta(minutes=DETECTION_LOOKBACK_MINUTES)
        ).timestamp()

        user_detector, trained_devices = _load_user_model(db)
        devices = [
            device
            for device in db.scalars(select(Metric.device).distinct()).all()
            if device
        ]

        all_user_mode = (
            user_detector is not None
            and bool(devices)
            and set(devices).issubset(trained_devices)
        )
        chunk_size = USER_MODEL_CHUNK_SIZE if all_user_mode else AUTO_CHUNK_SIZE

        if len(devices) <= chunk_size:
            return _detect_chunk(
                db,
                devices,
                cutoff_new,
                user_detector=user_detector,
                trained_devices=trained_devices,
            )

        chunks = [
            devices[i : i + chunk_size] for i in range(0, len(devices), chunk_size)
        ]
        signatures = (
            app.signature("ml.detect_chunk", args=(chunk, cutoff_new))
            for chunk in chunks
        )
        group(signatures).apply_async(expires=TASK_EXPIRES_SECONDS)
        return {
            "status": "dispatched",
            "chunks": len(chunks),
            "devices": len(devices),
        }

    except Exception:
        db.rollback()
        logger.exception("Server error during detect_anomalies")
        return {"status": "error", "error": "Server error"}
    finally:
        db.close()
