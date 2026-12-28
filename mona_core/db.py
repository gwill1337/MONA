from collections.abc import Collection
from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4

import bcrypt
from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    LargeBinary,
    String,
    UniqueConstraint,
    column,
    create_engine,
    delete,
    event,
    false,
    func,
    inspect,
    select,
    update,
    values,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.mutable import MutableDict
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from mona_core.config import settings

DATABASE = settings.postgres_url

engine = create_engine(DATABASE)
SessionLocal = sessionmaker(bind=engine)

int_pk = Annotated[int, mapped_column(primary_key=True)]


class Base(DeclarativeBase):
    pass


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


class DeviceProfile(Base):
    """One auto profile per device history. A null profile records a sparse week."""

    __tablename__ = "device_profiles"
    first_metric_id: Mapped[int] = mapped_column(
        ForeignKey("metrics.id", ondelete="CASCADE"), primary_key=True
    )
    training_day: Mapped[int]
    profile: Mapped[bytes | None] = mapped_column(LargeBinary)


class DetectionState(Base):
    """One restartable cursor per device history, independent of model storage."""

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


def lock_histories(db: Session, devices: Collection[str]) -> None:
    """Order locks consistently, including devices without a checkpoint yet."""
    if not devices or db.get_bind().dialect.name != "postgresql":
        return
    requested = (
        values(column("device", String))
        .data([(d,) for d in sorted(set(devices))])
        .cte("locks")
    )
    db.execute(
        select(
            func.pg_advisory_xact_lock(418, func.hashtext(requested.c.device))
        ).order_by(requested.c.device)
    ).all()


@event.listens_for(SessionLocal, "before_flush")
def invalidate_histories(db: Session, _context, _instances) -> None:
    """Invalidate once per affected history in the metric write transaction."""
    earliest: dict[str, datetime] = {}

    def mark(device: str, at: datetime) -> None:
        at = at.replace(tzinfo=UTC) if at.tzinfo is None else at.astimezone(UTC)
        earliest[device] = min(earliest.get(device, at), at)

    registrations = {row.name: row for row in db.new if isinstance(row, Device)}
    moved = []
    for row in db.new:
        if isinstance(row, Metric):
            if row.timestamp is None:
                row.timestamp = datetime.now(UTC)
            mark(row.device if row.device is not None else "default", row.timestamp)
    for row in db.dirty.union(db.deleted):
        if not isinstance(row, Metric) or (
            row not in db.deleted and not db.is_modified(row)
        ):
            continue
        # A moved reading can affect two devices or both sides of the cursor.
        attrs = inspect(row).attrs
        old_device = attrs.device.history.deleted
        old_time = attrs.timestamp.history.deleted
        if old_device:
            moved.append(row.id)
        mark(
            old_device[0] if old_device else row.device,
            old_time[0] if old_time else row.timestamp,
        )
        if row not in db.deleted:
            mark(row.device, row.timestamp)
    if not earliest and not registrations:
        return

    lock_histories(db, earliest.keys() | registrations.keys())
    if registrations:
        # Preserve old telemetry for display. Re-registering a name must
        # not attach the previous machine's checkpoint or learned profile.
        names = (
            values(column("name", String))
            .data([(name,) for name in registrations])
            .cte("registrations")
        )
        reused = db.scalars(
            select(names.c.name).where(
                select(Metric.id).where(Metric.device == names.c.name).exists()
                | select(MetricAggregate.id)
                .where(MetricAggregate.device == names.c.name)
                .exists()
                | select(DetectionState.device)
                .where(DetectionState.device == names.c.name)
                .exists()
            )
        ).all()
        if reused:
            db.execute(delete(DetectionState).where(DetectionState.device.in_(reused)))
            for name in reused:
                registrations[name].history_start = datetime.now(UTC)
    if moved:
        db.execute(
            delete(DeviceProfile).where(DeviceProfile.first_metric_id.in_(moved))
        )
    # A collection cycle shares one timestamp. Start with UPDATE so SQLite's
    # legacy driver opens a transaction even before the first metric INSERT.
    groups: dict[datetime, list[str]] = {}
    for device, at in earliest.items():
        groups.setdefault(at, []).append(device)
    for at, devices in groups.items():
        db.execute(
            update(DetectionState)
            .where(
                DetectionState.device.in_(devices),
                DetectionState.boundary >= at,
                DetectionState.invalidated.is_(False),
            )
            .values(invalidated=True, revision=DetectionState.revision + 1)
            .execution_options(synchronize_session="fetch")
        )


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


class AgentAnalysis(Base):
    __tablename__ = "agent_analyses"

    id: Mapped[int_pk]
    anomaly_id: Mapped[int] = mapped_column(
        ForeignKey("anomalies.id", ondelete="CASCADE")
    )
    # Keep the original identity and label even if the agent is deleted.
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
