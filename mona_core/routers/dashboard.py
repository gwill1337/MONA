from datetime import UTC, datetime, timedelta
from itertools import groupby
from math import ceil, floor
from typing import Any, TypedDict

from fastapi import Depends, Query
from pydantic import AwareDatetime, BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from mona_core.db import Anomaly, Metric, TrainedModel
from mona_core.schemas.dashboard import DashboardAnomaly, DashboardMetric, DashboardOut
from mona_core.schemas.models import ModelInfo
from mona_core.security import (
    get_db,
    user_router,
)


class LatestDeviceMetric(TypedDict):
    timestamp: datetime
    device: str
    cpu: float
    ram: float
    peak: float


class DashboardSelection(BaseModel):
    devices: list[str]
    hours: int = 1
    start: AwareDatetime | None = None
    end: AwareDatetime | None = None


class AnomalyIntervalSelection(BaseModel):
    devices: list[str]
    start: AwareDatetime
    end: AwareDatetime


@user_router.post("/dashboard/anomaly-log")
def dashboard_anomaly_log(
    selection: AnomalyIntervalSelection, db: Session = Depends(get_db)
):
    rows = db.execute(
        select(Anomaly, func.count().over())
        .where(
            Anomaly.device.in_(set(selection.devices)),
            Anomaly.timestamp >= selection.start,
            Anomaly.timestamp <= selection.end,
        )
        .order_by(Anomaly.timestamp.desc(), Anomaly.id.desc())
        .limit(100)
    ).all()
    return {
        "total": rows[0][1] if rows else 0,
        "items": [DashboardAnomaly.model_validate(event) for event, _ in rows],
    }


def _percentile(sorted_values, fraction):
    position = (len(sorted_values) - 1) * fraction
    low = sorted_values[floor(position)]
    return low + (sorted_values[ceil(position)] - low) * (position % 1)


def _bucket_seconds(hours: float) -> int:
    if hours >= 168:
        return 3600
    if hours > 12:
        return 600
    return 60


@user_router.post("/dashboard/view")
def dashboard_view(selection: DashboardSelection, db: Session = Depends(get_db)):
    names = set(selection.devices)
    until = selection.end or datetime.now(UTC)
    since = selection.start
    if since is None and selection.hours > 0:
        since = until - timedelta(hours=selection.hours)
    duration = (until - since).total_seconds() if since else 720 * 3600
    step = _bucket_seconds(duration / 3600)
    bucket = func.floor(func.extract("epoch", Metric.timestamp) / step) * step
    columns = [Metric.device, bucket.label("bucket"), Metric.cpu, Metric.ram]
    overview = len(names) > 5
    if overview:
        for field in ("cpu", "ram"):
            columns.append(
                func.first_value(Metric.timestamp)
                .over(
                    partition_by=(bucket, Metric.device),
                    order_by=(getattr(Metric, field).desc(), Metric.timestamp),
                )
                .label(field + "_time")
            )
    samples = select(*columns).where(
        Metric.device.in_(names), Metric.timestamp <= until
    )
    events = select(Anomaly).where(
        Anomaly.device.in_(names), Anomaly.timestamp <= until
    )
    if since:
        samples = samples.where(Metric.timestamp >= since)
        events = events.where(Anomaly.timestamp >= since)
    src = samples.subquery().c
    aggregates = [src.bucket, src.device]
    for field in ("cpu", "ram"):
        aggregates.extend(
            [
                func.avg(src[field]).label(field),
                func.max(src[field]).label(field + "_peak"),
            ]
        )
        if overview:
            aggregates.append(func.min(src[field + "_time"]).label(field + "_time"))
    grouped = (
        select(*aggregates)
        .group_by(src.bucket, src.device)
        .order_by(src.bucket, src.device)
    )
    metrics, fleet = [], []
    latest: dict[str, LatestDeviceMetric] = {}
    chart_end = None
    for epoch, group in groupby(
        db.execute(grouped.execution_options(yield_per=1000)), lambda r: r.bucket
    ):
        rows = list(group)
        timestamp = datetime.fromtimestamp(float(epoch), UTC)
        chart_end = min(int(float(epoch) + step) * 1000, int(until.timestamp() * 1000))
        for r in rows:
            old = latest.get(r.device)
            latest[r.device] = LatestDeviceMetric(
                timestamp=timestamp,
                device=r.device,
                cpu=r.cpu,
                ram=r.ram,
                peak=max(r.cpu_peak, old["peak"]) if old else r.cpu_peak,
            )
            if not overview:
                metrics.append(
                    dict(timestamp=timestamp, device=r.device, cpu=r.cpu, ram=r.ram)
                )
        if overview:
            point: dict[str, Any] = dict(timestamp=timestamp, count=len(rows))
            for field in ("cpu", "ram"):
                values = sorted(getattr(r, field) for r in rows)
                winner = max(rows, key=lambda r: getattr(r, field + "_peak"))
                point[field] = dict(
                    band=[_percentile(values, 0.1), _percentile(values, 0.9)],
                    median=_percentile(values, 0.5),
                    peak=getattr(winner, field + "_peak"),
                    device=winner.device,
                    time=getattr(winner, field + "_time"),
                )
            fleet.append(point)
    event_bucket = func.floor(func.extract("epoch", Anomaly.timestamp) / step) * step
    grouped_events = (
        events.with_only_columns(event_bucket, Anomaly.device, func.count())
        .group_by(event_bucket, Anomaly.device)
        .order_by(event_bucket)
    )
    counts: dict[str, int] = {}
    anomaly_intervals = []
    for epoch, group in groupby(db.execute(grouped_events), lambda row: row[0]):
        samples_count = devices_count = 0
        for _, name, count in group:
            counts[name] = counts.get(name, 0) + count
            samples_count += count
            devices_count += 1
        start_ms = int(epoch) * 1000
        anomaly_intervals.append(
            dict(
                start=start_ms,
                end=min(start_ms + step * 1000, int(until.timestamp() * 1000)),
                samples=samples_count,
                devices=devices_count,
            )
        )
    anomalies = db.scalars(
        events.order_by(Anomaly.timestamp.desc(), Anomaly.id.desc()).limit(100)
    )
    return dict(
        metrics=metrics,
        overview=fleet,
        latest=list(latest.values()),
        counts=counts,
        chart_end=chart_end,
        anomaly_intervals=anomaly_intervals,
        anomalies=[DashboardAnomaly.model_validate(a) for a in anomalies],
    )


