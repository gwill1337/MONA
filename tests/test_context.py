"""Hybrid restart, ownership, recurrence and episode contracts."""

import runpy
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect

from mona_core.db import Anomaly, DetectionState, Metric, TrainedModel
from mona_core.detectors.anomaly_core import TICK, as_utc
from mona_core.detectors.boosting import DAY, Profile, dump_model
from mona_core.detectors.context import Context
from mona_core.detectors.context_store import Snapshot, restore, save
from mona_core.detectors.detection import advance
from mona_core.detectors.ml import _detect_chunk

START = datetime(2025, 1, 1, tzinfo=UTC)


def sample(i, cpu=30, ram=30):
    return Metric(
        device="a", timestamp=START + timedelta(seconds=TICK * i), cpu=cpu, ram=ram
    )


def run(db, slot):
    return _detect_chunk(db, ["a"], START.timestamp() + (slot - 10) * TICK)[
        "anomalies_found"
    ]


def test_restart_recurrence_and_outage():
    n = 10 * DAY
    x = np.full((n, 2), 30.0)
    v = np.ones(n, bool)
    v[2 * DAY : 4 * DAY] = False
    x[~v] = 0
    for d in (0, 1, 4, 5, 6, 7, 8, 9):
        a = d * DAY + 110
        x[a : a + (160 if d == 9 else 50), 0] = 93.0
    x[:, 1] = np.where(v, 91.0, 0.0)
    x[-50:, 1] = 99.0
    expected = advance(Context(), x, v, 0, None, None)[0]
    assert expected[132, 0] or expected[133, 0]
    assert not expected[DAY + 110 : DAY + 160, 0].any()
    assert expected[-DAY:, 0].any() and expected[-20:, 1].all()
    row = DetectionState(first_metric_id=1, device="a")
    model = Context()
    for end in sorted(
        {n, *range(1, n, 713), DAY + 133, DAY + 165, DAY + 166, DAY + 171, n - 21}
    ):
        a = model.state.tick
        hits = advance(model, x[a:end], v[a:end], 0, None, None)[0]
        np.testing.assert_array_equal(hits, expected[a:end])
        snap = Snapshot(
            device="a",
            first_id=1,
            origin=0.0,
            cadence=TICK,
            source_id=end,
            profile="initial",
            switch=None,
            state=model.state,
        )
        save(row, snap, model, end - a)
        _, model = restore(row, 0.0)
    with pytest.raises(ValueError):
        restore(row, 30.0)
    row.base = row.base[:-1]
    with pytest.raises(ValueError):
        restore(row, 0.0)


def test_high_background_ram_and_critical_reason(db_session):
    db = db_session
    db.add_all([sample(i, ram=96) for i in range(600)])
    db.commit()
    assert run(db, 599) == 0
    db.add_all([sample(i, ram=100) for i in range(600, 609)])
    db.commit()
    assert run(db, 608) == 1
    event = db.query(Anomaly).one()
    assert event.reason.startswith("MONA Hybrid · RAM pressure above high baseline")
    assert "Trend" not in event.reason
    assert as_utc(event.timestamp) == sample(604).timestamp
    assert event.score == 0.98
    assert as_utc(event.last_hit_at) == sample(608).timestamp


def test_atomic_cursor_and_cross_channel_extension(db_session, monkeypatch):
    db = db_session
    db.add_all([sample(i, 100 if i >= 300 else 30) for i in range(325)])
    db.commit()

    def abort():
        db.flush()
        assert db.query(Anomaly).count() == db.query(DetectionState).count() == 1
        raise RuntimeError("interrupted")

    with monkeypatch.context() as m:
        m.setattr(db, "commit", abort)
        with pytest.raises(RuntimeError, match="interrupted"):
            run(db, 324)
        db.rollback()
    assert db.query(Anomaly).count() == db.query(DetectionState).count() == 0
    assert run(db, 324) == 1
    assert run(db, 324) == 0
    state = db.query(DetectionState).one()
    assert state.revision == 1
    opening = db.query(Anomaly).one()
    assert (
        opening.metric_id
        == db.query(Metric).filter_by(timestamp=sample(320).timestamp).one().id
    )
    assert opening.score == 1 and as_utc(opening.timestamp) == sample(320).timestamp
    db.add_all([sample(i, 100, 98) for i in range(325, 336)])
    db.commit()
    assert run(db, 335) == 0
    assert state.revision == 2 and len(state.delta) > 0
    assert as_utc(opening.last_hit_at) == sample(335).timestamp
    assert (
        opening.reason.count("MONA Hybrid") == opening.reason.count("MONA Trend") == 1
    )
    state.checksum = b"broken"
    db.commit()
    assert run(db, 335) == 0
    assert restore(state, START.timestamp())[1].state.tick == 336
    assert db.query(Anomaly).count() == 1


