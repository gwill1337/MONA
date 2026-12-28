from sqlalchemy import func, literal, null, select

from mona_core.db.tables import Metric, MetricAggregate


def history(*, raw_only: bool = False):
    raw = select(
        Metric.id,
        Metric.id.label("cursor_id"),
        Metric.device,
        Metric.timestamp,
        Metric.cpu,
        Metric.ram,
        Metric.cpu.label("cpu_min"),
        Metric.cpu.label("cpu_max"),
        Metric.ram.label("ram_min"),
        Metric.ram.label("ram_max"),
        literal(1).label("sample_count"),
        literal(0).label("interval_seconds"),
    )
    if raw_only:
        return raw.subquery().c

    # Negative cursors distinguish aggregates from raw samples at the same time.
    archive = select(
        null().label("id"),
        -MetricAggregate.id,
        MetricAggregate.device,
        MetricAggregate.timestamp,
        MetricAggregate.cpu_avg,
        MetricAggregate.ram_avg,
        MetricAggregate.cpu_min,
        MetricAggregate.cpu_max,
        MetricAggregate.ram_min,
        MetricAggregate.ram_max,
        MetricAggregate.sample_count,
        MetricAggregate.interval_seconds,
    )
    return raw.where(~Metric.archived).union_all(archive).subquery().c


def weighted_mean(rows, field: str):
    return func.sum(rows[field] * rows.sample_count) / func.sum(rows.sample_count)