@user_router.get("/dashboard", response_model=DashboardOut)
def get_dashboard_data(
    hours: int = 1,
    start: datetime | None = None,
    end: datetime | None = None,
    device: str | None = None,
    max_points: int = Query(default=2000, le=10000),
    db: Session = Depends(get_db),
) -> DashboardOut:
    devices = list(db.scalars(select(Metric.device).distinct()).all())

    now = datetime.now(UTC)

    since: datetime | None
    until: datetime

    if start and end:
        since = start
        until = end
        delta_hours = (until - since).total_seconds() / 3600
    else:
        delta_hours = hours if hours and hours > 0 else 720
        since = now - timedelta(hours=delta_hours) if hours and hours > 0 else None
        until = now

    bucket_seconds = _bucket_seconds(delta_hours)

    epoch_bucket = (
        func.floor(func.extract("epoch", Metric.timestamp) / bucket_seconds)
        * bucket_seconds
    )
    bucket_timestamp = func.to_timestamp(epoch_bucket)

    stmt_m = (
        select(
            Metric.device,
            bucket_timestamp.label("timestamp"),
            func.avg(Metric.cpu).label("cpu"),
            func.avg(Metric.ram).label("ram"),
        )
        .group_by(Metric.device, epoch_bucket)
        .order_by(epoch_bucket.asc())
        .limit(max_points)
    )

    stmt_a = select(Anomaly).order_by(Anomaly.timestamp.asc())

    if device:
        stmt_m = stmt_m.where(Metric.device == device)
        stmt_a = stmt_a.where(Anomaly.device == device)
    if since:
        stmt_m = stmt_m.where(Metric.timestamp >= since)
        stmt_a = stmt_a.where(Anomaly.timestamp >= since)
    if until:
        stmt_m = stmt_m.where(Metric.timestamp <= until)
        stmt_a = stmt_a.where(Anomaly.timestamp <= until)

    raw_metrics = db.execute(stmt_m).all()

    metrics = [
        DashboardMetric(
            id=i,
            device=row.device,
            cpu=float(row.cpu),
            ram=float(row.ram),
            timestamp=row.timestamp,
        )
        for i, row in enumerate(raw_metrics)
    ]

    anomalies = list(db.scalars(stmt_a).all())

    model_record = db.scalars(
        select(TrainedModel)
        .where(TrainedModel.trained_by == "user")
        .order_by(TrainedModel.trained_at.desc())
        .limit(1)
    ).first()

    return DashboardOut(
        devices=devices,
        model=ModelInfo.model_validate(model_record) if model_record else None,
        metrics=[DashboardMetric.model_validate(m) for m in metrics],
        anomalies=[DashboardAnomaly.model_validate(a) for a in anomalies],
    )
