from datetime import UTC, datetime

from sqlalchemy import JSON, DateTime, LargeBinary
from sqlalchemy.orm import Mapped, mapped_column

from mona_core.db.base import Base, int_pk


class TrainedModel(Base):
    __tablename__ = "trained_models"

    id: Mapped[int_pk]
    model_data: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    trained_devices: Mapped[list[str]] = mapped_column(JSON, default=list)
    trained_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )
    trained_by: Mapped[str] = mapped_column(default="user")
    points_count: Mapped[int]
    period_from: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )
    period_to: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )
    note: Mapped[str] = mapped_column(nullable=True)
    is_active: Mapped[bool]
