import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest

from mona_core.db.tables import AgentAnalysis, Anomaly, Device, Metric

T = datetime(2026, 1, 10, 12, tzinfo=UTC)


@pytest.fixture
def call(monkeypatch):
    pytest.importorskip("fastmcp")
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "mcp"))
    from main import metrics, reports

    def invoke(name, *args, **kwargs):
        module = reports if name == "get_agent_reports" else metrics
        return json.loads(getattr(module, name)(*args, **kwargs))

    return invoke


def episode(db, at=T, cpu=80, ram=60, device="host"):
    fields = dict(device=device, timestamp=at, cpu=cpu, ram=ram)
    metric = Metric(**fields)
    db.add(metric)
    db.flush()
    row = Anomaly(**fields, metric_id=metric.id, reason="CPU pressure", score=0.8)
    db.add(row)
    db.flush()
    return row.id


def test_context_and_summary_use_entire_window(db_session, call):
    db = db_session
    target = episode(db)
    db.get(Anomaly, target).last_hit_at = T + timedelta(minutes=1)
    start = T - timedelta(minutes=30)
    end = T + timedelta(minutes=5)
    db.add_all(
        Metric(
            device="host",
            timestamp=start + timedelta(seconds=i),
            cpu=i / 4,
            ram=90 - i / 4,
        )
        for i in range(201)
    )
    episode(db, start - timedelta(seconds=1))
    episode(db, end + timedelta(seconds=1))
    episode(db, T - timedelta(seconds=1), device="other")
    neighbor = episode(db, end, cpu=11, ram=12)
    db.commit()

    result = call("get_anomaly_context", target)
    assert [e["id"] for e in result["nearby"]] == [neighbor]
    assert result["anomaly"]["last_hit_at"] == (T + timedelta(minutes=1)).isoformat()
    before, after = result["before"], result["after"]
    assert before["count"] == 201 and after["count"] == 1
    assert before["cpu"] == {"min": 0, "avg": 25, "max": 50}
    assert before["ram"] == {"min": 40, "avg": 65, "max": 90}
    assert before["first_timestamp"] == start.isoformat()
    assert before["last_timestamp"] == (start + timedelta(seconds=200)).isoformat()
    assert after["cpu"]["avg"] == 11 and after["last_timestamp"] == end.isoformat()
    assert not before["end_inclusive"] and not after["start_inclusive"]

    params = dict(
        start_time="2026-01-10T12:30:00+01:00", end_time="2026-01-10T11:59:59"
    )
    raw = call("get_device_metrics", "host", limit=1, offset=1, **params)
    assert raw["pagination"] == {
        "total": 201,
        "limit": 1,
        "offset": 1,
        "has_more": True,
    }
    assert len(raw["data"]) == 1 and raw["data"][0]["cpu"] == 49.75
    summary = call(
        "get_device_metrics", "host", mode="summary", limit=1, offset=1, **params
    )["summary"]
    assert summary["unit"] == "percent" and summary["count"] == 201
    assert summary["cpu"] == before["cpu"] and summary["ram"] == before["ram"]
    assert call("get_mona_anomalies", anomaly_id=target)["data"] == [result["anomaly"]]
    assert not call("get_mona_anomalies", anomaly_id=target, device="other")["data"]


def test_fresh_episode_and_empty_windows(db_session, call):
    target = episode(db_session, datetime.now(UTC))
    db_session.commit()
    result = call("get_anomaly_context", target)
    assert result["after"]["end_in_future"]
    for summary in (result["before"], result["after"]):
        assert summary["first_timestamp"] is summary["last_timestamp"] is None
        assert summary["count"] == 0
        assert summary["cpu"] == summary["ram"] == dict(min=None, avg=None, max=None)
    assert not result["nearby"]
    assert not call("get_similar_anomalies", target)["data"]


