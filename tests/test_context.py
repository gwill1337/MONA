"""Hybrid restart, ownership, recurrence and episode contracts."""

import runpy
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect

from mona_core.db.tables import Anomaly, DetectionState, Metric, TrainedModel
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


def test_invalid_percentages_are_missing_not_filled_measurements(db_session):
    db = db_session
    db.add_all(sample(i, 0 if i < 60 else 93) for i in range(85) if i not in (5, 7))
    db.add_all([sample(5, -0.2), sample(7, ram=100.01)])
    db.commit()
    assert run(db, 84) == 1
    _, model = restore(db.query(DetectionState).one(), START.timestamp())
    assert not model.v[5] and not model.v[7]
    assert model.v[6] and model.x[6, 0] == 0


def test_device_failure_does_not_advance_its_cursor_or_lose_other_hits(
    db_session, monkeypatch
):
    from mona_core.detectors import ml

    db = db_session
    for name in ("a", "b"):
        for i in range(100):
            row = sample(i)
            row.device = name
            db.add(row)
    db.commit()
    # Establish valid checkpoints so the failure occurs inside a shared batch.
    _detect_chunk(db, ["a", "b"], sample(89).timestamp.timestamp())
    for name in ("a", "b"):
        for i in range(100, 125):
            row = sample(i, 100)
            row.device = name
            db.add(row)
    db.commit()
    original = ml._advance_history

    def fail_after_update(db, history, *args):
        result = original(db, history, *args)
        if history.device == "b":
            raise ValueError("bad history")
        return result

    with monkeypatch.context() as m:
        m.setattr(ml, "_advance_history", fail_after_update)
        result = _detect_chunk(db, ["a", "b"], sample(114).timestamp.timestamp())
    assert result["status"] == "partial"
    assert result["failed_devices"] == ["b"]
    assert db.query(Anomaly).one().device == "a"
    assert restore(db.get(DetectionState, "a"), START.timestamp())[1].state.tick == 125
    assert restore(db.get(DetectionState, "b"), START.timestamp())[1].state.tick == 100
    assert (
        _detect_chunk(db, ["a", "b"], sample(114).timestamp.timestamp())[
            "anomalies_found"
        ]
        == 1
    )
    assert db.query(Anomaly).count() == 2


@pytest.mark.parametrize("same_batch", [True, False])
def test_late_replay_opens_only_on_new_evidence(db_session, same_batch):
    db = db_session
    db.add_all(sample(i, ram=96 if i < 600 else 100) for i in range(605) if i != 602)
    db.commit()
    assert run(db, 604) == 0
    db.add(sample(602, ram=100))
    db.commit()
    if not same_batch:
        assert run(db, 604) == 0
    db.add_all(sample(i, ram=100) for i in range(605, 610))
    db.commit()
    assert run(db, 609) == 1
    assert as_utc(db.query(Anomaly).one().timestamp) == sample(605).timestamp
    db.add(sample(300, ram=94))
    db.add(sample(610, ram=100))
    db.commit()
    assert run(db, 610) == 0
    assert as_utc(db.query(Anomaly).one().last_hit_at) == sample(610).timestamp


@pytest.mark.parametrize("change", ["prepend", "delete", "move"])
def test_change_first_metric_keeps_publication_boundary(db_session, change):
    db = db_session
    db.connection().exec_driver_sql("PRAGMA foreign_keys=ON")
    db.add_all(sample(i, ram=96 if i < 600 else 100) for i in range(605) if i != 602)
    db.commit()
    assert run(db, 604) == 0
    first = db.query(Metric).order_by(Metric.timestamp).first()
    if change == "prepend":
        db.add(sample(-1, ram=96))
    elif change == "delete":
        db.delete(first)
    else:
        first.device = "second"
    db.add(sample(602, ram=100))
    db.commit()
    assert run(db, 604) == 0
    state = db.query(DetectionState).filter_by(device="a").one()
    assert (
        state.first_metric_id
        == db.query(Metric).filter_by(device="a").order_by(Metric.timestamp).first().id
    )
    db.add(sample(605, ram=100))
    db.commit()
    assert run(db, 605) == 1


