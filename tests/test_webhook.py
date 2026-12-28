import asyncio
import json

import httpx2
import pytest
from cryptography.fernet import Fernet
from fakeredis import FakeRedis
from pydantic import SecretStr

from mona_core import agent_tasks
from mona_core.config import settings
from mona_core.db.tables import Agent, AgentAnalysis, Anomaly, Metric

BASE = "/api/v1/integrations/agents"
TEST = BASE + "/webhook/test"
URL = "https://example.org:8443/hook/mona?channel=ops"
CONFIG = dict(
    name="Alerts", provider="webhook", enabled=True, settings={"base_url": URL}
)


@pytest.fixture
def receiver(monkeypatch, request):
    status = getattr(request, "param", 204)
    requests = []

    async def resolve(*a, **kw):
        return [(None, None, None, None, ("192.168.1.3", 0))]

    def receive(request):
        requests.append(request)
        if status == "timeout":
            raise httpx2.ReadTimeout("private details")
        return httpx2.Response(
            status, headers={"location": URL}, text="private details"
        )

    monkeypatch.setattr(asyncio.BaseEventLoop, "getaddrinfo", resolve)
    monkeypatch.setattr(settings, "webhook_urls", [URL])
    monkeypatch.setattr(
        settings,
        "custom_agent_encryption_key",
        SecretStr(Fernet.generate_key().decode()),
    )
    original = httpx2.AsyncClient
    monkeypatch.setattr(
        httpx2,
        "AsyncClient",
        lambda **kw: original(transport=httpx2.MockTransport(receive), **kw),
    )
    redis = FakeRedis()
    monkeypatch.setattr(agent_tasks.Redis, "from_url", lambda *a, **kw: redis)
    return requests


def test_preview_and_credentials(client, mock_admin_auth, receiver, db_session):
    secret = Fernet.generate_key().decode()
    result = client.post(BASE, json={**CONFIG, "api_key": secret})
    assert result.status_code == 201 and secret not in result.text
    data = result.json()
    assert data["settings"]["cooldown_seconds"] == 0
    path = BASE + "/" + data["id"]
    assert client.get(path + "/poll?after=0").status_code == 409
    assert client.get(path + "/models").status_code == 409
    body = {"agent_id": data["id"], "base_url": URL}
    assert client.post(TEST, json=body).json() == {"status": 204}
    assert receiver[0].headers["Authorization"] == "Bearer " + secret
    assert receiver[0].headers["host"] == "example.org:8443"
    assert receiver[0].url.raw_path == b"/hook/mona?channel=ops"
    payload = json.loads(receiver[0].content)
    assert payload["prompt"] is None and payload["anomaly"]["id"] == 0
    assert not db_session.query(Anomaly).count()
    assert client.post(TEST, json={**body, "base_url": URL + "2"}).status_code == 409
    assert not client.patch(path, json={"api_key": None}).json()["has_api_key"]
    assert client.post(TEST, json=body).status_code == 200
    assert "Authorization" not in receiver[-1].headers


def test_dispatch(client, mock_admin_auth, db_session, receiver, monkeypatch):
    uid = client.post(BASE, json={**CONFIG, "prompt": "Investigate"}).json()["id"]
    metric = Metric(device="node", cpu=99, ram=88)
    db_session.add(metric)
    db_session.flush()
    event = Anomaly(
        metric_id=metric.id, device="node", cpu=99, ram=88, reason="CPU", score=0.9
    )
    db_session.add(event)
    db_session.commit()
    monkeypatch.setattr(
        agent_tasks.send_webhook,
        "apply_async",
        lambda args, **kw: agent_tasks.send_webhook(*args),
    )
    agent_tasks.dispatch_analyses([event.id])
    agent_tasks.dispatch_analyses([event.id])
    assert len(receiver) == 1
    body = json.loads(receiver[0].content)
    assert receiver[0].method == "POST" and body["prompt"] == "Investigate"
    assert body["anomaly"]["id"] == event.id
    assert not db_session.query(AgentAnalysis).count()
    client.patch(BASE + "/" + uid, json={"enabled": False})
    agent_tasks.send_webhook(uid, event.id)
    assert len(receiver) == 1


def test_admin_only(client, mock_user_auth, db_session, receiver):
    agent = Agent(**CONFIG)
    db_session.add(agent)
    db_session.commit()
    assert client.get(BASE).json() == []
    assert client.get(f"{BASE}/{agent.id}").status_code == 403
    assert client.post(TEST, json={"base_url": URL}).status_code == 403
    assert not receiver


def test_private_and_invalid_urls(client, mock_admin_auth, receiver, monkeypatch):
    monkeypatch.setattr(settings, "webhook_urls", None)
    for url in (URL, "ftp://example.org", "http://bob:password@example.org"):
        assert client.post(TEST, json={"base_url": url}).status_code == 400
    assert not receiver


@pytest.mark.parametrize("receiver", [307, 500, "timeout"], indirect=True)
def test_failed_test_does_not_retry_or_leak(client, mock_admin_auth, receiver):
    response = client.post(TEST, json={"base_url": URL})
    assert response.status_code == 400
    assert len(receiver) == 1
    assert "private details" not in response.text and "channel=ops" not in response.text


def test_webhook_cooldown(client, mock_admin_auth, db_session, receiver):
    uid = client.post(
        BASE, json={**CONFIG, "settings": {"base_url": URL, "cooldown_seconds": 60}}
    ).json()["id"]
    for device in ["first", "first", "second"]:
        metric = Metric(device=device, cpu=99, ram=88)
        db_session.add(metric)
        db_session.flush()
        event = Anomaly(
            metric_id=metric.id, device=device, cpu=99, ram=88, reason="CPU", score=0.9
        )
        db_session.add(event)
        db_session.commit()
        agent_tasks.send_webhook(uid, event.id)
    assert [json.loads(req.content)["anomaly"]["device"] for req in receiver] == [
        "first",
        "second",
    ]
