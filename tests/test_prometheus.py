import math
from datetime import UTC, datetime, timedelta

import pytest
from prometheus_client.parser import text_string_to_metric_families
from sqlalchemy.exc import OperationalError

from mona_core.db.tables import Anomaly, Device, Metric
from mona_core.routers import monitoring

NOW = datetime(2026, 1, 1, tzinfo=UTC)
CPU = "MONA Hybrid · CPU sustained pressure"
RAM = "MONA Trend · RAM distributed growth"


@pytest.fixture
def clock(monkeypatch):
    class Clock(datetime):
        current = NOW

        @classmethod
        def now(cls, tz=None):
            return cls.current.astimezone(tz)

    monkeypatch.setattr(monitoring, "datetime", Clock)
    return Clock


def episode(db, device, age, detected, hit, reason=CPU):
    metric = Metric(
        device=device, timestamp=NOW - timedelta(seconds=age), cpu=98, ram=91
    )
    db.add(metric)
    db.flush()
    anomaly = Anomaly(
        device=device,
        metric_id=metric.id,
        cpu=metric.cpu,
        ram=metric.ram,
        score=0.98,
        timestamp=metric.timestamp,
        detected_at=NOW - timedelta(seconds=detected),
        last_hit_at=NOW - timedelta(seconds=hit) if hit is not None else None,
        reason=reason,
    )
    db.add(anomaly)
    db.commit()
    return anomaly


def scrape(client):
    response = client.get("/metrics")
    assert response.status_code == 200
    return {
        family.name: family.samples
        for family in text_string_to_metric_families(response.text)
        if family.name.startswith("mona_anomaly_")
    }


class TestPrometheus:
    def test_prometheus_targets_only_active_with_ip(self, client, db_session):
        db_session.add_all(
            [
                Device(ip="10.0.0.1", name="active-1", is_active=True),
                Device(ip="10.0.0.2", name="inactive-1", is_active=False),
            ]
        )
        db_session.commit()

        resp = client.get("/api/prometheus/targets")
        assert resp.status_code == 200
        body = resp.json()

        assert len(body) == 1
        target = body[0]
        assert target["targets"] == ["10.0.0.1:9100"]
        assert target["labels"] == {
            "job": "active-1",
            "physical_pc": "true",
            "device_label": "active-1",
        }

    def test_scrape_windows(self, client, db_session, clock):
        episode(db_session, "delayed", 600, 180, 600)
        episode(db_session, "extended", 2400, 2350, 480)
        episode(db_session, "no-hit", 300, 120, None)
        episode(db_session, "expired", 2400, 2350, 481)
        episode(db_session, "old", 300, 181, None)
        data = scrape(client)
        assert data["mona_anomaly_collection_success"][0].value == 1
        active = data["mona_anomaly_active"]
        assert sorted(s.labels["device"] for s in active) == [
            "delayed",
            "extended",
            "no-hit",
        ]
        assert all(s.value == 1 and set(s.labels) == {"device"} for s in active)
        clock.current += timedelta(seconds=61)
        assert not scrape(client)["mona_anomaly_active"]

    def test_extension_keeps_one_series_and_both_reasons(
        self, client, db_session, clock
    ):
        device = 'node-"a"'
        episode(db_session, device, 490, 490, 470, "previous episode")
        recent = episode(db_session, device, 15, 15, 15, f"{CPU} (5 min mean 97.3%)")
        first = scrape(client)
        assert [s.labels for s in first["mona_anomaly_active"]] == [{"device": device}]
        assert len(first["mona_anomaly_reason_mean_percent"]) == 1
        clock.current += timedelta(minutes=7)
        recent.last_hit_at = clock.current
        recent.reason += f" | {RAM} (5 min mean 91.0%)"
        db_session.commit()
        clock.current += timedelta(minutes=3)
        second = scrape(client)
        assert second["mona_anomaly_active"] == first["mona_anomaly_active"]
        details = second["mona_anomaly_reason_mean_percent"]
        assert [(s.labels, s.value) for s in details] == [
            ({"device": device, "reason": CPU}, 97.3),
            ({"device": device, "reason": RAM}, 91.0),
        ]

    def test_plain_reason_survives_collector_restart(self, db_session, clock):
        episode(db_session, "remote", 300, 10, 300, "memory pressure")
        for _ in range(2):
            metrics = {
                m.name: m.samples for m in monitoring.AnomalyCollector().collect()
            }
            (detail,) = metrics["mona_anomaly_reason_mean_percent"]
            assert detail.labels == {"device": "remote", "reason": "memory pressure"}
            assert math.isnan(detail.value)

    def test_database_failure_is_visible(self, client, monkeypatch):
        def unavailable():
            raise OperationalError("connect", {}, OSError("offline"))

        monkeypatch.setattr(monitoring, "SessionLocal", unavailable)
        data = scrape(client)
        assert data["mona_anomaly_collection_success"][0].value == 0
        assert not data["mona_anomaly_active"]
