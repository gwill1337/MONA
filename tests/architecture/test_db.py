from sqlalchemy import event
from sqlalchemy.orm import configure_mappers

from mona_core.db import tables
from mona_core.db.base import Base
from mona_core.db.events import invalidate_histories
from mona_core.db.session import SessionLocal


def test_all_models_share_alembic_metadata():
    configure_mappers()
    exported = {getattr(tables, name) for name in tables.__all__}
    assert exported == {mapper.class_ for mapper in Base.registry.mappers}
    assert {model.__table__ for model in exported} == set(Base.metadata.sorted_tables)
    assert set(Base.metadata.tables) == {
        "agent_analyses",
        "agents",
        "anomalies",
        "api_keys",
        "detection_states",
        "device_profiles",
        "devices",
        "metrics",
        "metrics_aggregated",
        "trained_models",
        "users",
    }


def test_application_sessions_invalidate_histories():
    assert event.contains(SessionLocal, "before_flush", invalidate_histories)
