import asyncio
import hashlib
import json
import runpy
import socket
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import httpx2
import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect

from mona_core.db.tables import AgentAnalysis, Anomaly, ApiKey, Device, Metric


def issue(client, **options):
    response = client.post("/api/v1/mcp", json={"name": "Test", **options})
    assert response.status_code == 200
    return response.json()


@pytest.mark.parametrize(
    "options", [{}, {"write_access": False}, {"write_access": True}]
)
def test_key_access(client, mock_admin_auth, db_session, options):
    data = issue(client, **options)
    key = db_session.get(ApiKey, data["id"])
    assert (
        data["write_access"] is key.write_access is options.get("write_access", False)
    )
    assert key.key_hash == hashlib.sha256(data["apiKey"].encode()).hexdigest()
    assert "key_hash" not in data


def test_write_access_requires_boolean(client, mock_admin_auth):
    body = {"name": "Test", "write_access": "true"}
    assert client.post("/api/v1/mcp", json=body).status_code == 422


def test_only_admin_can_manage_keys(client, mock_user_auth):
    body = {"name": "Test", "write_access": True}
    assert client.post("/api/v1/mcp", json=body).status_code == 403
    assert client.get("/api/v1/mcp").status_code == 403
    assert client.patch("/api/v1/mcp/1", json={"write_access": True}).status_code == 403
    assert client.post("/api/v1/mcp/1/revoke").status_code == 403


def test_manage_keys(client, mock_admin_auth):
    base = "/api/v1/mcp"
    first = issue(client)
    second = issue(client, name="Second", expires_at="2099-01-01T03:00:00+03:00")
    keys = client.get(base).json()
    assert keys == [
        {k: v for k, v in item.items() if k != "apiKey"} for item in (second, first)
    ]
    assert keys[0]["expires_at"] == "2099-01-01T00:00:00Z"
    assert keys[1]["expires_at"] is None
    assert keys[1]["last_used_at"] is None
    assert keys[1]["status"] == "active"
    url = f"{base}/{first['id']}"
    assert client.patch(url, json={"write_access": "false"}).status_code == 422
    changed = client.patch(url, json={"write_access": True}).json()
    assert changed == {**keys[1], "write_access": True}
    revoked = client.post(f"{url}/revoke").json()
    assert revoked["status"] == "revoked" and revoked["revoked_at"]
    assert client.post(f"{url}/revoke").json() == revoked
    assert client.patch(url, json={"write_access": False}).status_code == 409
    assert client.get(base).json() == [keys[0], revoked]
    assert client.post(f"{base}/999/revoke").status_code == 404
    assert client.patch(f"{base}/999", json={"write_access": True}).status_code == 404


@pytest.mark.parametrize("expires", ["2000-01-01T00:00:00Z", "2099-01-01T00:00:00"])
def test_expiry_requires_future_time_with_zone(client, mock_admin_auth, expires):
    body = {"name": "Test", "expires_at": expires}
    assert client.post("/api/v1/mcp", json=body).status_code == 422


def test_key_migration():
    migration = runpy.run_path(
        str(
            Path(__file__).parents[1] / "alembic/versions/efa34a1dec27_mcp_key_dates.py"
        )
    )
    with create_engine("sqlite://").begin() as conn:
        execute = conn.exec_driver_sql
        execute(
            "CREATE TABLE api_keys (id INTEGER PRIMARY KEY, name TEXT, "
            "key_hash TEXT, created_at DATETIME, write_access BOOLEAN)"
        )
        execute(
            "INSERT INTO api_keys VALUES (1, 'Test', 'digest', CURRENT_TIMESTAMP, 1)"
        )
        original = {c["name"] for c in inspect(conn).get_columns("api_keys")}
        with Operations.context(MigrationContext.configure(conn)):
            migration["upgrade"]()
            assert execute(
                "SELECT key_hash, write_access, revoked_at, expires_at, last_used_at "
                "FROM api_keys WHERE id=1"
            ).one() == ("digest", 1, None, None, None)
            migration["downgrade"]()
            assert {
                c["name"] for c in inspect(conn).get_columns("api_keys")
            } == original


