from datetime import UTC, datetime, timedelta

import pytest

import mona_core.detectors.ml as ml
from mona_core.db.tables import Anomaly, DeviceProfile, Metric
from mona_core.detectors.boosting import WEEK, Profile, dump_model, load_model

STEP = timedelta(seconds=30)


def _seed(db_session, device="srv-1", cpu=30, ram=30, recent=10, history=130):
    now = datetime.now(UTC)
    rows = [
        Metric(
            cpu=cpu if i >= history else 30,
            ram=ram if i >= history else 30,
            device=device,
            timestamp=now - STEP * (recent + history - i - 1),
        )
        for i in range(recent + history)
    ]
    db_session.add_all(rows)
    db_session.commit()
    return rows


class TestDetectAnomalies:
    def test_detector_does_not_dispatch_directly(self, db_session, monkeypatch):
        from mona_core.agent_tasks import analyze_episode
        from mona_core.db.tables import Agent

        def unexpected(**kwargs):
            pytest.fail("Only the PostgreSQL listener should enqueue analyses")

        monkeypatch.setattr(analyze_episode, "apply_async", unexpected)
        db_session.add(Agent(name="local", provider="custom", enabled=True))
        _seed(db_session, cpu=98, recent=30)
        assert ml.detect_anomalies()["anomalies_found"] == 1

    def test_sustained_cpu_and_replayed_lookback(self, db_session):
        _seed(db_session, cpu=98, recent=30)
        assert ml.detect_anomalies()["anomalies_found"] == 1
        assert ml.detect_anomalies()["anomalies_found"] == 0
        row = db_session.query(Anomaly).one()
        assert row.reason.startswith("MONA Hybrid · CPU sustained pressure")
        assert "MONA Shape · CPU " in row.reason

    def test_later_ram_reason_joins_cpu_episode_across_checks(self, db_session):
        data = _seed(db_session, cpu=98, recent=30)
        assert ml.detect_anomalies()["anomalies_found"] == 1
        first = db_session.query(Anomaly).one()
        assert "RAM" not in first.reason
        original = first.timestamp, first.score
        start = data[-1].timestamp
        db_session.add_all(
            [
                Metric(device="srv-1", cpu=98, ram=98, timestamp=start + STEP * i)
                for i in range(1, 13)
            ]
        )
        db_session.commit()
        assert (
            ml._detect_chunk(db_session, ["srv-1"], ml.as_utc(start).timestamp() + 60)[
                "anomalies_found"
            ]
            == 0
        )
        updated = db_session.query(Anomaly).one()
        assert (updated.timestamp, updated.score) == original
        assert updated.reason.count("MONA Shape · CPU ") == 1
        assert updated.reason.count("MONA Trend · RAM ") == 1
        assert updated.last_hit_at == start + STEP * 12

    def test_short_spike_and_zero_readings(self, db_session):
        _seed(db_session, cpu=99, recent=3)
        _seed(db_session, device="b", cpu=0, ram=0)
        result = ml.detect_anomalies()
        assert result["devices_checked"] == 2
        assert result["anomalies_found"] == 0

    def test_auto_profile_switch_and_restart(self, db_session, monkeypatch):
        now = datetime.now(UTC)

        def sample(t):
            return Metric(device="d", cpu=20, ram=30, timestamp=now + STEP * (t - WEEK))

        db_session.add_all([sample(t) for t in range(300)] + [sample(WEEK - 1)])
        db_session.commit()
        assert ml.detect_anomalies()["devices_checked"] == 1
        assert db_session.query(DeviceProfile).count() == 0
        db_session.add(sample(WEEK))
        db_session.commit()
        assert ml.detect_anomalies()["status"] == "ok"
        saved = db_session.query(DeviceProfile).one()
        assert saved.training_day == 7
        assert not Profile.decode(saved.profile).habitual.any()
        monkeypatch.setattr(
            ml, "fit_profile", lambda *_: pytest.fail("unexpected refit")
        )
        assert ml.detect_anomalies()["status"] == "ok"

    def test_sparse_history_stays_on_shape(self, db_session):
        data = _seed(db_session, cpu=98, recent=30)
        data[0].timestamp -= timedelta(days=8)
        db_session.commit()
        assert ml.detect_anomalies()["anomalies_found"] == 1
        assert db_session.query(DeviceProfile).one().profile is None
        reason = db_session.query(Anomaly).one().reason
        assert "MONA Shape · CPU " in reason
        assert "Adaptive GB" not in reason

    def test_training_failure_keeps_shape_and_retries_next_day(
        self, db_session, monkeypatch
    ):
        data = _seed(db_session, cpu=98, recent=30, history=300)
        data[0].timestamp -= timedelta(days=7)
        db_session.commit()
        attempts = []

        def failed(*args):
            attempts.append(True)
            raise ValueError("training failed")

        monkeypatch.setattr(ml, "fit_profile", failed)
        assert ml.detect_anomalies()["anomalies_found"] == 1
        assert ml.detect_anomalies()["status"] == "ok"
        assert len(attempts) == 1
        assert db_session.query(DeviceProfile).one().profile is None
        data[-1].timestamp += timedelta(days=1)
        db_session.commit()
        assert ml.detect_anomalies()["status"] == "ok"
        assert len(attempts) == 2

    def test_user_model_mode(self, db_session, make_trained_model, trained_model_bytes):
        _seed(db_session, cpu=50, ram=40)
        record = make_trained_model(model_data=trained_model_bytes, points_count=200)
        record.trained_devices = ["srv-1"]
        db_session.commit()

        result = ml.detect_anomalies()

        assert result["status"] == "ok"
        assert result["mode"] == "user_model"
        assert result["devices_checked"] == 1

        _seed(db_session, device="srv-2", cpu=50, ram=40)
        result = ml.detect_anomalies()
        assert result["mode"] == "mixed"
        assert result["devices_checked"] == 2

    def test_corrupt_user_model_falls_back_to_auto_mode(
        self, db_session, make_trained_model
    ):

        _seed(db_session, cpu=95, ram=40)
        record = make_trained_model(model_data=b"definitely not a model")
        record.trained_devices = ["srv-1"]
        db_session.commit()

        result = ml.detect_anomalies()

        assert result["status"] == "ok"
        assert result["mode"] == "auto"

    def test_error_returns_error_status(self, monkeypatch):
        def boom(db):
            raise Exception("broken")

        monkeypatch.setattr(ml, "get_active", boom)

        result = ml.detect_anomalies()

        assert result["status"] == "error"
        assert "Server error" in result["error"]

    def test_batch_window_caps_metrics_per_device(self, db_session, monkeypatch):
        monkeypatch.setattr(ml, "HISTORY_POINTS", 5)
        _seed(db_session, device="srv-1", cpu=50, ram=40, recent=4, history=4)
        _seed(db_session, device="srv-2", cpu=60, ram=45, recent=2, history=1)

        by_device = ml._fetch_chunk_metrics(db_session, ["srv-1", "srv-2"])

        assert len(by_device["srv-1"]) == 5
        assert len(by_device["srv-2"]) == 3
        assert by_device["srv-1"][0].timestamp < by_device["srv-1"][-1].timestamp

    def test_dispatches_chunks_when_devices_exceed_chunk_size(
        self, db_session, monkeypatch
    ):

        monkeypatch.setattr(ml, "AUTO_CHUNK_SIZE", 2)
        for idx in range(5):
            _seed(db_session, device=f"srv-{idx}", cpu=98, ram=40, recent=30)

        dispatched = {}

        class FakeGroup:
            def __init__(self, sigs):
                dispatched["signatures"] = list(sigs)

            def apply_async(self, **kwargs):
                dispatched["apply_kwargs"] = kwargs

        monkeypatch.setattr(ml, "group", FakeGroup)

        result = ml.detect_anomalies()

        assert result == {"status": "dispatched", "chunks": 3, "devices": 5}
        assert dispatched["apply_kwargs"] == {"expires": ml.TASK_EXPIRES_SECONDS}
        assert [len(sig.args[0]) for sig in dispatched["signatures"]] == [2, 2, 1]

        total_checked = 0
        total_anomalies = 0
        for sig in dispatched["signatures"]:
            chunk_result = ml.detect_chunk(*sig.args)
            assert chunk_result["status"] == "ok"
            total_checked += chunk_result["devices_checked"]
            total_anomalies += chunk_result["anomalies_found"]

        assert total_checked == 5
        assert total_anomalies == 5
        assert db_session.query(Anomaly).count() == 5

    def test_user_model_uses_larger_chunk_size(
        self,
        db_session,
        monkeypatch,
        make_trained_model,
        trained_model_bytes,
    ):
        monkeypatch.setattr(ml, "AUTO_CHUNK_SIZE", 1)
        monkeypatch.setattr(ml, "USER_MODEL_CHUNK_SIZE", 3)
        devices = ["srv-1", "srv-2", "srv-3"]
        for device in devices:
            _seed(db_session, device=device, cpu=50, ram=40, recent=2)

        record = make_trained_model(model_data=trained_model_bytes, points_count=200)
        record.trained_devices = devices
        record.model_data = dump_model(
            {d: load_model(trained_model_bytes, ["srv-1"])["srv-1"] for d in devices}
        )
        db_session.commit()

        result = ml.detect_anomalies()

        assert result["status"] == "ok"
        assert result["mode"] == "user_model"
        assert result["devices_checked"] == 3

    def test_detect_chunk_error_returns_error_status(self, monkeypatch):
        def boom(db):
            raise RuntimeError("chunk boom")

        monkeypatch.setattr(ml, "get_active", boom)

        result = ml.detect_chunk(["srv-1"], 0.0)

        assert result["status"] == "error"
        assert "Server error" in result["error"]
