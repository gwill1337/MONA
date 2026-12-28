from concurrent.futures import ThreadPoolExecutor
from threading import Event
from uuid import uuid4

import pytest

from mona_core.db.tables import Agent, Anomaly, Metric
from mona_core.routers.agents import crud, long_poll

BASE = "/api/v1/integrations/agents"


def create_agent(client, **values):
    response = client.post(BASE, json={"name": "Demo", "provider": "codex", **values})
    assert response.status_code == 201
    return response.json()


def insert_anomaly(db):
    metric = Metric(device="server", cpu=98, ram=72)
    db.add(metric)
    db.flush()
    row = Anomaly(
        metric_id=metric.id,
        device=metric.device,
        timestamp=metric.timestamp,
        cpu=metric.cpu,
        ram=metric.ram,
        reason="CPU spike",
        score=0.99,
    )
    db.add(row)
    db.commit()
    return row.id


def test_agent_crud(client, mock_admin_auth):
    agent = create_agent(client, model="custom", settings={"output": "both"})
    url = f"{BASE}/{agent['id']}"
    assert agent["enabled"] is False
    assert "permissions" not in agent
    assert client.patch(url, json={"permissions": "workspace-write"}).status_code == 422
    assert client.get(BASE).json() == [agent]
    assert client.get(url).json() == agent
    assert client.get(f"{url}/poll").status_code == 409
    update = {"model": None, "enabled": True, "settings": {"open_in_chat": False}}
    response = client.patch(url, json=update)
    assert response.status_code == 200
    changed = client.get(url).json()
    assert changed == response.json()
    assert changed["model"] is None and changed["enabled"]
    assert changed["settings"] == {**agent["settings"], "open_in_chat": False}
    assert client.patch(url, json={"enabled": None}).status_code == 422
    assert (
        client.patch(url, json={"settings": {"cooldown_seconds": -1}}).status_code
        == 422
    )
    assert client.delete(url).status_code == 204
    assert client.get(url).status_code == 404
    assert client.get(f"{url}/poll").status_code == 404
    assert client.patch(url, json=update).status_code == 404
    assert client.delete(url).status_code == 404


def test_markdown_only_agents(client, mock_admin_auth):
    for provider in ("cursor", "antigravity", "github-copilot", "custom"):
        agent = create_agent(client, provider=provider)
        assert agent["settings"]["output"] == "markdown"
        url = f"{BASE}/{agent['id']}"
        patch = {"settings": {"output": "both", "open_in_chat": True}}
        assert client.patch(url, json=patch).json() == agent
        assert agent["settings"]["open_in_chat"] is False
    for provider in ("codex", "claude-code", "opencode"):
        assert create_agent(client, provider=provider)["settings"]["output"] == "chat"


def test_enabled_filter_before_pagination(client, mock_admin_auth):
    for enabled in [False, True, False, True, True]:
        create_agent(client, enabled=enabled)
    all_agents = client.get(BASE).json()
    assert len(all_agents) == 5
    for enabled in [True, False]:
        expected = [a for a in all_agents if a["enabled"] is enabled]
        url = f"{BASE}?enabled={str(enabled).lower()}"
        assert client.get(url).json() == expected
        assert client.get(url + "&offset=1&limit=1").json() == expected[1:2]


def test_agent_auth_required(client):
    assert client.get(BASE + "?enabled=true").status_code == 401
    assert client.get(BASE).status_code == 401
    assert client.get(f"{BASE}/{uuid4()}/poll").status_code == 401
    assert client.get(f"{BASE}/{uuid4()}/models").status_code == 401


def test_agent_model_catalog(client, mock_admin_auth, mock_redis, monkeypatch):
    monkeypatch.setattr(crud, "redis_client", mock_redis)
    agent = create_agent(client)
    url = f"{BASE}/{agent['id']}/models"
    catalog = {"models": ["first", "second"]}
    assert client.get(url).json() == {"models": []}
    assert client.put(url, json=catalog).status_code == 204
    assert client.get(url).json() == catalog
    for modes in ([], ["restricted", "read-only", "full-access"]):
        payload = {"models": [], "permissions": modes}
        assert client.put(url, json=payload).status_code == 204
        assert client.get(url).json() == payload
    assert client.put(url, json={"models": [" "]}).status_code == 422
    assert client.get(f"{BASE}/{uuid4()}/models").status_code == 404
    mock_admin_auth.id += 1
    assert client.get(url).json() == {"models": []}


