import argparse
import json
import os
import shutil
import subprocess
import sys
from threading import Event
from uuid import uuid4

import httpx2
import pytest

from bridge import cli, discovery, permissions, providers, runner
from bridge import monitor as monitoring


@pytest.mark.parametrize("mode", ["create", "quit", "flag", "uuid"])
def test_bridge_login_menu(monkeypatch, capsys, mode):
    agent_id = uuid4()
    argv = ["bridge", "http://localhost:30080"]
    answers = ["demo"]
    if mode == "flag":
        argv.extend(["--agent", str(agent_id)])
    elif mode == "quit":
        answers.append("4")
    elif mode == "uuid":
        answers.extend(["1", "1", "invalid", str(agent_id), "2", "1", "2", "1", "4"])
    else:
        answers.extend(["1", "2", "1", "Demo", "1", "Check RAM", "y", "3", "1", "4"])
    agents = []
    polled = []
    started = Event()

    async def models(_codex):
        return ["other", "gpt-6-luna"]

    def monitor(client, codex, args):
        polled.append((args.agent, args.after_id))
        if mode != "flag":
            args.monitor.log(f"Watching {args.agent}")
            started.set()

    def handle(request):
        if request.url.path == "/api/v1/auth/login":
            return httpx2.Response(200, headers={"Set-Cookie": "user_session=test"})
        if request.url.path == f"/api/v1/integrations/agents/{agent_id}":
            agents.append(
                dict(
                    id=str(agent_id),
                    provider="codex",
                    name="Demo",
                    model=None,
                    enabled=True,
                )
            )
            return httpx2.Response(200, json={"provider": "codex", "enabled": True})
        assert request.url.path == "/api/v1/integrations/agents"
        if request.method == "POST":
            agent = {**json.loads(request.content), "id": str(agent_id)}
            agents.append(agent)
            return httpx2.Response(201, json=agent)
        if agents:
            assert started.wait(1)
        return httpx2.Response(200, json=agents)

    client = httpx2.Client(
        base_url=argv[1] + "/api/v1/", transport=httpx2.MockTransport(handle)
    )
    monkeypatch.setattr(httpx2, "Client", lambda **kwargs: client)
    monkeypatch.setattr(sys, "argv", argv)
    monkeypatch.setattr(shutil, "which", lambda _: "codex")
    monkeypatch.setattr(cli, "getpass", lambda _: "test")
    monkeypatch.setattr("builtins.input", lambda _: answers.pop(0))
    monkeypatch.setitem(providers.MODEL_LOADERS, "codex", models)
    monkeypatch.setattr(cli, "poll", monitor)
    monkeypatch.setattr(discovery, "poll", monitor)
    cli.main()
    assert not answers
    output = capsys.readouterr().out
    if mode in ("uuid", "create"):
        assert "Agent successfully added" in output
    assert polled == ([] if mode == "quit" else [(agent_id, None)])
    if mode == "uuid":
        assert output.count(f"Watching {agent_id}") == 2
    if mode == "create":
        assert "Connected agents" in output and "connecting" in output
        assert agents[0]["model"] == "gpt-6-luna"
        assert agents[0]["enabled"] and agents[0]["prompt"] == "Check RAM"


@pytest.mark.parametrize("available", [True, False])
def test_manual_model(monkeypatch, available):
    async def models(_codex):
        if not available:
            raise TimeoutError
        return ["first"]

    answers = iter(["2" if available else "1", "bad id", "custom-model"])
    monkeypatch.setitem(providers.MODEL_LOADERS, "codex", models)
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    assert cli.choose_model("codex", "codex") == "custom-model"


def test_escape_leaves_monitor_running(monkeypatch, capsys):
    monitor = monitoring.Monitor(uuid4(), Event())
    monitor.log("Anomaly #1")
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(cli, "read_key", lambda **kwargs: "\x1b")
    monitor.view(cli.escape_pressed)
    assert not monitor.stop.is_set()
    assert "Anomaly #1" in capsys.readouterr().out


