import argparse
import json
import shutil
import subprocess
import sys
from subprocess import CompletedProcess
from threading import Event
from uuid import uuid4

import httpx2
import pytest

from bridge import cli, discovery, permissions, providers, runner
from bridge import monitor as monitoring


def test_bridge_uses_latest_model_and_prompt_for_each_episode(
    simulated_cli, monkeypatch, capsys
):
    agent_id = uuid4()
    path = f"/integrations/agents/{agent_id}"
    agent = {
        "provider": "codex",
        "id": str(agent_id),
        "model": "first",
        "enabled": True,
        "settings": {"reasoning_effort": "low", "open_in_chat": False},
    }
    calls = []
    prompts = ['Compare "CPU" & RAM.\nОтветь кратко.', "Focus on RAM."]

    async def models(_codex):
        return ["first", "second"]

    def handle(request):
        if request.url.path == path:
            return httpx2.Response(200, json=agent)
        if request.url.path == path + "/models":
            assert request.method == "PUT"
            assert json.loads(request.content) == {
                "models": ["first", "second"],
                "permissions": ["restricted", "read-only", "full-access"],
            }
            return httpx2.Response(204)
        assert request.url.path == path + "/poll"
        after = request.url.params.get("after")
        if after is None:
            return httpx2.Response(204, headers={"X-Cursor": "5"})
        if after == "7":
            raise KeyboardInterrupt
        assert after in ("5", "6")
        agent["model"] = "first" if after == "5" else "second"
        agent["prompt"] = prompts[int(after) - 5]
        return httpx2.Response(200, json={"id": int(after) + 1, "agent": agent})

    def run(args, **kwargs):
        assert args[-1] == "-"
        assert all(prompts[len(calls)] not in arg for arg in args)
        text = kwargs["input"].decode()
        assert text.startswith(runner.PROMPT)
        assert json.loads(text.removeprefix(runner.PROMPT)) == {
            "instructions": prompts[len(calls)],
            "idempotency_key": f"https://test|{agent_id}|{len(calls) + 6}",
            "anomaly": {"id": len(calls) + 6},
        }
        assert "model_reasoning_effort=low" in args
        assert "mcp_servers.mona.default_tools_approval_mode=approve" in args
        assert args[args.index("--sandbox") + 1] == "read-only"
        calls.append(args[args.index("--model") + 1])
        return CompletedProcess(args, 0, stdout=b'{"type":"turn.completed"}\n')

    monkeypatch.setitem(providers.MODEL_LOADERS, "codex", models)
    monkeypatch.setattr(subprocess, "run", run)
    args = argparse.Namespace(agent=agent_id, after_id=None, open_chat=False)
    with httpx2.Client(
        base_url="https://test", transport=httpx2.MockTransport(handle)
    ) as client:
        with pytest.raises(KeyboardInterrupt):
            monitoring.poll(client, "codex", args)
    assert calls == ["first", "second"]
    assert "Thinking..." in capsys.readouterr().out


def test_main_menu_receives_anomaly_without_opening_view(simulated_cli, monkeypatch):
    agents = [
        dict(
            id=str(uuid4()),
            provider=p,
            enabled=enabled,
            model=model,
            settings={"reasoning_effort": "low", "open_in_chat": False},
        )
        for p, enabled, model in [
            ("codex", True, "one"),
            ("codex", False, "off"),
            ("custom", True, "custom"),
            ("codex", True, "two"),
            ("webhook", True, "ignored"),
        ]
    ]
    calls = []
    received = {a["model"]: Event() for a in agents if a["provider"] != "webhook"}
    release = Event()

    def handle(request):
        if request.url.path.endswith("/agents"):
            assert request.url.params["enabled"] == "true"
            return httpx2.Response(200, json=agents)
        agent = next(a for a in agents if a["id"] in request.url.path)
        if request.url.path.endswith("/poll"):
            if not agent["enabled"]:
                received["off"].set()
                return httpx2.Response(409)
            if request.url.params.get("after") == "8":
                received[agent["model"]].set()
                release.wait(2)
                return httpx2.Response(204, headers={"X-Cursor": "8"})
            return httpx2.Response(200, json={"id": 8, "agent": agent})
        if request.method == "PUT":
            return httpx2.Response(204)
        return httpx2.Response(200, json=agent)

    def select(title, options):
        assert title == "MONA Bridge"
        assert all(received[key].wait(2) for key in ("one", "two"))
        assert not received["custom"].is_set()
        assert not received["off"].is_set()
        return 4

    async def models(_):
        return ["one", "two"]

    monkeypatch.setattr(cli, "select_option", select)
    monkeypatch.setitem(providers.MODEL_LOADERS, "codex", models)
    monkeypatch.setattr(
        runner,
        "analyze",
        lambda cmd, data, chat, model, effort, **kw: calls.append(model),
    )
    args = argparse.Namespace(agent=None, after_id=None, open_chat=False)
    with httpx2.Client(
        base_url="https://test", transport=httpx2.MockTransport(handle)
    ) as client:
        try:
            cli.menu(client, "codex", args)
        finally:
            release.set()
    assert sorted(calls) == ["one", "two"]