def test_agent_writes_require_admin(client, mock_user_auth):
    url = f"{BASE}/{uuid4()}"
    assert client.get(BASE).status_code == 200
    assert client.post(BASE, json={"name": "A", "provider": "codex"}).status_code == 403
    assert client.patch(url, json={"enabled": True}).status_code == 403
    assert client.delete(url).status_code == 403


def test_poll_cursor_and_legacy_response(client, db_session, mock_admin_auth):
    agent = create_agent(client, enabled=True, prompt="Explain the spike")
    url = f"{BASE}/{agent['id']}/poll"
    first = insert_anomaly(db_session)
    idle = client.get(url, params={"timeout": 1})
    assert idle.status_code == 204 and not idle.content
    assert idle.headers["X-Cursor"] == str(first)
    second = insert_anomaly(db_session)
    legacy = client.get(f"{BASE}/poll", params={"after": 0}).json()
    assert legacy["id"] == first and "agent" not in legacy
    result = client.get(url, params={"after": 0})
    assert result.headers["Cache-Control"] == "no-store"
    assert result.json() == {**legacy, "agent": agent}
    params = {"after": first, "agent_id": agent["id"]}
    following = client.get(f"{BASE}/poll", params=params).json()
    assert following["id"] == second and following["agent"] == agent


@pytest.mark.parametrize("enabled", [True, False])
def test_poll_reloads_agent_after_notification(
    client, db_session, mock_admin_auth, monkeypatch, enabled
):
    agent = create_agent(client, enabled=True)
    url = f"{BASE}/{agent['id']}"
    checked = Event()
    original = long_poll.next_episode

    def read(*args):
        result = original(*args)
        checked.set()
        return result

    monkeypatch.setattr(long_poll, "next_episode", read)
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(client.get, f"{url}/poll?after=0&timeout=10")
        assert checked.wait(3)
        assert (
            client.patch(
                url, json={"prompt": "Updated", "enabled": enabled}
            ).status_code
            == 200
        )
        anomaly_id = insert_anomaly(db_session)
        # SQLite has no LISTEN/NOTIFY. Wake the waiter on FastAPI's event loop.
        client.portal.call(client.app.state.anomaly_event.set)
        response = pending.result(timeout=3)
    if not enabled:
        assert response.status_code == 409
        return
    assert response.json()["id"] == anomaly_id
    assert response.json()["agent"]["prompt"] == "Updated"


def test_legacy_settings_and_partial_permissions(client, mock_admin_auth, db_session):
    row = Agent(name="Old", provider="codex", enabled=True, settings={"output": "both"})
    db_session.add(row)
    db_session.commit()
    url = f"{BASE}/{row.id}"
    old = client.get(url).json()["settings"]
    assert old["permissions"] == "restricted" and old["working_directory"] is None
    patch = dict(
        permissions="read-only",
        working_directory="diagnostics",
        use_mona_mcp=False,
    )
    updated = client.patch(url, json={"settings": patch}).json()
    assert updated["settings"] == {**old, **patch}
    insert_anomaly(db_session)
    assert client.get(url + "/poll?after=0").json()["agent"] == updated
    clear = client.patch(url, json={"settings": {"working_directory": None}})
    assert clear.json()["settings"] == {**old, **patch, "working_directory": None}
    for mode in ("restricted", "read-only", "full-access"):
        saved = create_agent(client, settings={"permissions": mode})
        assert saved["settings"]["permissions"] == mode


@pytest.mark.parametrize(
    "bad",
    [
        {"permissions": "admin"},
        {"permissions": "workspace-write"},
        {"permissions": None},
        {"working_directory": "   "},
        {"args": ["--trust"]},
        {"env": {}},
        {"command": "echo"},
        {"api_key": "invalid"},
    ],
)
def test_invalid_execution_settings(client, mock_admin_auth, bad):
    agent = create_agent(client)
    data = {"settings": bad}
    assert (
        client.post(
            BASE, json={**data, "name": "Test", "provider": "codex"}
        ).status_code
        == 422
    )
    assert client.patch(f"{BASE}/{agent['id']}", json=data).status_code == 422
