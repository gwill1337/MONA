import json
from datetime import UTC, datetime, timedelta
from typing import Literal

from server import mcp
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from mona_core.db.metric_history import history, weighted_mean
from mona_core.db.session import SessionLocal
from mona_core.db.tables import Anomaly, Device
from mona_core.detectors.anomaly_core import as_utc


def _parse_time(value: str | None) -> datetime | None:
    if value is None:
        return None
    try:
        return as_utc(datetime.fromisoformat(value))
    except OverflowError as exc:
        raise ValueError("Timestamp outside the UTC range") from exc


def _iso(value: datetime | None) -> str | None:
    return as_utc(value).isoformat() if value is not None else None


def _episode(row: Anomaly) -> dict:
    return {
        "id": row.id,
        "metric_id": row.metric_id,
        "device": row.device,
        "cpu": row.cpu,
        "ram": row.ram,
        "timestamp": _iso(row.timestamp),
        "detected_at": _iso(row.detected_at),
        "last_hit_at": _iso(row.last_hit_at),
        "reason": row.reason,
        "score": row.score,
    }


def _summary(
    db: Session,
    device: str,
    start: datetime,
    end: datetime,
    *,
    include_start: bool = True,
    include_end: bool = True,
) -> dict:
    points = history()
    ts = points.timestamp
    row = db.execute(
        select(
            func.coalesce(func.sum(points.sample_count), 0).label("samples"),
            func.min(ts).label("first"),
            func.max(ts).label("last"),
            func.min(points.cpu_min).label("cpu_min"),
            weighted_mean(points, "cpu").label("cpu_avg"),
            func.max(points.cpu_max).label("cpu_max"),
            func.min(points.ram_min).label("ram_min"),
            weighted_mean(points, "ram").label("ram_avg"),
            func.max(points.ram_max).label("ram_max"),
        ).where(
            points.device == device,
            ts >= start if include_start else ts > start,
            ts <= end if include_end else ts < end,
        )
    ).one()
    return {
        "start_time": _iso(start),
        "end_time": _iso(end),
        "start_inclusive": include_start,
        "end_inclusive": include_end,
        "end_in_future": end > datetime.now(UTC),
        "count": int(row.samples),
        "first_timestamp": _iso(row.first),
        "last_timestamp": _iso(row.last),
        "unit": "percent",
        "cpu": {"min": row.cpu_min, "avg": row.cpu_avg, "max": row.cpu_max},
        "ram": {"min": row.ram_min, "avg": row.ram_avg, "max": row.ram_max},
    }


@mcp.tool(tags={"read"})
def get_device_metrics(
    device: str,
    limit: int = 50,
    offset: int = 0,
    start_time: str | None = None,
    end_time: str | None = None,
    mode: Literal["raw", "summary"] = "raw",
) -> str:
    """Get paginated device readings or a CPU/RAM summary in percent.

    Args:
        device: Device identifier stored in Metric.device.
        limit: Maximum number of records to return (1-200).
        offset: Number of records to skip.
        start_time: Optional ISO 8601 start timestamp, inclusive.
        end_time: Optional ISO 8601 end timestamp, inclusive.
        mode: "summary" requires both timestamps and aggregates the whole
            interval regardless of pagination. Naive timestamps are UTC.
    """
    if not 1 <= limit <= 200:
        return json.dumps({"error": "limit must be between 1 and 200"})

    if offset < 0:
        return json.dumps({"error": "offset must be >= 0"})

    try:
        start, end = _parse_time(start_time), _parse_time(end_time)
    except ValueError:
        return json.dumps({"error": "Invalid ISO 8601 timestamp"})

    if start is not None and end is not None and start > end:
        return json.dumps({"error": "start_time must be <= end_time"})

    points = history()
    filters = [points.device == device]

    if start is not None:
        filters.append(points.timestamp >= start)

    if end is not None:
        filters.append(points.timestamp <= end)

    with SessionLocal() as session:
        if mode == "summary":
            if start is None or end is None:
                return json.dumps({"error": "summary requires start_time and end_time"})
            return json.dumps(
                {"device": device, "summary": _summary(session, device, start, end)}
            )

        total = session.scalar(select(func.count(points.device)).where(*filters))

        metrics = session.execute(
            select(*points)
            .where(*filters)
            .order_by(points.timestamp.desc(), points.cursor_id.desc())
            .limit(limit)
            .offset(offset)
        ).all()

        return json.dumps(
            {
                "device": device,
                "pagination": {
                    "limit": limit,
                    "offset": offset,
                    "total": total or 0,
                    "has_more": offset + len(metrics) < (total or 0),
                },
                "data": [
                    {
                        "id": m.id,
                        **(
                            {
                                key: getattr(m, key)
                                for key in (
                                    "cpu_min",
                                    "cpu_max",
                                    "ram_min",
                                    "ram_max",
                                    "interval_seconds",
                                    "sample_count",
                                )
                            }
                            if m.interval_seconds
                            else {}
                        ),
                        "device": m.device,
                        "cpu": m.cpu,
                        "ram": m.ram,
                        "timestamp": m.timestamp.isoformat(),
                    }
                    for m in metrics
                ],
            },
            ensure_ascii=False,
        )