def test_background_runner_continues_after_escape(monkeypatch, capsys):
    agent_id = uuid4()
    agent = dict(
        id=str(agent_id), provider="demo", model="demo", name="Demo", enabled=True
    )
    first, escaped, second, release = Event(), Event(), Event(), Event()
    calls = []
    choices = iter([2, 1, 2, 1, 4])

    def handle(request):
        if request.url.path.endswith("/agents"):
            return httpx2.Response(200, json=[agent])
        if not request.url.path.endswith("/poll"):
            return httpx2.Response(200, json=agent)
        cursor = request.url.params.get("after")
        if cursor == "1":
            first.set()
            assert escaped.wait(2)
        elif cursor == "2":
            second.set()
            release.wait(3)
            return httpx2.Response(204, headers={"X-Cursor": "2"})
        return httpx2.Response(200, json={"id": 2 if cursor else 1, "agent": agent})

    def run(executable, config, episode, open_chat, emit, **kwargs):
        calls.append(episode["id"])
        emit(f"Report {episode['id']}")

    def select(title, options):
        if title == "MONA Bridge":
            if not first.is_set():
                assert first.wait(2)
            else:
                escaped.set()
                assert second.wait(2)
        return next(choices)

    monkeypatch.setattr(cli, "select_option", select)
    monkeypatch.setattr(cli, "escape_pressed", lambda: True)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setitem(providers.COMMANDS, "demo", ("demo-cli",))
    monkeypatch.setitem(runner.RUNNERS, "demo", run)
    monkeypatch.setitem(permissions.SUPPORTED, "demo", ("restricted",))
    monkeypatch.setattr(monitoring, "verify_cli", lambda p, e, profile: profile)
    monkeypatch.setattr(shutil, "which", lambda name: "demo-cli")
    args = argparse.Namespace(agent=None, after_id=None, open_chat=False)
    with httpx2.Client(
        base_url="https://test", transport=httpx2.MockTransport(handle)
    ) as client:
        try:
            cli.menu(client, None, args)
        finally:
            release.set()
    assert calls == [1, 2]
    output = capsys.readouterr().out
    assert "Report 1" in output and "Report 2" in output


def test_discovery_reconciles_only_complete_pages(monkeypatch):
    first, second, extra = (uuid4() for _ in range(3))
    available = [first, second]
    started = []
    pages = []

    def handle(request):
        params = request.url.params
        assert params["enabled"] == "true" and params["limit"] == "1000"
        pages.append(int(params["offset"]))
        if pages[-1]:
            return httpx2.Response(503)
        return httpx2.Response(
            200,
            json=[
                dict(id=str(uid), enabled=True, model=None, provider="codex")
                for uid in available
            ],
        )

    monkeypatch.setattr(
        discovery, "start_thread", lambda fn, monitor: started.append(monitor)
    )
    with httpx2.Client(
        base_url="https://test", transport=httpx2.MockTransport(handle)
    ) as client:
        registry = discovery.Discovery(client, None, argparse.Namespace(after_id=None))
        assert set(registry.sync_agents()) == {first, second}
        available[:] = [extra] * 1000
        assert set(registry.sync_agents()) == {first, second}
        assert pages == [0, 0, 1000]
        assert len(started) == 2 and all(not m.stop.is_set() for m in started)
        available[:] = [second]
        assert set(registry.sync_agents()) == {second}
        assert started[0].stop.is_set() and not started[1].stop.is_set()
        available.append(first)
        registry.sync_agents()
        registry.sync_agents()
        assert [m.agent_id for m in started] == [first, second, first]
        assert not started[-1].stop.is_set()
        registry.close()


@pytest.mark.parametrize("status", [404, 409])
def test_poll_stops_and_restarts_at_head(status):
    uid = uuid4()
    agent = dict(id=str(uid), provider="codex", model=None, enabled=True)
    cursors = []

    def handle(request):
        if request.url.path.endswith("/poll"):
            cursors.append(request.url.params.get("after"))
            return httpx2.Response(status)
        return httpx2.Response(200, json=agent)

    with httpx2.Client(
        base_url="https://test", transport=httpx2.MockTransport(handle)
    ) as client:
        for after in [3, None]:
            monitor = monitoring.Monitor(uid, Event())
            args = argparse.Namespace(agent=uid, after_id=after, monitor=monitor)
            monitoring.poll(client, None, args)
            assert monitor.stop.is_set()
    assert cursors == ["3", None]
