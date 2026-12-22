import asyncio
import hashlib
import socket
from pathlib import Path

import httpx2
import pytest

from mona_core.db import ApiKey, Device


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


def test_only_admin_can_issue_key(client, mock_user_auth):
    body = {"name": "Test", "write_access": True}
    assert client.post("/api/v1/mcp", json=body).status_code == 403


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
    write = issue(client, write_access=True)["apiKey"]
    read_tools = {
        "get_mona_devices",
        "get_device_metrics",
        "get_mona_anomalies",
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
                async with http.stream(
                    "GET", url, headers={"Authorization": f"Bearer {write}"}
                ) as stream:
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
                for name, args in writes.items():
                    result = await reader.call_tool(name, args, raise_on_error=False)
                    assert result.is_error
                assert not mock_celery["send_task_calls"]
                assert db_session.query(Device).count() == 0
                await writer.call_tool("add_mona_device", device)
                assert db_session.query(Device).count() == 1
                await writer.call_tool(
                    "remove_mona_device", writes["remove_mona_device"]
                )
                assert db_session.query(Device).count() == 0
        finally:
            server.should_exit = True
            await task
