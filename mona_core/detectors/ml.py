"""Chunked inference and persistence of CPU / RAM episode openings."""

import logging
from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta

from celery import group
from sqlalchemy import String, column, func, select, true, values
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session
from sqlalchemy.sql import FromClause

from mona_core.celery_conf import TASK_EXPIRES_SECONDS, app
from mona_core.db.locks import lock_histories
from mona_core.db.session import SessionLocal
from mona_core.db.tables import (
    Anomaly,
    DetectionState,
    Device,
    DeviceProfile,
    Metric,
    TrainedModel,
)
from mona_core.detectors.anomaly_core import TICK, as_utc, fill, grid
from mona_core.detectors.boosting import DAY, WEEK, Profile, fit_profile, load_model
from mona_core.detectors.context import Context
from mona_core.detectors.context_store import Snapshot, restore, save
from mona_core.detectors.detection import DETECTION_LOOKBACK_MINUTES, detect
from mona_core.detectors.model_registry import get_active

logger = logging.getLogger(__name__)
AUTO_CHUNK_SIZE = 50
USER_MODEL_CHUNK_SIZE = 200
HISTORY_POINTS = 180
DATA_ERRORS = (ValueError, ArithmeticError, IndexError)


def _fetch_chunk_metrics(db: Session, devices: list[str]) -> dict[str, list]:
    """Fetch the latest `HISTORY_POINTS` metrics per device in one batch query."""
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
            .limit(HISTORY_POINTS)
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
            latest.c.rn <= HISTORY_POINTS
        )

    rows = db.execute(stmt.order_by(latest.c.device, latest.c.timestamp, latest.c.id))
    by_device: dict[str, list] = defaultdict(list)
    for row in rows:
        by_device[row.device].append(row)
    return by_device


def _device_histories(db: Session, devices: list[str]) -> dict:
    """Load the first sample, auto profile and latest episode in one batch."""
    if not devices:
        return {}
    requested = (
        values(column("device", String)).data([(d,) for d in devices]).cte("requested")
    )
    start = Device.history_start
    first = (
        select(Metric.id)
        .where(
            Metric.device == requested.c.device,
            start.is_(None) | (Metric.timestamp >= start),
        )
        .order_by(Metric.timestamp, Metric.id)
        .limit(1)
        .correlate(requested, Device)
        .scalar_subquery()
    )
    latest_episode = (
        select(Anomaly.id)
        .where(
            Anomaly.device == requested.c.device,
            start.is_(None) | (Anomaly.timestamp >= start),
        )
        .order_by(Anomaly.timestamp.desc(), Anomaly.id.desc())
        .limit(1)
        .correlate(requested, Device)
        .scalar_subquery()
    )
    stmt = (
        select(
            requested.c.device,
            Anomaly,
            Metric.id,
            Metric.timestamp,
            start,
            DeviceProfile.training_day,
            DeviceProfile.profile,
        )
        .select_from(requested)
        .outerjoin(Device, Device.name == requested.c.device)
        .join(Metric, Metric.id == first)
        .outerjoin(DeviceProfile, DeviceProfile.first_metric_id == Metric.id)
        .outerjoin(Anomaly, Anomaly.id == latest_episode)
    )
    return {r.device: r for r in db.execute(stmt)}


def _auto_profile(
    db: Session, history, latest: datetime
) -> tuple[Profile | None, float | None]:
    origin = as_utc(history.timestamp)
    days = (as_utc(latest) - origin).days
    if days < 7:
        return None, None
    if history.profile is not None:
        try:
            profile = Profile.decode(history.profile)
            return profile, profile.origin + WEEK * TICK
        except Exception:
            logger.exception(
                "Invalid stored profile for %s, rebuilding", history.device
            )
    elif history.training_day == days:
        return None, None

    # Retry a sparse week at most once per completed device day.
    day = (
        history.training_day
        if history.profile is not None
        else (7 if history.training_day is None else days)
    )
    end = origin + timedelta(days=day)
    start = end - timedelta(days=7)
    stmt = (
        select(Metric.timestamp, Metric.cpu, Metric.ram)
        .where(
            Metric.device == history.device,
            Metric.timestamp >= start,
            Metric.timestamp < end,
        )
        .order_by(Metric.timestamp, Metric.id)
    )
    data, valid, _ = grid(db.execute(stmt), start.timestamp(), WEEK)
    try:
        profile = fit_profile(fill(data, valid), valid, start.timestamp())
    except Exception:
        logger.exception(
            "Auto training failed for %s. Keeping MONA Shape and MONA Trend until the next device day.",
            history.device,
        )
        profile = None
    fields = dict(
        training_day=day, profile=profile.encode() if profile is not None else None
    )
    db.execute(
        insert(DeviceProfile)
        .values(first_metric_id=history.id, **fields)
        .on_conflict_do_update(index_elements=["first_metric_id"], set_=fields)
    )
    return profile, end.timestamp()


