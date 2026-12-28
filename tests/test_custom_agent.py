import asyncio
import json
from uuid import UUID

import httpx2
import pytest
from cryptography.fernet import Fernet
from fakeredis import FakeRedis
from pydantic import SecretStr

from mona_core import agent_tasks, custom_agent
from mona_core.config import settings
from mona_core.db.tables import Agent, AgentAnalysis, Anomaly, Metric

BASE = "/api/v1/integrations/agents"
MODELS = BASE + "/custom/models"
URL = "http://host.docker.internal:11434/v1"
OTHER = "http://host.docker.internal:1234/v1"
CONFIG = dict(
    name="Local",
    provider="custom",
    model="openclaw/default",
    enabled=True,
    prompt="Investigate",
    settings={"base_url": URL, "cooldown_seconds": 0},
)


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    async def resolve(*args, **kwargs):
        return [(None, None, None, None, ("192.168.1.3", 0))]

    monkeypatch.setattr(asyncio.BaseEventLoop, "getaddrinfo", resolve)
    monkeypatch.setattr(settings, "custom_agent_urls", [URL, OTHER])
    monkeypatch.setattr(
        settings,
        "custom_agent_encryption_key",
        SecretStr(Fernet.generate_key().decode()),
    )


@pytest.fixture
def requests(monkeypatch, request):
    received = []
    failure = getattr(request, "param", None)

    def respond(req):
        received.append(req)
        if req.method == "GET":
            return httpx2.Response(200, json={"data": [{"id": "hermes-agent"}]})
        if isinstance(failure, Exception):
            raise failure
        if failure:
            return httpx2.Response(failure, text="Model is loading")
        return httpx2.Response(
            200, json={"choices": [{"message": {"content": "# Result"}}]}
        )

    client = httpx2.AsyncClient
    monkeypatch.setattr(
        httpx2,
        "AsyncClient",
        lambda **kw: client(transport=httpx2.MockTransport(respond), **kw),
    )
    return received


def test_models_admin_only(client, mock_user_auth):
    assert client.post(MODELS, json={"base_url": URL}).status_code == 403


def test_settings_and_models(client, mock_admin_auth, db_session, requests):
    secret = Fernet.generate_key().decode()
    invalid = client.post(BASE, json={"api_key": secret})
    assert invalid.status_code == 422 and secret not in invalid.text
    created = client.post(BASE, json={**CONFIG, "api_key": secret})
    assert created.status_code == 201
    data = created.json()
    assert data["has_api_key"] and secret not in created.text
    path = f"{BASE}/{data['id']}"
    assert client.get(path + "/poll?after=0").status_code == 409
    assert client.patch(path, json={"settings": {"cooldown_seconds": 5}}).json()[
        "has_api_key"
    ]
    stored = db_session.get(Agent, UUID(data["id"])).settings["encrypted_api_key"]
    assert secret not in stored and stored not in client.get(BASE).text
    params = {"agent_id": data["id"], "base_url": URL}
    assert client.post(MODELS, json=params).json()["models"] == ["hermes-agent"]
    assert requests[0].headers["Authorization"] == f"Bearer {secret}"
    assert str(requests[0].url) == "http://192.168.1.3:11434/v1/models"
    assert requests[0].headers["host"] == "host.docker.internal:11434"
    assert client.post(MODELS, json={**params, "base_url": OTHER}).status_code == 409
    assert client.patch(path, json={"settings": {"base_url": OTHER}}).status_code == 422
    assert not client.patch(path, json={"api_key": None}).json()["has_api_key"]
    assert client.post(MODELS, json=params).status_code == 200
    assert "Authorization" not in requests[-1].headers


def test_reject_unconfigured(client, mock_admin_auth, monkeypatch, requests):
    monkeypatch.setattr(settings, "custom_agent_encryption_key", None)
    assert client.post(BASE, json={**CONFIG, "api_key": "example"}).status_code == 422
    assert client.post(BASE, json={**CONFIG, "model": None}).status_code == 422
    assert client.post(BASE, json={**CONFIG, "settings": {}}).status_code == 422
    for value in (URL + "/other", URL + "?data", "http://other:11434/v1"):
        assert client.post(MODELS, json={"base_url": value}).status_code == 400
    assert not requests


@pytest.mark.parametrize("status", [302, 401, 500])
def test_remote_error_is_sanitized(client, mock_admin_auth, monkeypatch, status):
    calls = []

    def respond(request):
        calls.append(request)
        return httpx2.Response(
            status, text="remote details", headers={"Location": OTHER}
        )

    original = httpx2.AsyncClient
    monkeypatch.setattr(
        httpx2,
        "AsyncClient",
        lambda **kw: original(transport=httpx2.MockTransport(respond), **kw),
    )
    result = client.post(MODELS, json={"base_url": URL})
    assert result.status_code == 400 and str(status) in result.text
    assert len(calls) == 1 and "remote details" not in result.text