def test_reused_name_starts_a_new_device_history(db_session):
    from mona_core.db.tables import Device
    from mona_core.detectors.training import train_model_task

    db = db_session
    old = Device(name="a", ip="192.0.2.1")
    db.add(old)
    db.commit()
    now = datetime.now(UTC)
    db.add_all(
        Metric(device="a", timestamp=now - timedelta(seconds=30 * i), cpu=20, ram=96)
        for i in range(1, 601)
    )
    db.commit()
    _detect_chunk(db, ["a"], now.timestamp() - 300)
    db.delete(old)
    db.commit()
    db.add(Device(name="a", ip="192.0.2.2"))
    db.commit()
    assert train_model_task(24)["status"] == "error"
    fresh = datetime.now(UTC)
    db.add_all(
        Metric(device="a", timestamp=fresh + timedelta(seconds=30 * i), cpu=20, ram=100)
        for i in range(5)
    )
    db.commit()
    profile = Profile(
        np.zeros((2, 32, 7, 5)), np.zeros((2, DAY), bool), now.timestamp()
    )
    old_model = TrainedModel(
        trained_devices=["a"], model_data=dump_model({"a": profile}), trained_at=now
    )
    result = _detect_chunk(db, ["a"], now.timestamp() - 300, old_model)
    assert result["mode"] == "auto"
    assert result["anomalies_found"] == 0
    _, model = restore(db.query(DetectionState).one(), fresh.timestamp())
    assert model.state.tick == 5
    assert db.query(Metric).count() == 605


def test_checkpoint_rekey_migration_preserves_latest_boundary():
    root = Path(__file__).resolve().parents[1] / "alembic/versions"
    first = runpy.run_path(str(root / "ab821e3ad420_detection_states.py"))
    second = runpy.run_path(str(root / "e4912af70c61_context_lifetimes.py"))
    with (
        create_engine("sqlite://").begin() as conn,
        Operations.context(MigrationContext.configure(conn)),
    ):
        sql = conn.exec_driver_sql
        sql("PRAGMA foreign_keys=ON")
        sql("CREATE TABLE devices (id INTEGER PRIMARY KEY)")
        sql("CREATE TABLE metrics (id INTEGER PRIMARY KEY)")
        sql("INSERT INTO metrics VALUES (1),(2),(3)")
        first["upgrade"]()
        for i, device in [(1, "a"), (2, "a"), (3, "b")]:
            sql(
                "INSERT INTO detection_states VALUES (?, ?, ?, X'00', X'01', X'02', X'03', 2, 0)",
                (i, device, f"2025-01-0{i}"),
            )
        second["upgrade"]()
        assert (
            sql("SELECT count(*) FROM detection_states WHERE invalidated").scalar() == 2
        )
        assert sql(
            "SELECT first_metric_id, base FROM detection_states ORDER BY device"
        ).all() == [(2, bytes([1])), (3, bytes([1]))]
        sql("DELETE FROM metrics WHERE id=2")
        assert (
            sql(
                "SELECT first_metric_id FROM detection_states WHERE device='a'"
            ).scalar_one()
            is None
        )
        second["downgrade"]()
        assert sql("SELECT device FROM detection_states").all() == [("b",)]
        first["downgrade"]()


def test_replays_release_locks_between_histories(db_session, monkeypatch):
    from mona_core.detectors import ml

    db = db_session
    for name in ("a", "b", "c"):
        for i in range(200):
            row = sample(i)
            row.device = name
            db.add(row)
    db.commit()
    run(db, 199)
    calls = []
    real = ml._advance_history

    def watch(db, history, *args):
        calls.append((history.device, db.get_transaction()))
        return real(db, history, *args)

    monkeypatch.setattr(ml, "_advance_history", watch)
    result = _detect_chunk(db, ["a", "b", "c"], sample(190).timestamp.timestamp())
    assert result["devices_checked"] == 3
    assert calls[0][0] == "a"
    assert len({tx for _, tx in calls}) == 3
    calls.clear()
    _detect_chunk(db, ["a", "b", "c"], sample(190).timestamp.timestamp())
    assert len({tx for _, tx in calls}) == 1


def test_stable_high_background_skips_unused_ram_scorers(monkeypatch):
    from mona_core.detectors import detection

    x = np.tile([30.0, 90.0], (600, 1))
    profile = Profile(np.zeros((2, 32, 7, 5)), np.zeros((2, DAY), bool), 0.0)
    model = Context()
    advance(model, x, np.ones(len(x), bool), 0.0, profile, 0.0)
    monkeypatch.setattr(detection, "_ram", lambda *_: pytest.fail("redundant scoring"))
    x[-10:, 1] = 100
    hits = advance(model, x, np.ones(len(x), bool), 0.0, profile, 0.0)[0]
    assert hits[-1, 1]
