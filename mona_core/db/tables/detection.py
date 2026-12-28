from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, LargeBinary
from sqlalchemy.orm import Mapped, mapped_column

from mona_core.db.base import Base


class DeviceProfile(Base):
    """One auto profile per device history. A null profile records a sparse week."""

    __tablename__ = "device_profiles"
    first_metric_id: Mapped[int] = mapped_column(
        ForeignKey("metrics.id", ondelete="CASCADE"), primary_key=True
    )
    training_day: Mapped[int]
    profile: Mapped[bytes | None] = mapped_column(LargeBinary)


class DetectionState(Base):
    __tablename__ = "detection_states"
    device: Mapped[str] = mapped_column(primary_key=True)
    first_metric_id: Mapped[int | None] = mapped_column(
        ForeignKey("metrics.id", ondelete="SET NULL"), index=True
    )
    boundary: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    metadata_bytes: Mapped[bytes] = mapped_column(LargeBinary)
    base: Mapped[bytes] = mapped_column(LargeBinary)
    delta: Mapped[bytes] = mapped_column(LargeBinary)
    checksum: Mapped[bytes] = mapped_column(LargeBinary)
    invalidated: Mapped[bool] = mapped_column(default=False)
    revision: Mapped[int] = mapped_column()
    __mapper_args__ = {"version_id_col": revision}