def test_analysis(client, mock_admin_auth, db_session, requests, monkeypatch):
    metric = Metric(device="host", cpu=90, ram=50)
    db_session.add(metric)
    db_session.flush()
    event = Anomaly(
        metric_id=metric.id, device="host", cpu=90, ram=50, reason="CPU", score=0.8
    )
    db_session.add(event)
    db_session.commit()
    agents = [
        client.post(BASE, json={**CONFIG, "name": name}).json()["id"]
        for name in ["A", "B"]
    ]
    for uid in agents:
        agent_tasks.analyze_episode(uid, event.id)
    agent_tasks.analyze_episode(agents[0], event.id)
    assert len(requests) == 2
    assert str(requests[0].url) == "http://192.168.1.3:11434/v1/chat/completions"
    body = json.loads(requests[0].content)
    assert body["stream"] is False and body["model"] == CONFIG["model"]
    assert (
        "Investigate" in body["messages"][0]["content"]
        and "host" in body["messages"][0]["content"]
    )
    rows = db_session.query(AgentAnalysis).all()
    assert {r.agent_name for r in rows} == {"A", "B"}
    assert all(r.response == "# Result" and r.duration_ms is not None for r in rows)

    async def unavailable(*args):
        raise custom_agent.AgentError("Offline")

    monkeypatch.setattr(custom_agent, "request", unavailable)
    uid = client.post(BASE, json=CONFIG).json()["id"]
    agent_tasks.analyze_episode(uid, event.id)
    assert db_session.query(Anomaly).count() == 1
    assert db_session.query(AgentAnalysis).count() == 2


@pytest.mark.parametrize(
    "requests", [503, httpx2.ReadTimeout("timeout")], indirect=True
)
def test_analysis_does_not_retry(db_session, requests, monkeypatch):
    metric = Metric(device="host", cpu=90, ram=50)
    agent = Agent(**CONFIG)
    db_session.add_all([metric, agent])
    db_session.flush()
    event = Anomaly(
        metric_id=metric.id, device="host", cpu=90, ram=50, reason="CPU", score=0.8
    )
    db_session.add(event)
    db_session.commit()
    monkeypatch.setattr(
        agent_tasks.analyze_episode,
        "apply_async",
        lambda *a, **kw: pytest.fail("unexpected retry"),
    )
    agent_tasks.analyze_episode(str(agent.id), event.id)
    assert len(requests) == 1 and requests[0].method == "POST"
    assert not db_session.query(AgentAnalysis).count()


def test_cooldown(monkeypatch):
    redis = FakeRedis()
    monkeypatch.setattr(agent_tasks.Redis, "from_url", lambda *a, **kw: redis)
    agent = Agent(settings={"cooldown_seconds": 10})
    assert agent_tasks.claim(agent, "host")
    assert not agent_tasks.claim(agent, "host")
    assert agent_tasks.claim(agent, "other")


def test_optional_roots(client, mock_admin_auth, monkeypatch, requests):
    monkeypatch.setattr(settings, "custom_agent_urls", None)
    assert client.post(MODELS, json={"base_url": URL}).status_code == 200
    assert client.post(MODELS, json={"base_url": "http://private"}).status_code == 400
    assert custom_agent.permitted("93.184.216.34", "example.com")
    monkeypatch.setattr(settings, "custom_agent_urls", [])
    assert client.post(MODELS, json={"base_url": URL}).status_code == 400
    assert len(requests) == 1


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "::1",
        "::ffff:127.0.0.1",
        "169.254.169.254",
        "168.63.129.16",
        "fe80::1",
        "0.0.0.0",  # noqa: S104
        "224.0.0.1",
    ],
)
def test_block_service_addresses_even_with_explicit_root(address):
    assert not custom_agent.permitted(address, "host.docker.internal")


def test_replicas_queue_once_per_custom_agent(db_session, monkeypatch):
    redis = FakeRedis()
    monkeypatch.setattr(agent_tasks.Redis, "from_url", lambda *a, **kw: redis)
    calls = []
    monkeypatch.setattr(
        agent_tasks.analyze_episode,
        "apply_async",
        lambda args, **kw: calls.append(args),
    )
    agent = Agent(name="local", provider="custom", enabled=True)
    db_session.add_all(
        [
            agent,
            Agent(name="cli", provider="codex", enabled=True),
            Agent(name="off", provider="custom", enabled=False),
        ]
    )
    db_session.commit()
    agent_tasks.dispatch_analyses([42, 43])
    agent_tasks.dispatch_analyses([42])
    assert calls == [(str(agent.id), 42), (str(agent.id), 43)]


@pytest.mark.asyncio
async def test_notify_without_bridge_and_reconnect(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, Mock

    from fastapi import FastAPI

    from mona_core import anomaly_listener

    connections = [Mock(add_listener=AsyncMock(), close=AsyncMock()) for _ in range(2)]
    connect = AsyncMock(side_effect=connections)
    monkeypatch.setattr(anomaly_listener.asyncpg, "connect", connect)
    monkeypatch.setattr(
        anomaly_listener,
        "engine",
        SimpleNamespace(dialect=SimpleNamespace(name="postgresql")),
    )
    received = asyncio.Queue()
    loop = asyncio.get_running_loop()
    monkeypatch.setattr(
        anomaly_listener,
        "dispatch_analyses",
        lambda ids: loop.call_soon_threadsafe(received.put_nowait, ids),
    )
    app = FastAPI()
    async with anomaly_listener.listen(app):
        for i, conn in enumerate(connections):
            async with asyncio.timeout(4):
                while not conn.add_listener.called:
                    await asyncio.sleep(0.01)
                channel, notify = conn.add_listener.call_args.args
                assert channel == "mona_anomaly"
                changed = app.state.anomaly_event
                notify(conn, 1, channel, str(42 + i))
                assert changed.is_set()
                assert await received.get() == [42 + i]
            if i == 0:
                conn.add_termination_listener.call_args.args[0](conn)
    connections[-1].close.assert_awaited_once()
