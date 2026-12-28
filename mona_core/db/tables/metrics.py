from datetime import UTC, datetime

from sqlalchemy import BigInteger, DateTime, Index, UniqueConstraint, false
from sqlalchemy.orm import Mapped, mapped_column

from mona_core.db.base import Base, int_pk


class Metric(Base):
    __tablename__ = "metrics"

    id: Mapped[int_pk]
    cpu: Mapped[float]
    ram: Mapped[float]
    device: Mapped[str] = mapped_column(default="default", active_history=True)
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), active_history=True
    )

    # Referenced rows already counted in an aggregate.
    archived: Mapped[bool] = mapped_column(server_default=false())

    __table_args__ = (
        Index("idx_metrics_device_timestamp", "device", "timestamp"),
        Index("idx_metrics_timestamp_brin", "timestamp", postgresql_using="brin"),
    )


class MetricAggregate(Base):
    __tablename__ = "metrics_aggregated"

    id: Mapped[int_pk]
    device: Mapped[str]
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    interval_seconds: Mapped[int]
    cpu_avg: Mapped[float]
    cpu_min: Mapped[float]
    cpu_max: Mapped[float]
    ram_avg: Mapped[float]
    ram_min: Mapped[float]
    ram_max: Mapped[float]
    sample_count: Mapped[int] = mapped_column(BigInteger)

    __table_args__ = (
        UniqueConstraint(
            "timestamp", "device", "interval_seconds", name="uq_metrics_interval"
        ),
        Index("idx_aggregated_device_timestamp", "device", "timestamp"),
    )