@mcp.tool(tags={"read"})
def get_mona_anomalies(
    device: str | None = None,
    limit: int = 50,
    offset: int = 0,
    start_time: str | None = None,
    end_time: str | None = None,
    min_score: float | None = None,
    max_score: float | None = None,
    anomaly_id: int | None = None,
) -> str:
    """Get paginated ML anomalies with optional filters.

    Args:
        device: Optional device identifier.
        limit: Maximum number of anomalies to return (1-200).
        offset: Number of records to skip.
        start_time: Optional ISO 8601 start timestamp, inclusive.
        end_time: Optional ISO 8601 end timestamp, inclusive.
        min_score: Optional minimum anomaly score, inclusive.
        max_score: Optional maximum anomaly score, inclusive.
        anomaly_id: Exact episode ID, combined with the other filters.
            last_hit_at is the latest detector hit, not a recovery time.
    """
    if not 1 <= limit <= 200:
        return json.dumps({"error": "limit must be between 1 and 200"})

    if offset < 0:
        return json.dumps({"error": "offset must be >= 0"})

    try:
        start, end = _parse_time(start_time), _parse_time(end_time)
    except ValueError:
        return json.dumps({"error": "Invalid ISO 8601 timestamp"})

    if start is not None and end is not None and start > end:
        return json.dumps({"error": "start_time must be <= end_time"})

    if min_score is not None and max_score is not None:
        if min_score > max_score:
            return json.dumps({"error": "min_score must be <= max_score"})

    filters = []

    if anomaly_id is not None:
        filters.append(Anomaly.id == anomaly_id)

    if device is not None:
        filters.append(Anomaly.device == device)

    if start is not None:
        filters.append(Anomaly.timestamp >= start)

    if end is not None:
        filters.append(Anomaly.timestamp <= end)

    if min_score is not None:
        filters.append(Anomaly.score >= min_score)

    if max_score is not None:
        filters.append(Anomaly.score <= max_score)

    with SessionLocal() as session:
        total = session.scalar(
            select(func.count()).select_from(Anomaly).where(*filters)
        )

        anomalies = session.scalars(
            select(Anomaly)
            .where(*filters)
            .order_by(
                Anomaly.detected_at.desc(),
                Anomaly.id.desc(),
            )
            .limit(limit)
            .offset(offset)
        ).all()

        return json.dumps(
            {
                "filters": {
                    "device": device,
                    "start_time": start_time,
                    "end_time": end_time,
                    "min_score": min_score,
                    "max_score": max_score,
                    "anomaly_id": anomaly_id,
                },
                "pagination": {
                    "limit": limit,
                    "offset": offset,
                    "total": total or 0,
                    "has_more": offset + len(anomalies) < (total or 0),
                },
                "data": [_episode(a) for a in anomalies],
            },
            ensure_ascii=False,
        )


