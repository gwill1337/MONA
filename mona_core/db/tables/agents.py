from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import JSON, DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.mutable import MutableDict
from sqlalchemy.orm import Mapped, mapped_column

from mona_core.db.base import Base, int_pk


class Agent(Base):
    __tablename__ = "agents"

    @property
    def has_api_key(self) -> bool:
        return bool(self.settings.get("encrypted_api_key"))

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    name: Mapped[str]
    provider: Mapped[str]
    model: Mapped[str | None]
    prompt: Mapped[str] = mapped_column(default="")
    settings: Mapped[dict[str, object]] = mapped_column(
        MutableDict.as_mutable(JSON().with_variant(JSONB(), "postgresql")), default=dict
    )
    enabled: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )


class AgentAnalysis(Base):
    __tablename__ = "agent_analyses"

    id: Mapped[int_pk]
    anomaly_id: Mapped[int] = mapped_column(
        ForeignKey("anomalies.id", ondelete="CASCADE")
    )
    # Reports keep the agent identity after deletion.
    agent_id: Mapped[UUID]
    agent_name: Mapped[str]
    provider: Mapped[str]
    model: Mapped[str | None]
    response: Mapped[str]
    duration_ms: Mapped[int | None]
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )

    __table_args__ = (
        UniqueConstraint("anomaly_id", "agent_id", name="uq_agent_analysis_episode"),
    )
