from datetime import UTC, datetime

from sqlalchemy import DateTime, ForeignKey, Index, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from mona_core.db.base import Base, int_pk


class Anomaly(Base):
    __tablename__ = "anomalies"

    id: Mapped[int_pk]
    metric_id: Mapped[int] = mapped_column(ForeignKey("metrics.id", ondelete="CASCADE"))
    cpu: Mapped[float]
    ram: Mapped[float]
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )
    last_hit_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reason: Mapped[str]
    score: Mapped[float]
    device: Mapped[str]
    detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )

    __table_args__ = (
        Index("idx_anomalies_device_timestamp", "device", "timestamp"),
        Index("idx_anomalies_detected_at", "detected_at"),
        Index("idx_anomalies_last_hit_at", "last_hit_at"),
        UniqueConstraint("metric_id", name="uq_anomalies_metric_id"),
    )
