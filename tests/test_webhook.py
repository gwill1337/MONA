import asyncio
import json
import socket
import ssl
from email.utils import formatdate
from time import time
from unittest.mock import Mock

import anyio
import httpx2
import pytest
from cryptography.fernet import Fernet
from fakeredis import FakeRedis
from pydantic import SecretStr

from mona_core import agent_tasks, custom_agent, webhook_delivery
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
        result = status[len(requests) - 1] if isinstance(status, list) else status
        if isinstance(result, Exception):
            raise result
        if callable(result):
            return result(request)
        if isinstance(result, httpx2.Response):
            return result
        return httpx2.Response(
            result, headers={"location": URL}, text="private details"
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
    event_id = new_event(db_session, "node")
    monkeypatch.setattr(
        agent_tasks.send_webhook,
        "apply_async",
        lambda args, **kw: agent_tasks.send_webhook(*args),
    )
    agent_tasks.dispatch_analyses([event_id])
    agent_tasks.dispatch_analyses([event_id])
    assert len(receiver) == 1
    body = json.loads(receiver[0].content)
    assert receiver[0].method == "POST" and body["prompt"] == "Investigate"
    assert body["anomaly"]["id"] == event_id
    assert not db_session.query(AgentAnalysis).count()
    client.patch(BASE + "/" + uid, json={"enabled": False})
    agent_tasks.send_webhook(uid, event_id)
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


@pytest.mark.parametrize(
    "receiver",
    [
        307,
        429,
        500,
        httpx2.ReadTimeout("private details"),
        httpx2.ConnectTimeout("private details"),
    ],
    indirect=True,
)
def test_failed_test_does_not_retry_or_leak(client, mock_admin_auth, receiver):
    response = client.post(TEST, json={"base_url": URL})
    assert response.status_code == 400
    assert len(receiver) == 1
    assert "private details" not in response.text and "channel=ops" not in response.text


def new_event(db, device="first"):
    metric = Metric(device=device, cpu=99, ram=88)
    db.add(metric)
    db.flush()
    event = Anomaly(
        metric_id=metric.id, device=device, cpu=99, ram=88, reason="CPU", score=0.9
    )
    db.add(event)
    db.commit()
    return event.id


@pytest.fixture
def webhook(db_session):
    agent = Agent(**{**CONFIG, "settings": {"base_url": URL, "cooldown_seconds": 0}})
    db_session.add(agent)
    db_session.commit()
    return agent


@pytest.fixture
def queue(monkeypatch):
    queued = []

    def schedule(args, kwargs, countdown, **options):
        queued.append((countdown, args, kwargs))

    monkeypatch.setattr(agent_tasks.send_webhook, "apply_async", schedule)
    return queued


def run_retry(queue, delay):
    assert len(queue) == 1
    countdown, args, kwargs = queue.pop()
    assert countdown == delay
    agent_tasks.send_webhook(*args, **kwargs)


@pytest.mark.parametrize(
    "receiver", [httpx2.ConnectTimeout("private details")], indirect=True
)
def test_retry_limit_and_logging(webhook, db_session, receiver, queue, caplog):
    secret = Fernet.generate_key().decode()
    custom_agent.save_key(webhook, SecretStr(secret))
    webhook.prompt = "private prompt"
    uid, event_id = str(webhook.id), new_event(db_session)
    agent_tasks.send_webhook(uid, event_id)
    for delay in (5, 10, 20):
        for sensitive in (secret, "private prompt", "private details", "channel=ops"):
            assert sensitive not in json.dumps(queue) and sensitive not in caplog.text
        run_retry(queue, delay)
    assert len(receiver) == 4 and not queue
    assert uid in caplog.text and f"anomaly {event_id}" in caplog.text
    assert "attempt 4" in caplog.text and "limit" in caplog.text
    assert secret not in caplog.text and "private details" not in caplog.text


@pytest.mark.parametrize("cooldown", [0, 60])
@pytest.mark.parametrize("receiver", [[429, 299, 204, 204]], indirect=True)
def test_retry_and_cooldown(
    webhook, db_session, receiver, queue, cooldown, monkeypatch
):
    webhook.settings["cooldown_seconds"] = cooldown
    uid, first = str(webhook.id), new_event(db_session)
    claim = Mock(wraps=agent_tasks.claim)
    monkeypatch.setattr(agent_tasks, "claim", claim)
    agent_tasks.send_webhook(uid, first)
    run_retry(queue, 5)
    assert not queue and claim.call_count == 1
    second = new_event(db_session)
    other = new_event(db_session, "second")
    agent_tasks.send_webhook(uid, second)
    agent_tasks.send_webhook(uid, other)
    ids = [json.loads(req.content)["anomaly"]["id"] for req in receiver]
    assert ids == ([first, first, other] if cooldown else [first, first, second, other])


@pytest.mark.parametrize("change", ["disable", "url", "expired"])
@pytest.mark.parametrize("receiver", [429], indirect=True)
def test_recheck_before_retry(
    webhook, db_session, receiver, queue, change, monkeypatch
):
    agent_tasks.send_webhook(str(webhook.id), new_event(db_session))
    if change == "disable":
        webhook.enabled = False
    elif change == "url":
        webhook.settings["base_url"] = URL + "2"
        monkeypatch.setattr(settings, "webhook_urls", [URL, URL + "2"])
    else:
        monkeypatch.setattr(agent_tasks, "time", lambda: time() + 61)
    db_session.commit()
    run_retry(queue, 5)
    assert len(receiver) == 1 and not queue


@pytest.mark.parametrize(
    ("receiver", "delay"),
    [
        (httpx2.Response(429, headers={"Retry-After": value}), delay)
        for value, delay in [("12", 12), ("1", 5), ("bad", 5), ("120", None)]
    ],
    indirect=["receiver"],
)
def test_retry_after(webhook, db_session, receiver, queue, delay):
    agent_tasks.send_webhook(str(webhook.id), new_event(db_session))
    assert [item[0] for item in queue] == ([] if delay is None else [delay])


def rate_limit(request):
    return httpx2.Response(
        429, headers={"Retry-After": formatdate(time() + 15, usegmt=True)}
    )


@pytest.mark.parametrize("receiver", [rate_limit], indirect=True)
def test_retry_after_date(webhook, db_session, receiver, queue):
    agent_tasks.send_webhook(str(webhook.id), new_event(db_session))
    assert 14 <= queue[0][0] <= 15


def connect_error(cause):
    error = httpx2.ConnectError("private details")
    error.__cause__ = cause
    return error


@pytest.mark.parametrize(
    "receiver",
    [
        200,
        202,
        307,
        400,
        401,
        403,
        408,
        500,
        503,
        httpx2.ReadTimeout("read"),
        httpx2.WriteTimeout("write"),
        httpx2.ReadError("read"),
        httpx2.RemoteProtocolError("private details"),
        TimeoutError(),
        connect_error(ssl.SSLCertVerificationError()),
    ],
    indirect=True,
)
def test_automatic_delivery_stops(webhook, db_session, receiver, queue):
    agent_tasks.send_webhook(str(webhook.id), new_event(db_session))
    assert len(receiver) == 1 and not queue


@pytest.mark.parametrize(
    "receiver", [[connect_error(ConnectionRefusedError()), 204]], indirect=True
)
def test_refused_then_success(webhook, db_session, receiver, queue):
    agent_tasks.send_webhook(str(webhook.id), new_event(db_session))
    run_retry(queue, 5)
    assert len(receiver) == 2 and not queue


@pytest.mark.parametrize("code", [socket.EAI_AGAIN, socket.EAI_NONAME])
def test_dns_error(webhook, db_session, receiver, queue, monkeypatch, code):
    async def fail(*args, **kwargs):
        raise socket.gaierror(code, "private details")

    monkeypatch.setattr(asyncio.BaseEventLoop, "getaddrinfo", fail)
    agent_tasks.send_webhook(str(webhook.id), new_event(db_session))
    assert not receiver
    assert [item[0] for item in queue] == ([5] if code == socket.EAI_AGAIN else [])


@pytest.mark.asyncio
async def test_overall_timeout_during_connect(monkeypatch):
    # Exercise the HTTP transport's actual trace events without opening a socket.
    timer = asyncio.timeout(None)

    async def stall(**kwargs):
        timer.reschedule(asyncio.get_running_loop().time())
        await asyncio.Event().wait()

    monkeypatch.setattr(settings, "webhook_urls", None)
    monkeypatch.setattr(asyncio, "timeout", lambda seconds: timer)
    monkeypatch.setattr(anyio, "connect_tcp", stall)
    with pytest.raises(webhook_delivery.WebhookError) as failure:
        await webhook_delivery.send("https://1.1.1.1", "", "", webhook_delivery.SAMPLE)
    assert timer.expired()
    assert failure.value.kind == webhook_delivery.Failure.CONNECTION