def test_checkpoint_migration_uses_no_triggers():
    migration = runpy.run_path(
        str(
            Path(__file__).resolve().parents[1]
            / "alembic/versions/ab821e3ad420_detection_states.py"
        )
    )
    with (
        create_engine("sqlite://").begin() as conn,
        Operations.context(MigrationContext.configure(conn)),
    ):
        sql = conn.exec_driver_sql
        sql("PRAGMA foreign_keys=ON")
        sql(
            "CREATE TABLE metrics (id INTEGER PRIMARY KEY, device TEXT, timestamp DATETIME)"
        )
        sql("INSERT INTO metrics VALUES (1,'a','2025-01-01')")
        migration["upgrade"]()

        assert not sql("SELECT name FROM sqlite_master WHERE type='trigger'").all()
        sql(
            "INSERT INTO detection_states VALUES (1,'a','2025-01-03',X'00',X'00',X'00',X'00',1,0)"
        )
        sql("DELETE FROM metrics WHERE id=1")
        assert sql("SELECT COUNT(*) FROM detection_states").scalar() == 0
        migration["downgrade"]()
        assert not inspect(conn).has_table("detection_states")


def test_manual_switch_keeps_cursor_and_open_episode(db_session):
    db = db_session
    db.add_all([sample(i, 98 if i >= 130 else 30) for i in range(155)])
    db.commit()
    assert run(db, 154) == 1
    original = db.query(Anomaly).one()
    opened = original.timestamp
    trees = np.zeros((2, 32, 7, 5))
    profile = Profile(trees, np.zeros((2, DAY), bool), START.timestamp())
    record = TrainedModel(
        trained_devices=["a"],
        model_data=dump_model({"a": profile}),
        trained_at=sample(155).timestamp,
        points_count=155,
        is_active=True,
    )
    db.add_all([sample(i, 98) for i in range(155, 160)])
    db.commit()
    result = _detect_chunk(db, ["a"], sample(150).timestamp.timestamp(), record)
    assert result["mode"] == "user_model" and result["anomalies_found"] == 0
    assert original.timestamp == opened
    assert "MONA Adaptive GB" in original.reason and "MONA Shape" in original.reason
    snap, _ = restore(db.query(DetectionState).one(), START.timestamp())
    assert snap.state.tick == 160 and snap.switch == sample(155).timestamp.timestamp()


def test_long_outage_preserves_fill_without_synthesizing_hits():
    model = Context()
    x = np.zeros((4000, 2))
    x[0] = [47, 67]
    v = np.zeros(4000, bool)
    v[0] = True
    assert not advance(model, x, v, 0, None, None)[0].any()
    hits, _, windows, *_ = advance(
        model, np.array([[90.0, 99.0]]), np.ones(1, bool), 0, None, None
    )
    assert not hits.any()
    np.testing.assert_array_equal(windows[0, -2], x[0])


def test_late_metric_rollback_and_replay(db_session):
    db = db_session
    db.add_all(sample(i) for i in range(100) if i != 70)
    db.commit()
    assert run(db, 99) == 0
    state = db.query(DetectionState).one()
    db.add(sample(100))
    db.commit()
    assert not state.invalidated and state.revision == 1
    db.add(sample(70, 92))
    db.flush()
    assert state.invalidated and state.revision == 2
    db.rollback()
    assert not state.invalidated and state.revision == 1
    db.add_all([sample(70, 92), sample(101)])
    db.commit()
    assert state.invalidated and state.revision == 2
    assert run(db, 101) == 0
    assert not state.invalidated
    model = restore(state, START.timestamp())[1]
    assert model.state.tick == 102 and model.v[70] and model.x[70, 0] == 92


def test_metric_changes_invalidate_old_and_new_histories(db_session):
    db = db_session
    for name in ("a", "b", "c"):
        for i in range(5):
            row = sample(i)
            row.device = name
            db.add(row)
    db.commit()
    _detect_chunk(db, ["a", "b", "c"], START.timestamp())

    def invalid():
        return {r.device for r in db.query(DetectionState) if r.invalidated}

    row = db.query(Metric).filter_by(device="a", timestamp=sample(2).timestamp).one()
    row.cpu = 55
    db.commit()
    assert invalid() == {"a"}
    run(db, 4)
    row.device = "b"
    row.timestamp = sample(3).timestamp
    db.commit()
    assert invalid() == {"a", "b"}
    _detect_chunk(db, ["a", "b", "c"], START.timestamp())
    db.delete(row)
    db.commit()
    assert invalid() == {"b"}