def test_nearest_and_similar_ordering(db_session, call):
    db = db_session
    db.add(Device(name="host", ip="192.0.2.1", history_start=T - timedelta(days=2)))
    db.flush()
    target = episode(db)
    episode(db, T - timedelta(days=3))
    episode(db, T - timedelta(hours=1), device="other")
    closest = episode(db, T - timedelta(days=2), cpu=79)
    older = episode(db, T - timedelta(hours=2), ram=62)
    tie = [episode(db, T - timedelta(hours=1), cpu=81, ram=59) for _ in range(2)]
    nearby = [
        episode(db, T + timedelta(seconds=i if i % 2 else -i), cpu=98)
        for i in range(1, 14)
    ]
    episode(db, T + timedelta(hours=1))
    db.commit()
    result = call("get_similar_anomalies", target, limit=4)["data"]
    assert [row["id"] for row in result] == [closest, *reversed(tie), older]
    assert result[1]["cpu_diff_pp"] == result[1]["ram_diff_pp"] == 1
    assert result[1]["distance_pp"] == 2 and result[1]["reason"] == "CPU pressure"
    recent = call("get_similar_anomalies", target, lookback_days=1, limit=1)
    assert recent["data"][0]["id"] == tie[-1]
    context = call("get_anomaly_context", target)
    assert [row["id"] for row in context["nearby"]] == nearby[:10]


def test_report_pagination_and_continuation(db_session, call):
    db = db_session
    target, other = episode(db), episode(db, T - timedelta(hours=2))
    empty = episode(db, T - timedelta(days=1))
    text = "Ж🙂" * 9000
    for event, name, body in [
        (target, "First", "Short"),
        (target, "Second", text),
        (other, "Other", "Other episode"),
    ]:
        db.add(
            AgentAnalysis(
                anomaly_id=event,
                agent_id=uuid4(),
                agent_name=name,
                provider="codex",
                model="demo",
                duration_ms=100,
                response=body,
            )
        )
    db.commit()
    tool = "get_agent_reports"
    page = call(tool, target, limit=1)
    [item] = page["items"]
    assert page["has_more"] and item["agent_name"] == "Second"
    assert item["truncated"] and item["next_offset"] == len(item["response"])
    assert item["duration_ms"] == 100 and "settings" not in item
    params = dict(report_id=item["id"], offset=item["next_offset"])
    [rest] = call(tool, target, **params)["items"]
    assert item["response"] + rest["response"] == text
    assert not rest["truncated"] and rest["next_offset"] is None
    assert "error" in call(tool, other, **params)
    older = call(tool, target, before_id=item["id"])
    assert not older["has_more"] and older["items"][0]["agent_name"] == "First"
    assert call(tool, empty)["items"] == []
    assert "reports" not in call("get_anomaly_context", target)


@pytest.mark.parametrize(
    "tool,params",
    [
        ("get_anomaly_context", {"before_minutes": 0}),
        ("get_anomaly_context", {"after_minutes": 1441}),
        ("get_similar_anomalies", {"lookback_days": 91}),
        ("get_similar_anomalies", {"limit": 21}),
        ("get_agent_reports", {"limit": 51}),
        ("get_agent_reports", {"offset": 5}),
        ("get_agent_reports", {"report_id": 1, "before_id": 2}),
    ],
)
def test_limits(call, db_session, tool, params):
    target = episode(db_session)
    db_session.commit()
    assert "error" in call(tool, target, **params)


def test_missing_inputs(call):
    for tool in ("get_anomaly_context", "get_similar_anomalies"):
        assert call(tool, 999) == {"error": "Anomaly not found"}
    assert "error" in call("get_device_metrics", "host", mode="summary")


def test_health_reports_optional_details_only_for_successful_probes(monkeypatch):
    pytest.importorskip("fastmcp")
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "mcp"))
    from main import health

    responses = iter([
        health.httpx2.Response(200, json={"message": "Alive"}),
        health.httpx2.Response(503, json={"detail": "Internal error"}),
        health.httpx2.Response(200, text="Prometheus is Healthy."),
    ])
    monkeypatch.setattr(health.httpx2, "get", lambda url, timeout: next(responses))
    result = json.loads(health.get_mona_health())
    assert result["status"] == "degraded"
    assert result["services"]["postgres"]["detail"] == "Alive"
    assert "detail" not in result["services"]["redis"]
    assert result["services"]["prometheus"] == {"status": "healthy", "http_status": 200}
