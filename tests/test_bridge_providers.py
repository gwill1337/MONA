import json
import os
import shutil
import subprocess
from pathlib import Path
from subprocess import CompletedProcess
from uuid import uuid4

import pytest

from bridge import permissions, providers, runner


def restricted(mcp=True):
    return dict(
        profile=permissions.Profile(
            "restricted",
            None,
            ("mona",) if mcp else (),
            "test",
            transports='{"mona":{}}' if mcp else "{}",
        ),
        current=lambda: True,
    )


@pytest.mark.parametrize(
    ("provider", "executable", "flags", "result"),
    [
        (
            "claude-code",
            "claude",
            ["-p", "--permission-mode", "dontAsk", "mcp__mona__*"],
            '{"result":"## Report"}',
        ),
        (
            "github-copilot",
            "copilot",
            ["--silent", "--no-ask-user", "--allow-tool=mona"],
            "## Report",
        ),
        (
            "antigravity",
            "agy",
            ["--input-format", "stream-json"],
            '{"event":"init"}\n{"event":"result","result":{"status":"SUCCESS","response":"## Report"}}',
        ),
        (
            "opencode",
            "opencode",
            ["run", "--agent", "plan"],
            '{"type":"step_start"}\n{"type":"text","part":{"text":"## Report"}}',
        ),
    ],
)
def test_other_clis(
    simulated_cli, monkeypatch, tmp_path, provider, executable, flags, result
):
    from pathlib import Path

    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    prompt = "Привет & %PATH% | test"
    agent = dict(
        provider=provider,
        model="vendor/model",
        prompt=prompt,
        settings=dict(
            reasoning_effort="high", output="both", output_directory=str(tmp_path)
        ),
    )
    log = []

    def run(args, **kwargs):
        assert args[0] == executable
        assert all(flag in args for flag in flags)
        model = "vendor/model#high" if provider == "opencode" else "vendor/model"
        assert args[args.index("--model") + 1] == model
        if provider not in ("cursor", "opencode"):
            assert args[args.index("--effort") + 1] == "high"
        assert not kwargs.get("shell")
        assert prompt not in " ".join(args)
        data = kwargs["input"].decode()
        if provider == "antigravity":
            data = json.loads(data)["message"]["content"]
        if provider == "opencode":
            config = json.loads(Path(kwargs["env"]["OPENCODE_CONFIG"]).read_text())
            rules = config["agents"]["plan"]["permissions"]
            assert rules[0]["effect"] == "deny"
            assert rules[1] == {"action": "mona_*", "resource": "*", "effect": "allow"}
        assert prompt in data and '"id": 27' in data
        return CompletedProcess(args, 0, stdout=result.encode())

    monkeypatch.setattr(shutil, "which", lambda cmd: cmd)
    monkeypatch.setattr(subprocess, "run", run)
    runner.RUNNERS[provider](
        providers.cli_path(provider, None),
        agent,
        {"id": 27},
        False,
        log.append,
        **restricted(),
    )
    assert log[0] == "## Report"
    [file] = tmp_path.glob("*.md")
    assert file.read_text(encoding="utf-8") == "## Report\n"
    assert str(file) in log[-1]


@pytest.mark.parametrize("mode", ["markdown", "both", "chat"])
def test_codex_report_output(monkeypatch, tmp_path, mode):
    from pathlib import Path

    calls, log = [], []
    answer = "## Нагрузка CPU\n\n- 99%"
    events = [
        dict(type="thread.started", thread_id=str(uuid4())),
        dict(type="item.completed", item=dict(type="agent_message", text="Progress")),
        dict(
            type="item.completed",
            item=dict(type="mcp_tool_call", tool="tool", status="done"),
        ),
        dict(type="item.completed", item=dict(type="agent_message", text=answer)),
        dict(type="turn.completed"),
    ]

    def run(args, **kwargs):
        assert "--ignore-user-config" in args
        assert kwargs["input"].startswith(runner.OFFLINE_PROMPT.encode())
        return CompletedProcess(
            args, 0, stdout=b"\n".join(json.dumps(e).encode() for e in events)
        )

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(runner, "open_session", lambda *args: calls.append(args))
    agent = dict(
        provider="codex",
        settings=dict(output=mode, open_in_chat=True, use_mona_mcp=False),
    )
    for _ in range(2):
        runner.run_agent(
            "codex", agent, {"id": 3}, True, log.append, **restricted(False)
        )
    assert (answer in log) == (mode != "markdown")
    assert bool(calls) == (mode != "markdown")
    reports = list((tmp_path / "MONA" / "reports").glob("*.md"))
    assert len(reports) == (0 if mode == "chat" else 2)
    assert all(p.read_text(encoding="utf-8") == answer + "\n" for p in reports)
    if mode == "markdown":
        assert all(line.startswith("Markdown: ") for line in log)