@pytest.mark.parametrize(
    "provider",
    ["antigravity", "claude-code", "opencode", "github-copilot", "cursor"],
)
def test_create_without_codex(monkeypatch, capsys, provider):
    agent_id = uuid4()
    number = list(providers.PROVIDERS).index(provider) + 1
    answers = iter([str(number), "Demo", "1", "vendor/model", "", "n"])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))

    def handle(request):
        data = json.loads(request.content)
        assert data["provider"] == provider
        assert data["model"] == "vendor/model"
        assert data["settings"] == (
            {"permissions": "read-only", "use_mona_mcp": False}
            if provider == "cursor"
            else {}
        )
        return httpx2.Response(201, json={"id": str(agent_id)})

    with httpx2.Client(
        base_url="https://test", transport=httpx2.MockTransport(handle)
    ) as client:
        assert cli.add_agent(client, None) is None
    output = capsys.readouterr().out
    assert "Could not parse models for this agent." in output
    assert "1. Use custom" in output
    assert "Webhook" not in output
    assert "Custom Agent" not in output


@pytest.mark.skipif(os.name != "nt", reason="Windows console")
def test_windows_escape_when_disabled(monkeypatch, capsys):
    import msvcrt

    monitor = monitoring.Monitor(uuid4(), Event())
    monitor.status = "Agent disabled"
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(msvcrt, "getwch", lambda: "\x1b")
    monkeypatch.setattr(msvcrt, "kbhit", lambda: True)
    monkeypatch.setattr(monitoring, "sleep", lambda _: pytest.fail("Escape ignored"))
    monitor.view(cli.escape_pressed)
    assert not monitor.stop.is_set()


@pytest.mark.parametrize(
    ("keys", "expected"),
    [(["down", "\r"], 2), (["up", "\r"], 3), (["2", "\r"], 2), (["\x1b"], 0)],
)
def test_arrow_menu(monkeypatch, capsys, keys, expected):
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    monkeypatch.setattr(cli, "read_key", lambda: keys.pop(0))
    monkeypatch.setenv("TERM", "xterm")
    assert cli.select_option("Menu", ["Add", "Wait", "Quit"]) == expected
    output = capsys.readouterr().out
    assert f"❯ {expected or 1}." in output
    assert output.endswith("\033[?25h")


@pytest.mark.parametrize("stage", ["poll", "analysis"])
def test_ctrl_c_stops_bridge(monkeypatch, capsys, stage):
    def interrupt(*args, **kwargs):
        raise KeyboardInterrupt

    def run():
        if stage == "poll":
            with httpx2.Client(transport=httpx2.MockTransport(interrupt)) as client:
                monitoring.wait_for_episode(client, "https://test/poll", {})
        else:
            runner.analyze(
                "codex",
                b"{}",
                False,
                None,
                None,
                profile=permissions.Profile("restricted", None, ("mona",), "test"),
                current=lambda: True,
            )

    monkeypatch.setattr(cli, "main", run)
    monkeypatch.setattr(subprocess, "run", interrupt)
    cli.cli()
    output = capsys.readouterr()
    assert "MONA Bridge stopped." in output.out
    assert not output.err


def test_disabled_manual_uuid(monkeypatch, capsys):
    uid = uuid4()

    def handle(request):
        assert request.url.path.endswith(str(uid))
        return httpx2.Response(
            200, json=dict(id=str(uid), provider="codex", enabled=False)
        )

    monkeypatch.setattr("builtins.input", lambda _: str(uid))
    with httpx2.Client(
        base_url="https://test", transport=httpx2.MockTransport(handle)
    ) as client:
        assert cli.use_uuid(client) is None
        monitoring.poll(client, "codex", argparse.Namespace(agent=uid, after_id=0))
    assert capsys.readouterr().out.lower().count("disabled") == 2
