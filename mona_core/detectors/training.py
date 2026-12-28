"""User-model training Celery tasks."""

import logging
from datetime import UTC, datetime, timedelta
from itertools import groupby

import numpy as np
from sqlalchemy import select

from mona_core.celery_conf import app
from mona_core.db.session import SessionLocal
from mona_core.db.tables import Anomaly, Device, Metric, TrainedModel
from mona_core.detectors import model_registry
from mona_core.detectors.anomaly_core import (
    TICK,
    as_utc,
    fill,
    grid,
    known_anomaly_mask,
)
from mona_core.detectors.boosting import MIN_POINTS as MIN_TRAINING_POINTS
from mona_core.detectors.boosting import WEEK, dump_model, fit_profile

logger = logging.getLogger(__name__)

MAX_STORED_MODELS = 10


@app.task(name="tasks.train_model_task", soft_time_limit=900, time_limit=960)
def train_model_task(hours: float, note: str = "", activate: bool = True):
    """Train a pair of boosted detectors per device for a selected reference period."""
    if not 1.5 <= hours <= 168:
        return {
            "status": "error",
            "message": "Choose between 1.5 and 168 reference hours.",
        }
    db = SessionLocal()
    try:
        end = datetime.now(UTC)
        since = end - timedelta(hours=hours)
        rows = db.execute(
            select(
                Metric.device,
                Metric.timestamp,
                Metric.cpu,
                Metric.ram,
                Device.history_start,
            )
            .outerjoin(Device, Device.name == Metric.device)
            .where(
                Device.history_start.is_(None)
                | (Metric.timestamp >= Device.history_start),
                Metric.timestamp >= since,
                Metric.timestamp < end,
                Metric.device.is_not(None),
            )
            .order_by(Metric.device, Metric.timestamp, Metric.id)
            .execution_options(yield_per=2048)
        )

        profiles = {}
        period_bounds: list[tuple[datetime, datetime]] = []
        excluded_points = largest_device_sample = n_points = 0
        for device_name, group in groupby(rows, key=lambda r: r.device):
            device_rows = list(group)
            origin = as_utc(device_rows[0].timestamp).timestamp()
            size = min(
                WEEK,
                round((as_utc(device_rows[-1].timestamp).timestamp() - origin) / TICK)
                + 1,
            )
            data, valid, sources = grid(device_rows, origin, size)
            earliest = since - timedelta(minutes=5)
            if device_rows[0].history_start is not None:
                earliest = max(earliest, as_utc(device_rows[0].history_start))
            anomaly_times = db.scalars(
                select(Anomaly.timestamp).where(
                    Anomaly.device == device_name,
                    Anomaly.timestamp >= earliest,
                )
            ).all()
            excluded = known_anomaly_mask(
                origin + np.arange(size) * TICK, data[:, 0], data[:, 1], anomaly_times
            )
            excluded_points += int((valid & excluded).sum())
            valid &= ~excluded
            used = np.flatnonzero(valid)
            largest_device_sample = max(largest_device_sample, len(used))
            if len(used) < MIN_TRAINING_POINTS:
                continue
            profile = fit_profile(fill(data, valid), valid, origin)
            if profile is None:
                continue
            profiles[device_name] = profile
            period_bounds.append(
                (sources[used[0]].timestamp, sources[used[-1]].timestamp)
            )
            n_points += len(used)
        if not profiles:
            if largest_device_sample < MIN_TRAINING_POINTS:
                message = (
                    "Not enough clean data for training. "
                    f"Found {largest_device_sample} points on a single device, "
                    f"but at least {MIN_TRAINING_POINTS} are required."
                )
            else:
                message = "Too many gaps in the training data. Choose a longer period."
            return {"status": "error", "message": message}

        record = TrainedModel(
            model_data=dump_model(profiles),
            trained_devices=list(profiles),
            trained_by=model_registry.USER,
            points_count=n_points,
            period_from=min(start for start, _ in period_bounds),
            period_to=max(end for _, end in period_bounds),
            note=(note or "").strip() or None,
            is_active=False,
        )
        db.add(record)
        db.flush()

        if activate:
            model_registry.activate(db, record.id)

        model_registry.prune(db, keep=MAX_STORED_MODELS)
        db.commit()

        return {
            "status": "success",
            "message": (
                f"Model trained on {n_points} clean points over the last {hours} h "
                f"({len(profiles)} device(s)); excluded {excluded_points} points "
                "around known anomalies."
                + ("" if activate else " Saved, not activated.")
            ),
        }

    except Exception:
        db.rollback()
        logger.exception("Server error during training model")
        return {"status": "error", "message": "Server error"}
    finally:
        db.close()