def _advance_history(db, history, rows, cutoff, profile, switch, state):
    """Replay missing samples in day-sized batches and persist only current episodes."""
    origin = as_utc(history.timestamp).timestamp()
    device = history.device
    latest = rows[-1]
    stop = round((as_utc(latest.timestamp).timestamp() - origin) / TICK) + 1
    model = Context()
    if state is None:
        state = DetectionState(first_metric_id=history.id, device=device)
    elif state.invalidated or state.first_metric_id != history.id:
        # Corrections rebuild future decisions without republishing past incidents.
        cutoff = max(cutoff, as_utc(state.boundary).timestamp())
    else:
        try:
            snapshot, model = restore(state, origin)
            if snapshot.device != device or model.state.tick > stop:
                raise ValueError("History changed")
            if model.state.tick == stop:
                if snapshot.source_id == latest.id:
                    return []
                raise ValueError("Latest slot changed")
        except ValueError:
            logger.warning(
                "Rebuilding Context for %s from its first metric", device, exc_info=True
            )
            model = Context()
            cutoff = max(cutoff, as_utc(state.boundary).timestamp())
    # New profiles only score unconsumed slots. Learned recovery history is
    # independent of the active model. No old decisions are reclassified.
    start = model.state.tick
    events = []
    while model.state.tick < stop:
        first = model.state.tick
        end = min(first + DAY, stop)
        # Keep the complete publication window in the final batch.
        if stop - end < 2 * DETECTION_LOOKBACK_MINUTES * 60 // TICK:
            end = stop
        left = origin + (first - 0.5) * TICK
        right = origin + (end - 0.5) * TICK
        if end == stop and (
            len(rows) < HISTORY_POINTS or as_utc(rows[0].timestamp).timestamp() < left
        ):
            batch = rows
        else:
            batch = db.execute(
                select(
                    Metric.id, Metric.device, Metric.cpu, Metric.ram, Metric.timestamp
                )
                .where(
                    Metric.device == device,
                    Metric.timestamp >= datetime.fromtimestamp(max(origin, left), UTC),
                    Metric.timestamp
                    <= min(
                        as_utc(latest.timestamp), datetime.fromtimestamp(right, UTC)
                    ),
                )
                .order_by(Metric.timestamp, Metric.id)
            )
        events.extend(
            detect(
                batch,
                origin,
                cutoff,
                profile,
                switch,
                previous=history.Anomaly,
                context=model,
                stop=end,
                resume=True,
            )
        )
    snap = Snapshot(
        device=device,
        first_id=history.id,
        origin=origin,
        cadence=TICK,
        source_id=latest.id,
        switch=switch,
        state=model.state,
    )
    state.first_metric_id = history.id
    state.invalidated = False
    save(state, snap, model, stop - start)
    db.add(state)
    return events


