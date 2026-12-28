from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime
from sqlalchemy.orm import Mapped, mapped_column

from mona_core.db.base import Base, int_pk


class Device(Base):
    __tablename__ = "devices"

    id: Mapped[int_pk]
    ip: Mapped[str]
    port: Mapped[int] = mapped_column(
        CheckConstraint("port >= 1 AND port <= 65535", name="check_device_port_range"),
        default=9100,
        server_default="9100",
        nullable=False,
    )
    name: Mapped[str] = mapped_column(unique=True)
    is_active: Mapped[bool] = mapped_column(default=True)
    history_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