@pytest.mark.parametrize("provider", ["claude-code", "opencode"])
def test_desktop_session(simulated_cli, monkeypatch, tmp_path, provider):
    from pathlib import Path

    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    uid = str(uuid4())
    reply = (
        {"result": "report", "session_id": uid}
        if provider == "claude-code"
        else {"type": "text", "part": {"text": "report", "sessionID": "ses_123"}}
    )
    calls, log = [], []

    def run(args, **kwargs):
        if "input" in kwargs:
            return CompletedProcess(args, 0, stdout=json.dumps(reply).encode())
        calls.append(args)
        raise OSError("missing app")

    def launch(uri):
        calls.append([uri])
        raise OSError("missing app")

    monkeypatch.setattr(os, "startfile", launch, raising=False)
    monkeypatch.setattr(subprocess, "run", run)
    agent = dict(provider=provider, settings=dict(output="both", open_in_chat=True))
    runner.run_agent("cli", agent, {"id": 2}, False, log.append, **restricted())
    assert len(calls) == 1
    if provider == "claude-code":
        assert calls[0] == ["cli", "--desktop", "--resume", uid]
        reply["session_id"] = "invalid & echo"
    else:
        assert calls[0][-1] == "opencode://session/ses_123"
        reply["part"].pop("sessionID")
    assert "report" in log and "Could not open chat: OSError" in log
    runner.run_agent("cli", agent, {"id": 3}, False, log.append, **restricted())
    assert len(calls) == 1
    assert len(list((tmp_path / "MONA/reports").glob("*.md"))) == 2


@pytest.mark.parametrize(
    ("provider", "flag", "model"),
    [
        ("opencode", "models", "vendor/demo"),
        ("antigravity", "models", "gemini-demo"),
        ("cursor", "--list-models", "composer-demo"),
    ],
)
def test_cli_model_catalog(monkeypatch, provider, flag, model):
    import asyncio

    def run(args, **kwargs):
        assert args == ["test-cli", flag]
        assert kwargs["timeout"] == 12
        output = f"Available models:\n\x1b[32m{model}\x1b[0m - Friendly name\n{model}\n"
        return CompletedProcess(args, 0, stdout=output)

    monkeypatch.setattr(subprocess, "run", run)
    assert asyncio.run(providers.MODEL_LOADERS[provider]("test-cli")) == [model]


@pytest.mark.parametrize(
    ("provider", "result"),
    [
        (
            "antigravity",
            b'{"event":"result","result":{"status":"ERROR","response":"bad"}}',
        ),
        ("claude-code", b'{"is_error":true,"result":"bad"}'),
        ("opencode", b'{"type":"error"}'),
        ("github-copilot", b""),
    ],
)
def test_failed_cli_creates_no_file(
    simulated_cli, monkeypatch, tmp_path, provider, result
):
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *a, **kw: CompletedProcess([], 0, stdout=result),
    )
    agent = {
        "provider": provider,
        "settings": {"output": "markdown", "output_directory": str(tmp_path)},
    }
    with pytest.raises(RuntimeError):
        runner.run_agent("agent", agent, {"id": 7}, False, print, **restricted())
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    "provider", ["claude-code", "antigravity", "github-copilot", "opencode"]
)
def test_documented_offline_controls(simulated_cli, monkeypatch, provider, tmp_path):
    calls = []

    def run(args, **kwargs):
        if provider == "claude-code":
            config = json.loads(Path(args[args.index("--mcp-config") + 1]).read_text())
            assert "--strict-mcp-config" in args and config["mcpServers"] == {}
            assert args[args.index("--tools") + 1] == ""
        elif provider == "antigravity":
            config = json.loads(Path(args[args.index("--settings") + 1]).read_text())
            assert {"command(*)", "read_file(*)", "write_file(*)", "mcp(*)"} <= set(
                config["permissions"]["deny"]
            )
        elif provider == "github-copilot":
            config = json.loads(
                (Path(kwargs["env"]["COPILOT_HOME"]) / "mcp-config.json").read_text()
            )
            assert (
                "--disable-mcp-server=computer-use" in args
                and "--deny-tool=read" in args
            )
            assert config["mcpServers"] == {}
        else:
            config = json.loads(Path(kwargs["env"]["OPENCODE_CONFIG"]).read_text())
            assert config["agents"]["plan"]["permissions"] == [
                dict(action="*", resource="*", effect="deny")
            ]
        calls.append(args)
        return CompletedProcess(args, 1, stdout=b"", stderr=b"secret")

    monkeypatch.setattr(subprocess, "run", run)
    profile = permissions.verify_cli(
        provider, "cli", permissions.Profile("restricted", None, (), "test")
    )
    with pytest.raises(RuntimeError, match="exit 1"):
        runner.analyze(
            "cli",
            b"{}",
            False,
            None,
            None,
            provider=provider,
            mcp=False,
            show=False,
            profile=profile,
            current=lambda: True,
        )
    assert len(calls) == 1