def _detect_chunk(
    db: Session,
    devices: list[str],
    cutoff_new: float,
    record: TrainedModel | None = None,
    *,
    load_user: bool = False,
) -> dict:
    """Run current histories together and recover stale histories independently."""
    if load_user:
        record = get_active(db)
    manual = {}
    trained_at = None
    if record is not None and set(devices).intersection(record.trained_devices):
        try:
            manual = load_model(record.model_data, record.trained_devices)
            trained_at = as_utc(record.trained_at)
        except Exception:
            logger.exception("Invalid manual profiles, using auto mode")
            manual = {}

    failed = []
    checked = inserted = 0
    modes: set[str] = set()
    batches = deque([devices])
    while batches:
        batch = batches.popleft()
        try:
            count, saved, used, deferred = _process_batch(
                db, batch, cutoff_new, manual, trained_at
            )
        except DATA_ERRORS:
            db.rollback()
            if len(devices) <= 1:
                raise
            if len(batch) == 1:
                logger.exception("Invalid detection data for %s", batch[0])
                failed.append(batch[0])
                continue
            logger.exception("Retrying detection one device at a time")
            batches.extend([device] for device in batch)
            continue
        checked += count
        inserted += saved
        modes.update(used)
        batches.extend([device] for device in deferred)
    return {
        "status": ("partial" if checked else "error") if failed else "ok",
        **({"failed_devices": failed} if failed else {}),
        "mode": "mixed" if len(modes) > 1 else next(iter(modes), "auto"),
        "devices_checked": checked,
        "anomalies_found": inserted,
    }


def _process_batch(
    db: Session,
    devices: list[str],
    cutoff_new: float,
    manual: dict[str, Profile],
    trained_at: datetime | None,
) -> tuple[int, int, set[str], list[str]]:
    lock_histories(db, devices)
    by_device = _fetch_chunk_metrics(db, devices)
    active = {
        device: rows
        for device, rows in by_device.items()
        if rows and as_utc(rows[-1].timestamp).timestamp() >= cutoff_new
    }
    histories = _device_histories(db, list(active))
    states = (
        {
            row.device: row
            for row in db.scalars(
                select(DetectionState)
                .where(DetectionState.device.in_(list(histories)))
                .execution_options(populate_existing=True)
            )
        }
        if histories
        else {}
    )
    deferred = []
    modes: set[str] = set()
    candidates: list[dict] = []
    devices_checked = 0
    profile: Profile | None
    switch: float | None
    for device, rows in active.items():
        history = histories.get(device)
        if history is None:
            continue
        if history.history_start is not None:
            start = as_utc(history.history_start)
            rows = [row for row in rows if as_utc(row.timestamp) >= start]
            if not rows:
                continue
        state = states.get(device)
        # Release the batch locks before doing an unbounded replay. Each
        # deferred device re-reads its inputs under its own transaction lock.
        if len(devices) > 1 and (
            state is None
            or state.invalidated
            or state.first_metric_id != history.id
            or (as_utc(rows[-1].timestamp) - as_utc(state.boundary)).total_seconds()
            > HISTORY_POINTS * TICK
        ):
            deferred.append(device)
            continue
        if (
            device in manual
            and trained_at is not None
            and (
                history.history_start is None
                or trained_at >= as_utc(history.history_start)
            )
        ):
            profile = manual[device]
            switch = trained_at.timestamp()
            modes.add("user_model")
        else:
            profile, switch = _auto_profile(db, history, rows[-1].timestamp)
            modes.add("auto")
        devices_checked += 1
        candidates.extend(
            _advance_history(db, history, rows, cutoff_new, profile, switch, state)
        )

    inserted_count = 0
    if candidates:
        inserted_ids = db.scalars(
            insert(Anomaly)
            .on_conflict_do_nothing(index_elements=["metric_id"])
            .returning(Anomaly.metric_id),
            candidates,
        )
        inserted_count = len(inserted_ids.all())

        logger.info(
            "Saved %d new anomalies across %d checked devices",
            inserted_count,
            devices_checked,
        )

    db.commit()
    return devices_checked, inserted_count, modes, deferred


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

        record = get_active(db)
        trained_devices = set(record.trained_devices) if record else set()
        devices = [
            device
            for device in db.scalars(select(Metric.device).distinct()).all()
            if device
        ]

        all_user_mode = (
            record is not None
            and bool(devices)
            and set(devices).issubset(trained_devices)
        )
        chunk_size = USER_MODEL_CHUNK_SIZE if all_user_mode else AUTO_CHUNK_SIZE

        if len(devices) <= chunk_size:
            return _detect_chunk(
                db,
                devices,
                cutoff_new,
                record=record,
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