@pytest.mark.asyncio
async def test_mcp_access_over_sse(
    client, mock_admin_auth, db_session, monkeypatch, mock_celery
):
    """Run with the mcp dependency group to exercise both HTTP and MCP auth."""
    fastmcp = pytest.importorskip("fastmcp")
    import uvicorn
    from fastmcp.client.transports import SSETransport

    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "mcp"))
    from main import app

    read = issue(client)["apiKey"]
    key = issue(client, write_access=True)
    write = key["apiKey"]
    key_url = f"/api/v1/mcp/{key['id']}"
    read_tools = {
        "get_mona_devices",
        "get_device_metrics",
        "get_mona_anomalies",
        "get_anomaly_context",
        "get_similar_anomalies",
        "get_agent_reports",
        "get_mona_health",
        "get_prometheus_targets",
        "get_task_status",
        "get_model_info",
        "list_models",
    }
    device = {"ip": "192.0.2.1", "name": "mcp-test"}
    writes = {
        "add_mona_device": device,
        "remove_mona_device": {"ip": device["ip"]},
        "train_anomaly_model": {},
        "activate_model": {"model_id": 1},
        "deactivate_model": {},
    }
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}/sse"
        server = uvicorn.Server(uvicorn.Config(app, log_level="error"))
        task = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            async with asyncio.timeout(10):
                while not server.started:
                    if task.done():
                        await task
                    await asyncio.sleep(0.01)
            async with httpx2.AsyncClient() as http:
                assert (await http.get(url)).status_code == 401
                invalid = {"Authorization": "Bearer invalid"}
                assert (await http.get(url, headers=invalid)).status_code == 401
                # SSE has separate requests for receiving and sending messages.
                temporary = issue(client)
                headers = {"Authorization": f"Bearer {temporary['apiKey']}"}
                async with http.stream("GET", url, headers=headers) as stream:
                    assert stream.status_code == 200
                    async for line in stream.aiter_lines():
                        if line.startswith("data:"):
                            endpoint = stream.url.join(
                                line.removeprefix("data:").strip()
                            )
                            break
                    else:
                        pytest.fail("Missing SSE message endpoint")
                    response = await http.post(
                        endpoint,
                        headers={"Authorization": f"Bearer {read}"},
                        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                    )
                    assert response.status_code == 404
                    revoke = f"/api/v1/mcp/{temporary['id']}/revoke"
                    assert client.post(revoke).status_code == 200
                    assert (
                        await http.post(endpoint, headers=headers)
                    ).status_code == 401
                    async with http.stream("GET", url, headers=headers) as retry:
                        assert retry.status_code == 401

                expired = issue(client)
                row = db_session.get(ApiKey, expired["id"])
                row.expires_at = datetime.now(UTC) - timedelta(seconds=1)
                db_session.commit()
                headers = {"Authorization": f"Bearer {expired['apiKey']}"}
                async with http.stream("GET", url, headers=headers) as stream:
                    assert stream.status_code == 401
                assert row.last_used_at is None
                assert client.get("/api/v1/mcp").json()[0]["status"] == "expired"
                assert (
                    client.patch(
                        f"/api/v1/mcp/{row.id}", json={"write_access": True}
                    ).status_code
                    == 409
                )

            async with (
                fastmcp.Client(SSETransport(url, auth=read)) as reader,
                fastmcp.Client(SSETransport(url, auth=write)) as writer,
            ):
                assert {t.name for t in await reader.list_tools()} == read_tools
                assert {
                    t.name for t in await writer.list_tools()
                } == read_tools | writes.keys()
                assert await reader.list_prompts()
                assert await reader.list_resources()
                await reader.call_tool("get_mona_devices", {})
                await check_investigation_tools(reader, db_session)
                for name, args in writes.items():
                    result = await reader.call_tool(name, args, raise_on_error=False)
                    assert result.is_error
                assert not mock_celery["send_task_calls"]
                assert db_session.query(Device).count() == 0
                used = db_session.get(ApiKey, key["id"]).last_used_at
                assert used is not None
                assert client.patch(key_url, json={"write_access": False}).is_success
                denied = await writer.call_tool(
                    "add_mona_device", device, raise_on_error=False
                )
                assert denied.is_error
                assert {t.name for t in await writer.list_tools()} == read_tools
                assert db_session.query(Device).count() == 0
                assert client.patch(key_url, json={"write_access": True}).is_success
                await writer.call_tool("add_mona_device", device)
                assert db_session.query(Device).count() == 1
                await writer.call_tool(
                    "remove_mona_device", writes["remove_mona_device"]
                )
                assert db_session.query(Device).count() == 0
                db_session.expire_all()
                assert db_session.get(ApiKey, key["id"]).last_used_at == used
        finally:
            server.should_exit = True
            await task


async def check_investigation_tools(reader, db):
    fields = dict(device="host", cpu=80, ram=55, timestamp=datetime.now(UTC))
    metric = Metric(**fields)
    db.add(metric)
    db.flush()
    event = Anomaly(**fields, metric_id=metric.id, reason="CPU", score=0.8)
    db.add(event)
    db.flush()
    db.add(
        AgentAnalysis(
            anomaly_id=event.id,
            agent_id=uuid4(),
            agent_name="Test",
            provider="codex",
            response="Saved analysis",
        )
    )
    db.commit()

    async def read(tool, **args):
        result = await reader.call_tool(tool, args)
        return json.loads(result.content[0].text)

    context = await read("get_anomaly_context", anomaly_id=event.id)
    assert context["anomaly"]["id"] == event.id
    matches = await read("get_similar_anomalies", anomaly_id=event.id)
    assert matches["data"] == []
    reports = await read("get_agent_reports", anomaly_id=event.id)
    assert reports["items"][0]["response"] == "Saved analysis"
    timestamp = context["anomaly"]["timestamp"]
    metrics = await read(
        "get_device_metrics",
        device="host",
        mode="summary",
        start_time=timestamp,
        end_time=timestamp,
    )
    assert metrics["summary"]["count"] == 1
