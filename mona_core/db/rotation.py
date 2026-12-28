import logging
from datetime import UTC, date, datetime, timedelta
from time import monotonic

from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from mona_core.celery_conf import app
from mona_core.config import Settings, settings
from mona_core.db.locks import lock_histories
from mona_core.db.session import engine

logger = logging.getLogger(__name__)
ROTATION_LOCK = 727275

# Late samples make a previously rotated day eligible again.
_DAYS = text("""
    SELECT DISTINCT timestamp::date AS day FROM metrics
    WHERE NOT archived AND timestamp < CAST(:today AS date) - :raw
    UNION
    SELECT DISTINCT timestamp::date FROM metrics_aggregated
    WHERE (interval_seconds = 300 AND timestamp < CAST(:today AS date) - :five)
       OR (interval_seconds = 1800 AND timestamp < CAST(:today AS date) - :half)
       OR (:keep > 0 AND timestamp < CAST(:today AS date) - :keep)
    ORDER BY day
""")

# Keep referenced rows and defer samples ahead of the detector checkpoint.
_MOVE = text("""
    WITH picked AS MATERIALIZED (
        SELECT m.id, m.timestamp, m.device, m.cpu, m.ram,
               (a.metric_id IS NOT NULL OR p.first_metric_id IS NOT NULL OR
                EXISTS (SELECT FROM detection_states WHERE first_metric_id=m.id)) AS protected
        FROM metrics m
        LEFT JOIN anomalies a ON a.metric_id=m.id
        LEFT JOIN device_profiles p ON p.first_metric_id=m.id
        LEFT JOIN detection_states s ON s.device=m.device
        LEFT JOIN devices d ON d.name=m.device
        WHERE m.timestamp >= :day AND m.timestamp < :end AND NOT m.archived
          AND (m.timestamp < d.history_start
               OR (s.device IS NULL AND d.is_active IS NOT TRUE)
               OR (NOT s.invalidated AND m.timestamp < s.boundary))
        FOR UPDATE OF m
    ), anchors AS (
        UPDATE metrics m SET archived=true FROM picked p
        WHERE m.id=p.id AND p.protected
    ), removed AS (
        DELETE FROM metrics m USING picked p WHERE m.id=p.id AND NOT p.protected
    ), previous AS (
        DELETE FROM metrics_aggregated
        WHERE timestamp >= :day AND timestamp < :end
          AND (:expire OR interval_seconds < :step)
        RETURNING *
    ), inputs AS (
        SELECT timestamp, device, cpu AS ca, cpu AS cl, cpu AS ch,
               ram AS ra, ram AS rl, ram AS rh, 1 AS n FROM picked
        UNION ALL
        SELECT timestamp, device, cpu_avg, cpu_min, cpu_max,
               ram_avg, ram_min, ram_max, sample_count FROM previous
    ), written AS (
        INSERT INTO metrics_aggregated AS old
            (timestamp,device,interval_seconds,cpu_avg,cpu_min,cpu_max,ram_avg,ram_min,ram_max,sample_count)
        SELECT date_bin(make_interval(secs => :step), timestamp, CAST(:day AS timestamptz)),
               device, :step, sum(ca*n)/sum(n), min(cl), max(ch),
               sum(ra*n)/sum(n), min(rl), max(rh), sum(n)
        FROM inputs WHERE NOT :expire GROUP BY 1,2
        ON CONFLICT (timestamp,device,interval_seconds) DO UPDATE SET
            cpu_avg=(old.cpu_avg*old.sample_count + excluded.cpu_avg*excluded.sample_count)
                    /(old.sample_count+excluded.sample_count),
            ram_avg=(old.ram_avg*old.sample_count + excluded.ram_avg*excluded.sample_count)
                    /(old.sample_count+excluded.sample_count),
            cpu_min=least(old.cpu_min,excluded.cpu_min),
            ram_min=least(old.ram_min,excluded.ram_min),
            cpu_max=greatest(old.cpu_max,excluded.cpu_max),
            ram_max=greatest(old.ram_max,excluded.ram_max),
            sample_count=old.sample_count+excluded.sample_count
        RETURNING 1
    )
    SELECT (SELECT count(*) FROM inputs), (SELECT count(*) FROM written)
""")


def run_rotation(bind: Engine, config: Settings, today: date) -> dict:
    if not config.metrics_rotation_enabled:
        return {"status": "disabled"}
    started = monotonic()
    total = written = 0
    with bind.connect().execution_options(isolation_level="REPEATABLE READ") as conn:
        if not conn.scalar(
            text("SELECT pg_try_advisory_lock(:key)"), {"key": ROTATION_LOCK}
        ):
            return {"status": "busy"}
        try:
            conn.execute(text("SET LOCAL TIME ZONE 'UTC'"))
            days = conn.scalars(
                _DAYS,
                dict(
                    today=today,
                    raw=config.metrics_raw_days,
                    five=config.metrics_5m_days,
                    half=config.metrics_30m_days,
                    keep=config.metrics_retention_days,
                ),
            ).all()
            conn.commit()
            for day in days:
                start = monotonic()
                with Session(bind=conn) as db, db.begin():
                    count, saved = _rotate_day(db, config, today, day)
                total += count
                written += saved
                logger.info(
                    "Rotated %s: %d inputs, %d buckets in %.3fs",
                    day,
                    count,
                    saved,
                    monotonic() - start,
                )
        finally:
            conn.rollback()
            conn.execute(
                text("SELECT pg_advisory_unlock(:key)"), {"key": ROTATION_LOCK}
            )
    logger.info("Metric rotation completed in %.3fs", monotonic() - started)
    return {"status": "ok", "inputs": total, "buckets": written}


def _rotate_day(
    db: Session, config: Settings, today: date, day: date
) -> tuple[int, int]:
    age = (today - day).days
    step = (
        3600
        if age > config.metrics_30m_days
        else 1800
        if age > config.metrics_5m_days
        else 300
    )
    params = dict(day=day, end=day + timedelta(days=1))
    db.execute(text("SET LOCAL TIME ZONE 'UTC'"))
    devices = db.scalars(
        text("""
        SELECT DISTINCT device FROM metrics
        WHERE timestamp >= :day AND timestamp < :end AND NOT archived
    """),
        params,
    ).all()
    lock_histories(db, devices)
    # Increasing the retention windows cannot restore finer resolution.
    existing = db.scalar(
        text("""
        SELECT max(interval_seconds) FROM metrics_aggregated
        WHERE timestamp >= :day AND timestamp < :end
    """),
        params,
    )
    result = db.execute(
        _MOVE,
        dict(
            **params,
            step=max(step, existing or 0),
            expire=0 < config.metrics_retention_days < age,
        ),
    ).one()
    return result[0], result[1]


@app.task(name="tasks.rotate_metrics")
def rotate_metrics():
    return run_rotation(engine, settings, datetime.now(UTC).date())
