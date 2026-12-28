"""Run the database cases only against a disposable PostgreSQL instance."""

import os
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from mona_core.config import Settings
from mona_core.db.base import Base
from mona_core.db.rotation import ROTATION_LOCK, run_rotation
from mona_core.db.tables import Metric, MetricAggregate

TODAY = date(2026, 1, 1)
NOW = datetime(2026, 1, 1, tzinfo=UTC)


def test_rotation_config():
    assert not Settings(
        _env_file=None, metrics_rotation_enabled=False
    ).metrics_rotation_enabled
    for field, value in [
        ("metrics_raw_days", 6),
        ("metrics_5m_days", 30),
        ("metrics_30m_days", 80),
        ("metrics_retention_days", 180),
    ]:
        with pytest.raises(ValueError):
            Settings(_env_file=None, **{field: value})


def test_mixed_history(client, db_session, mock_user_auth):
    for device in ("a", "b"):
        db_session.add(
            MetricAggregate(
                timestamp=NOW,
                device=device,
                interval_seconds=300,
                cpu_avg=30,
                cpu_min=10,
                cpu_max=80,
                ram_avg=40,
                ram_min=20,
                ram_max=60,
                sample_count=3,
            )
        )
    db_session.add(Metric(device="a", timestamp=NOW, cpu=80, ram=60, archived=True))
    db_session.add(
        Metric(device="a", timestamp=NOW + timedelta(minutes=5), cpu=70, ram=80)
    )
    db_session.commit()
    params = {"start": NOW.isoformat(), "limit": 1}
    rows = []
    for _ in range(3):
        page = client.get("/api/v1/db-metrics", params=params).json()
        rows.extend(page["items"])
        params.update(before=page["next_cursor"], before_id=page["next_cursor_id"])
    assert not page["next_cursor"]
    assert rows[0]["id"] and all(r["id"] is None for r in rows[1:])
    assert {r["device"] for r in rows[1:]} == {"a", "b"}
    assert rows[1]["sample_count"] == 3
    selection = {"start": NOW.isoformat(), "end": (NOW + timedelta(days=1)).isoformat()}
    view = client.post(
        "/api/v1/dashboard/view", json={**selection, "devices": ["a"]}
    ).json()
    (point,) = view["metrics"]
    assert (
        point["cpu"],
        point["cpu_min"],
        point["cpu_max"],
        point["sample_count"],
    ) == (40, 10, 80, 4)
    legacy = client.get("/api/v1/dashboard", params={**selection, "device": "a"}).json()
    assert legacy["metrics"][0]["cpu"] == 40
    assert legacy["metrics"][0]["id"] is None


@pytest.fixture
def pg():
    url = os.getenv("MONA_TEST_POSTGRES_URL")
    if not url:
        pytest.skip("Set MONA_TEST_POSTGRES_URL for disposable PostgreSQL")
    from uuid import uuid4

    schema = "rotation_" + uuid4().hex
    engine = create_engine(url, connect_args={"options": "-csearch_path=" + schema})
    with engine.begin() as conn:
        conn.execute(text(f"CREATE SCHEMA {schema}"))
        Base.metadata.create_all(conn)
    try:
        yield engine
    finally:
        with engine.begin() as conn:
            conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        engine.dispose()


def test_daily_rotation(pg):
    cfg = Settings(metrics_rotation_enabled=True)
    day = NOW - timedelta(days=31)
    with pg.begin() as c:
        for i, value in enumerate([10, 20, 90]):
            c.execute(
                Metric.__table__.insert().values(
                    device="a",
                    timestamp=day + timedelta(minutes=i * 3),
                    cpu=value,
                    ram=value,
                )
            )
        c.execute(
            text(
                "INSERT INTO anomalies(metric_id,device,timestamp,detected_at,cpu,ram,reason,score) SELECT id,device,timestamp,timestamp,cpu,ram,'peak',1 FROM metrics WHERE id=3"
            )
        )
        c.execute(
            text(
                "INSERT INTO device_profiles(first_metric_id,training_day) VALUES (1,7)"
            )
        )
        c.execute(
            text("""INSERT INTO detection_states(device,first_metric_id,boundary,metadata_bytes,base,delta,checksum,invalidated,revision)
            VALUES ('a',1,:now,'','','','',false,1)"""),
            {"now": NOW},
        )
    assert (
        run_rotation(pg, Settings(metrics_rotation_enabled=False), TODAY)["status"]
        == "disabled"
    )
    run_rotation(pg, cfg, TODAY - timedelta(days=1))
    with pg.begin() as c:
        assert c.scalar(text("SELECT count(*) FROM metrics")) == 3
    run_rotation(pg, cfg, TODAY)
    run_rotation(pg, cfg, TODAY)
    with pg.begin() as c:
        assert c.scalar(text("SELECT count(*) FROM metrics WHERE archived")) == 2
        assert c.scalar(text("SELECT count(*) FROM metrics_aggregated")) == 2
        c.execute(
            Metric.__table__.insert().values(device="a", timestamp=day, cpu=40, ram=80)
        )
    for days in (0, 60, 150):
        run_rotation(pg, cfg, TODAY + timedelta(days=days))
    with pg.begin() as c:
        item = c.execute(select(MetricAggregate)).one()
        assert (item.cpu_avg, item.cpu_min, item.cpu_max, item.sample_count) == (
            40,
            10,
            90,
            4,
        )
        assert (item.ram_avg, item.interval_seconds) == (50, 3600)
        assert c.scalar(text("SELECT metric_id FROM anomalies")) == 3
        assert c.scalar(text("SELECT first_metric_id FROM device_profiles")) == 1
        assert (
            c.scalar(
                text(
                    "SELECT first_metric_id FROM detection_states WHERE NOT invalidated"
                )
            )
            == 1
        )
    run_rotation(
        pg,
        Settings(metrics_rotation_enabled=True, metrics_retention_days=365),
        TODAY + timedelta(days=335),
    )
    with pg.begin() as c:
        assert not c.scalar(text("SELECT count(*) FROM metrics_aggregated"))
        assert c.scalar(text("SELECT count(*) FROM metrics")) == 2


