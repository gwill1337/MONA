import runpy
from pathlib import Path
from uuid import uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, select

from mona_core.db.tables import AgentAnalysis, Anomaly, Metric

BASE = "/api/v1/integrations/agents"
REPORTS = "/api/v1/agent-analyses"


def test_report_migration():
    migration = runpy.run_path(
        str(
            Path(__file__).resolve().parents[1]
            / "alembic/versions/b821ea136d34_agent_analyses.py"
        )
    )
    with create_engine("sqlite://").begin() as conn:
        sql = conn.exec_driver_sql
        sql("PRAGMA foreign_keys=ON")
        sql("CREATE TABLE anomalies (id INTEGER PRIMARY KEY)")
        sql("INSERT INTO anomalies VALUES (7)")
        with Operations.context(MigrationContext.configure(conn)):
            migration["upgrade"]()
            conn.execute(
                AgentAnalysis.__table__.insert().values(
                    anomaly_id=7,
                    agent_id=uuid4(),
                    agent_name="Demo",
                    provider="codex",
                    response="OK",
                )
            )
            assert sql("SELECT count(*) FROM agent_analyses").scalar() == 1
            sql("DELETE FROM anomalies")
            assert sql("SELECT count(*) FROM agent_analyses").scalar() == 0
            migration["downgrade"]()
            assert not inspect(conn).has_table("agent_analyses")


def test_report_auth(client):
    assert client.get(REPORTS).status_code == 401
    assert client.post(f"{BASE}/{uuid4()}/analyses", json={}).status_code == 401


def test_report_write_access(client, mock_user_auth):
    assert client.post(f"{BASE}/{uuid4()}/analyses", json={}).status_code == 403


def test_save_analysis(client, mock_admin_auth, db_session):
    metric = Metric(cpu=90, ram=50, device="host")
    db_session.add(metric)
    db_session.flush()
    event = Anomaly(
        metric_id=metric.id, device="host", cpu=90, ram=50, reason="CPU", score=0.9
    )
    db_session.add(event)
    db_session.commit()
    data = dict(name="Demo", provider="codex", model="example", enabled=True)
    agent = client.post(BASE, json=data).json()
    assert agent["settings"]["save_in_mona"] is False
    url = f"{BASE}/{agent['id']}"
    payload = dict(anomaly_id=event.id, response="# Итог\n  ok\n", duration_ms=12)

    def post(**changes):
        return client.post(url + "/analyses", json={**payload, **changes})

    assert post().status_code == 409
    updated = client.patch(url, json={"settings": {"save_in_mona": True}}).json()
    assert client.get(url + "/poll?after=0").json()["agent"] == updated
    assert post(anomaly_id=event.id + 1).status_code == 404
    assert post(agent_updated_at=agent["updated_at"]).status_code == 409
    for invalid in ({"response": " "}, {"duration_ms": -1}, {"provider": "other"}):
        assert post(**invalid).status_code == 422
    assert post(agent_updated_at=updated["updated_at"]).status_code == 201
    assert post(response="overwrite").status_code == 409
    client.patch(url, json={"name": "Changed"})
    client.delete(url)
    row = db_session.scalars(select(AgentAnalysis)).one()
    assert (row.agent_name, row.model, row.provider) == ("Demo", "example", "codex")
    assert row.response == payload["response"] and row.duration_ms == 12
    saved = client.get(REPORTS).json()["items"][0]
    assert saved["agent_name"] == "Demo" and saved["response"] == payload["response"]
    assert saved["anomaly"]["device"] == "host"
    assert saved["anomaly"]["id"] == event.id


def test_report_pages(client, mock_user_auth, db_session):
    assert client.get(REPORTS).json() == {"items": [], "has_more": False}
    assert client.get(REPORTS + "?limit=0").status_code == 422
    metric = Metric(cpu=90, ram=50, device="host")
    db_session.add(metric)
    db_session.flush()
    event = Anomaly(
        metric_id=metric.id, device="host", cpu=90, ram=50, reason="CPU", score=0.9
    )
    db_session.add(event)
    db_session.flush()

    def save(name):
        db_session.add(
            AgentAnalysis(
                anomaly_id=event.id,
                agent_id=uuid4(),
                agent_name=name,
                provider="codex",
                response="OK",
            )
        )
        db_session.commit()

    save("First")
    save("Second")
    page = client.get(REPORTS + "?limit=1").json()
    assert page["has_more"] and page["items"][0]["agent_name"] == "Second"
    save("Third")
    cursor = page["items"][0]["id"]
    older = client.get(REPORTS + f"?before_id={cursor}&limit=1").json()
    assert not older["has_more"] and older["items"][0]["agent_name"] == "First"


@pytest.mark.parametrize(
    "provider, enabled", [("custom", True), ("webhook", True), ("cursor", False)]
)
def test_unavailable_agent(client, mock_admin_auth, provider, enabled, monkeypatch):
    from mona_core.config import settings

    monkeypatch.setattr(settings, "custom_agent_urls", ["http://localhost:1234/v1"])
    agent = client.post(
        BASE,
        json=dict(
            name="Demo",
            provider=provider,
            enabled=enabled,
            model="demo",
            settings={
                "save_in_mona": True,
                "base_url": "http://localhost:1234/v1"
                if provider == "custom"
                else "https://example.org/hook"
                if provider == "webhook"
                else None,
            },
        ),
    ).json()
    assert (
        client.post(
            f"{BASE}/{agent['id']}/analyses", json=dict(anomaly_id=1, response="OK")
        ).status_code
        == 409
    )
