from datetime import UTC, datetime
from typing import Literal

import bcrypt
from sqlalchemy import DateTime, false
from sqlalchemy.orm import Mapped, mapped_column

from mona_core.db.base import Base, int_pk


class Users(Base):
    __tablename__ = "users"

    id: Mapped[int_pk]
    username: Mapped[str] = mapped_column(unique=True)
    password_hash: Mapped[str]
    role: Mapped[Literal["user", "admin"]] = mapped_column(default="user")

    def set_password(self, password: str):
        salt = bcrypt.gensalt()
        self.password_hash = bcrypt.hashpw(password.encode("utf-8"), salt).decode(
            "utf-8"
        )

    def check_password(self, password: str) -> bool:
        return bcrypt.checkpw(
            password.encode("utf-8"), self.password_hash.encode("utf-8")
        )


class ApiKey(Base):
    __tablename__ = "api_keys"

    id: Mapped[int_pk]
    key_hash: Mapped[str]
    name: Mapped[str]
    write_access: Mapped[bool] = mapped_column(default=False, server_default=false())
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    @property
    def status(self) -> Literal["active", "expired", "revoked"]:
        if self.revoked_at is not None:
            return "revoked"
        if self.expires_at is not None:
            expires = self.expires_at
            if expires.tzinfo is None:  # SQLite stores UTC without an offset.
                expires = expires.replace(tzinfo=UTC)
            if expires <= datetime.now(UTC):
                return "expired"
        return "active"