def test_lock_and_rollback(pg):
    cfg = Settings(metrics_rotation_enabled=True)
    with pg.begin() as c:
        c.execute(
            Metric.__table__.insert().values(
                device="a", timestamp=NOW - timedelta(days=31), cpu=10, ram=20
            )
        )
        c.execute(
            text(
                "ALTER TABLE metrics_aggregated ADD CONSTRAINT reject_insert CHECK (false)"
            )
        )
    with pg.begin() as other:
        other.execute(
            text("SELECT pg_advisory_xact_lock(:key)"), {"key": ROTATION_LOCK}
        )
        assert run_rotation(pg, cfg, TODAY)["status"] == "busy"
    with pytest.raises(IntegrityError):
        run_rotation(pg, cfg, TODAY)
    with pg.begin() as c:
        assert c.scalar(text("SELECT count(*) FROM metrics WHERE NOT archived")) == 1
        c.execute(text("ALTER TABLE metrics_aggregated DROP CONSTRAINT reject_insert"))
    assert run_rotation(pg, cfg, TODAY)["inputs"] == 1
    assert run_rotation(pg, cfg, TODAY)["inputs"] == 0


def test_postgres_api_after_rotation(pg):
    from mona_core.routers.dashboard import DashboardSelection, dashboard_view
    from mona_core.routers.monitoring import get_metrics

    day = NOW - timedelta(days=181)
    with pg.begin() as c:
        for i in range(6):
            c.execute(
                Metric.__table__.insert().values(
                    device=str(i), timestamp=day, cpu=10, ram=40
                )
            )
        c.execute(
            Metric.__table__.insert().values(
                device="0", timestamp=day + timedelta(seconds=30), cpu=80, ram=20
            )
        )
        c.execute(
            text(
                "INSERT INTO anomalies(metric_id,device,timestamp,detected_at,cpu,ram,reason,score) SELECT id,device,timestamp,timestamp,cpu,ram,'peak',1 FROM metrics WHERE id=7"
            )
        )
    run_rotation(pg, Settings(metrics_rotation_enabled=True), TODAY)
    with Session(pg) as db:
        view = dashboard_view(
            DashboardSelection(
                devices=list("012345"), start=day, end=day + timedelta(days=1)
            ),
            db,
        )
        (point,) = view["overview"]
        assert point["cpu"]["peak"] == 80
        assert point["cpu"]["sample_count"] == 7
        assert point["cpu"]["mean"] == pytest.approx(140 / 7)
        assert view["anomalies"][0].timestamp == day + timedelta(seconds=30)
        raw = get_metrics(device="0", start=day, limit=100, raw_only=True, db=db)
        assert [(p.id, p.is_anomaly) for p in raw.items] == [(7, True)]
        archived = get_metrics(device="0", start=day, limit=100, db=db)
        assert [(p.id, p.sample_count, p.cpu) for p in archived.items] == [
            (None, 2, 45)
        ]


def test_checkpoint_survives_rotation(pg, monkeypatch):
    from mona_core.db.tables import DetectionState
    from mona_core.detectors import ml

    cfg = Settings(metrics_rotation_enabled=True)
    with pg.begin() as c:
        c.execute(
            text("""INSERT INTO metrics(device,timestamp,cpu,ram)
            SELECT 'a', CAST(:start AS timestamptz)+i*interval '30 seconds',20,30
            FROM generate_series(0,299) i"""),
            {"start": NOW - timedelta(days=31)},
        )
        c.execute(
            Metric.__table__.insert().values(device="a", timestamp=NOW, cpu=30, ram=30)
        )
    with Session(pg) as db:
        ml._detect_chunk(db, ["a"], NOW.timestamp() - 60)
        state = db.get(DetectionState, "a")
        assert db.scalar(text("SELECT profile IS NOT NULL FROM device_profiles"))
        origin = state.first_metric_id
        revision = state.revision
    assert run_rotation(pg, cfg, TODAY)["inputs"] == 300
    with Session(pg) as db:
        state = db.get(DetectionState, "a")
        assert (
            state.first_metric_id == origin
            and state.revision == revision
            and not state.invalidated
        )
        assert db.get(Metric, origin).archived
        monkeypatch.setattr(
            ml, "fit_profile", lambda *_: pytest.fail("unexpected retraining")
        )
        db.add(
            Metric(device="a", timestamp=NOW + timedelta(seconds=30), cpu=30, ram=30)
        )
        db.commit()
        assert ml._detect_chunk(db, ["a"], NOW.timestamp() - 60)["devices_checked"] == 1
        assert db.get(DetectionState, "a").revision == revision + 1


def test_wait_for_detector(pg):
    with pg.begin() as c:
        c.execute(
            text(
                "INSERT INTO devices(name, ip, is_active) VALUES ('a', 'localhost', true)"
            )
        )
        c.execute(
            Metric.__table__.insert().values(
                device="a", timestamp=NOW - timedelta(days=60), cpu=20, ram=30
            )
        )
    assert (
        run_rotation(pg, Settings(metrics_rotation_enabled=True), TODAY)["inputs"] == 0
    )
    with pg.begin() as c:
        assert c.scalar(text("SELECT count(*) FROM metrics WHERE NOT archived")) == 1