@mcp.tool(tags={"read"})
def get_anomaly_context(
    anomaly_id: int, before_minutes: int = 30, after_minutes: int = 5
) -> str:
    """Get an episode, CPU/RAM summaries and up to ten nearest episodes on its device.

    Windows span 1–1440 minutes on each side of the opening measurement.
    Both exclude the opening time. Check count and end_in_future before
    interpreting recovery. No reports or future waits are included.
    """
    if not 1 <= before_minutes <= 1440 or not 1 <= after_minutes <= 1440:
        return json.dumps(
            {"error": "Window lengths must be between 1 and 1440 minutes"}
        )
    with SessionLocal() as db:
        event = db.get(Anomaly, anomaly_id)
        if event is None:
            return json.dumps({"error": "Anomaly not found"})
        at = as_utc(event.timestamp)
        start = at - timedelta(minutes=before_minutes)
        end = at + timedelta(minutes=after_minutes)
        ts = Anomaly.timestamp
        nearby = select(Anomaly).where(
            Anomaly.device == event.device, Anomaly.id != event.id
        )
        # Limit both index scans before merging by absolute time distance.
        earlier = nearby.where(ts >= start, ts < at).order_by(
            ts.desc(), Anomaly.id.desc()
        )
        later = nearby.where(ts.between(at, end)).order_by(ts, Anomaly.id.desc())
        neighbors = [*db.scalars(earlier.limit(10)), *db.scalars(later.limit(10))]
        neighbors.sort(key=lambda row: (abs(as_utc(row.timestamp) - at), -row.id))
        return json.dumps(
            {
                "anomaly": _episode(event),
                "before": _summary(db, event.device, start, at, include_end=False),
                "after": _summary(db, event.device, at, end, include_start=False),
                "nearby": [_episode(row) for row in neighbors[:10]],
            },
            ensure_ascii=False,
        )


@mcp.tool(tags={"read"})
def get_similar_anomalies(
    anomaly_id: int, lookback_days: int = 7, limit: int = 5
) -> str:
    """Find earlier openings on the same device over 1–90 days (limit 1–20).

    Rank by the sum of absolute CPU and RAM differences in percentage points.
    Similar opening loads do not establish a common cause.
    """
    if not 1 <= lookback_days <= 90:
        return json.dumps({"error": "lookback_days must be between 1 and 90"})
    if not 1 <= limit <= 20:
        return json.dumps({"error": "limit must be between 1 and 20"})
    with SessionLocal() as db:
        event = db.get(Anomaly, anomaly_id)
        if event is None:
            return json.dumps({"error": "Anomaly not found"})
        at = as_utc(event.timestamp)
        start = at - timedelta(days=lookback_days)
        history = db.scalar(
            select(Device.history_start).where(Device.name == event.device)
        )
        if history is not None and as_utc(history) <= at:
            start = max(start, as_utc(history))
        cpu = func.abs(Anomaly.cpu - event.cpu)
        ram = func.abs(Anomaly.ram - event.ram)
        matches = db.execute(
            select(Anomaly, cpu, ram)
            .where(
                Anomaly.device == event.device,
                Anomaly.timestamp >= start,
                Anomaly.timestamp < at,
                Anomaly.id != event.id,
            )
            .order_by(cpu + ram, Anomaly.timestamp.desc(), Anomaly.id.desc())
            .limit(limit)
        )
        return json.dumps(
            {
                "anomaly_id": event.id,
                "start_time": _iso(start),
                "end_time": _iso(at),
                "data": [
                    {
                        **_episode(row),
                        "cpu_diff_pp": cpu_diff,
                        "ram_diff_pp": ram_diff,
                        "distance_pp": cpu_diff + ram_diff,
                    }
                    for row, cpu_diff, ram_diff in matches
                ],
            },
            ensure_ascii=False,
        )
