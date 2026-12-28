import logging
import math
import re
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from prometheus_client.core import REGISTRY, GaugeMetricFamily
from sqlalchemy import or_, select, tuple_
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from mona_core.db.metric_history import history
from mona_core.db.session import SessionLocal
from mona_core.db.tables import Anomaly, Device
from mona_core.schemas.metrics import MetricSchema, MetricsOut
from mona_core.security import (
    get_db,
    user_router,
)

router_prometheus = APIRouter()
logger = logging.getLogger(__name__)

OPENING_WINDOW = timedelta(minutes=3)
# Bridge the 15 x 30 s episode merge gap plus one collection tick.
CONFIRMATION_WINDOW = timedelta(minutes=8)
_MEAN = re.compile(r" \(5 min mean (\d+(?:\.\d+)?)%\)$")


def _reason_means(explanation: str) -> dict[str, float]:
    """Keep changing percentages out of labels, including on merged episodes."""
    means = {}
    for detail in explanation.split(" | "):
        match = _MEAN.search(detail)
        if match:
            means[detail[: match.start()]] = float(match[1])
        elif detail:
            means[detail] = math.nan
    return means


class AnomalyCollector:
    def describe(self):
        # The registry calls describe at import time, before any database access.
        yield GaugeMetricFamily(
            "mona_anomaly_active",
            "An anomaly was recently detected or confirmed on this device.",
            labels=["device"],
        )
        yield GaugeMetricFamily(
            "mona_anomaly_reason_mean_percent",
            "Five-minute mean at first detection of each reason, NaN if unavailable.",
            labels=["device", "reason"],
        )
        yield GaugeMetricFamily(
            "mona_anomaly_collection_success",
            "Whether the most recent anomaly database query succeeded.",
        )

    def collect(self):
        active, reasons, success = self.describe()
        now = datetime.now(UTC)
        stmt = (
            select(Anomaly.device, Anomaly.reason)
            .where(
                or_(
                    Anomaly.detected_at.between(now - OPENING_WINDOW, now),
                    Anomaly.last_hit_at.between(now - CONFIRMATION_WINDOW, now),
                )
            )
            .order_by(Anomaly.timestamp.desc(), Anomaly.id.desc())
        )
        try:
            with SessionLocal() as db:
                rows = db.execute(stmt).all()
        except SQLAlchemyError:
            logger.exception("Could not collect anomaly metrics")
            success.add_metric([], 0)
        else:
            success.add_metric([], 1)
            # Visibility windows can overlap. Only describe the latest episode.
            seen = set()
            for device, explanation in rows:
                if device in seen:
                    continue
                seen.add(device)
                active.add_metric([device], 1)
                for reason, mean in _reason_means(explanation).items():
                    reasons.add_metric([device, reason], mean)
        yield active
        yield reasons
        yield success


try:
    REGISTRY.register(AnomalyCollector())
except ValueError:
    pass


@router_prometheus.get("/api/prometheus/targets", tags=["Prometheus"])
def get_prometheus_targets(db: Session = Depends(get_db)):
    stmt = select(Device).where(Device.is_active, Device.ip.is_not(None))
    devices = db.execute(stmt).scalars().all()

    targets = []
    for dev in devices:
        targets.append(
            {
                "targets": [f"{dev.ip}:{dev.port}"],
                "labels": {
                    "job": dev.name,
                    "physical_pc": "true",
                    "device_label": dev.name,
                },
            }
        )
    return targets


@user_router.get("/db-metrics", response_model=MetricsOut)
def get_metrics(
    device: str | None = None,
    hours: int = Query(default=1, le=24 * 7),
    before: datetime | None = None,
    before_id: int | None = None,
    raw_only: bool = False,
    start: datetime | None = None,
    limit: int = Query(default=500, ge=1, le=5000),
    db: Session = Depends(get_db),
) -> MetricsOut:
    since = start if start is not None else datetime.now(UTC) - timedelta(hours=hours)
    points = history(raw_only=raw_only)
    flagged = select(Anomaly.id).where(Anomaly.metric_id == points.id).exists()
    stmt = select(*points, flagged.label("is_anomaly")).where(points.timestamp >= since)
    if device:
        stmt = stmt.where(points.device == device)
    if before_id is not None:
        if before is None:
            raise HTTPException(422, "before_id requires before")
        stmt = stmt.where(
            tuple_(points.timestamp, points.cursor_id) < (before, before_id)
        )
    elif before:
        stmt = stmt.where(points.timestamp < before)
    stmt = stmt.order_by(points.timestamp.desc(), points.cursor_id.desc()).limit(
        limit + 1
    )
    rows = db.execute(stmt).all()

    cursor = rows[limit - 1] if len(rows) > limit else None
    return MetricsOut(
        items=[MetricSchema.model_validate(m) for m in rows[:limit]],
        next_cursor=cursor.timestamp if cursor else None,
        next_cursor_id=cursor.cursor_id if cursor else None,
    )
