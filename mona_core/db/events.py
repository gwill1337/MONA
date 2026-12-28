from datetime import UTC, datetime

from sqlalchemy import String, column, delete, inspect, select, update, values
from sqlalchemy.orm import Session

from mona_core.db.locks import lock_histories
from mona_core.db.tables import (
    DetectionState,
    Device,
    DeviceProfile,
    Metric,
    MetricAggregate,
)


def invalidate_histories(db: Session, _context, _instances) -> None:
    earliest: dict[str, datetime] = {}

    def mark(device: str, at: datetime) -> None:
        at = at.replace(tzinfo=UTC) if at.tzinfo is None else at.astimezone(UTC)
        earliest[device] = min(earliest.get(device, at), at)

    registrations = {row.name: row for row in db.new if isinstance(row, Device)}
    moved = []
    for row in db.new:
        if isinstance(row, Metric):
            if row.timestamp is None:
                row.timestamp = datetime.now(UTC)
            mark(row.device if row.device is not None else "default", row.timestamp)
    for row in db.dirty.union(db.deleted):
        if not isinstance(row, Metric) or (
            row not in db.deleted and not db.is_modified(row)
        ):
            continue
        attrs = inspect(row).attrs
        old_device = attrs.device.history.deleted
        old_time = attrs.timestamp.history.deleted
        if old_device:
            moved.append(row.id)
        mark(
            old_device[0] if old_device else row.device,
            old_time[0] if old_time else row.timestamp,
        )
        if row not in db.deleted:
            mark(row.device, row.timestamp)
    if not earliest and not registrations:
        return

    lock_histories(db, earliest.keys() | registrations.keys())
    if registrations:
        # A reused name must not inherit a previous machine's checkpoint.
        names = (
            values(column("name", String))
            .data([(name,) for name in registrations])
            .cte("registrations")
        )
        reused = db.scalars(
            select(names.c.name).where(
                select(Metric.id).where(Metric.device == names.c.name).exists()
                | select(MetricAggregate.id)
                .where(MetricAggregate.device == names.c.name)
                .exists()
                | select(DetectionState.device)
                .where(DetectionState.device == names.c.name)
                .exists()
            )
        ).all()
        if reused:
            db.execute(delete(DetectionState).where(DetectionState.device.in_(reused)))
            for name in reused:
                registrations[name].history_start = datetime.now(UTC)
    if moved:
        db.execute(
            delete(DeviceProfile).where(DeviceProfile.first_metric_id.in_(moved))
        )
    # UPDATE starts the SQLite transaction before the first metric INSERT.
    groups: dict[datetime, list[str]] = {}
    for device, at in earliest.items():
        groups.setdefault(at, []).append(device)
    for at, devices in groups.items():
        db.execute(
            update(DetectionState)
            .where(
                DetectionState.device.in_(devices),
                DetectionState.boundary >= at,
                DetectionState.invalidated.is_(False),
            )
            .values(invalidated=True, revision=DetectionState.revision + 1)
            .execution_options(synchronize_session="fetch")
        )
