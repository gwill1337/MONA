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


def test_locked_workdir_preserves_markdown(tmp_path, monkeypatch):
    log = []
    calls = []
    cleanup = runner.TemporaryDirectory.cleanup

    def locked(directory):
        cleanup(directory)
        raise PermissionError("locked directory")

    def run(args, **kwargs):
        calls.append(args)
        return CompletedProcess(
            args,
            0,
            stdout=(
                b'{"type":"item.completed","item":{"type":"agent_message","text":"Report"}}\n'
                b'{"type":"turn.completed"}\n'
            ),
        )

    monkeypatch.setattr(runner.TemporaryDirectory, "cleanup", locked)
    monkeypatch.setattr(runner.subprocess, "run", run)
    agent = dict(
        provider="codex",
        settings=dict(
            output="markdown", use_mona_mcp=False, output_directory=str(tmp_path)
        ),
    )
    runner.run_agent("codex", agent, {"id": 18}, False, log.append, **restricted(False))
    assert len(calls) == 1
    [report] = tmp_path.glob("anomaly-18-*.md")
    assert report.read_text() == "Report\n"
    assert any("cleanup" in line for line in log)


def test_markdown_write_denied_identifies_destination(monkeypatch, tmp_path):
    def denied(*args, **kwargs):
        raise PermissionError

    monkeypatch.setattr(runner, "analyze", lambda *a, **kw: "Report")
    monkeypatch.setattr(runner, "NamedTemporaryFile", denied)
    agent = dict(
        provider="codex",
        settings=dict(output="markdown", output_directory=str(tmp_path)),
    )
    with pytest.raises(
        permissions.ProfileError, match="Markdown write denied"
    ) as error:
        runner.run_agent("codex", agent, {"id": 18}, False, print, **restricted())
    assert str(tmp_path) in str(error.value)


@pytest.mark.parametrize("provider", ["codex", "claude-code", "antigravity"])
@pytest.mark.parametrize("mode", ["restricted", "read-only", "full-access"])
def test_native_permissions(provider, mode, simulated_cli, tmp_path):
    profile = permissions.verify_cli(
        provider, "cli", permissions.Profile(mode, None, (), "test")
    )
    args = providers.command(provider, "cli", None, None, False, profile)
    full = mode == "full-access"
    restricted_mode = mode == "restricted"
    if provider == "codex":
        assert args[args.index("--sandbox") + 1] == (
            "danger-full-access" if full else "read-only"
        )
        assert args[args.index("shell_tool") - 1] == (
            "--disable" if restricted_mode else "--enable"
        )
        assert "--ignore-user-config" in args
    elif provider == "claude-code":
        tools = args[args.index("--tools") + 1]
        assert args[args.index("--permission-mode") + 1] == "dontAsk"
        assert "--strict-mcp-config" in args
        if full:
            assert {"Write", "Edit", "Bash"} <= set(tools.split(","))
        else:
            assert tools == ("" if restricted_mode else "Read,Glob,Grep")
    else:
        providers.antigravity.prepare(args, profile, tmp_path, b"{}")
        rules = json.loads(Path(args[args.index("--settings") + 1]).read_text())[
            "permissions"
        ]
        assert ("--mode" in args) == (not full)
        assert "mcp(*)" in rules["deny"]
        assert ("read_file(*)" in rules["deny"]) == restricted_mode
        for rule in ("command(*)", "write_file(*)"):
            assert rule in rules["allow" if full else "deny"]


@pytest.mark.parametrize("mode", providers.MODES)
def test_opencode_and_copilot_modes(mode, simulated_cli, tmp_path, monkeypatch):
    profile = permissions.Profile(mode, tmp_path, (), "test")
    for name in ("opencode", "github-copilot"):
        permissions.verify_cli(name, "cli", profile)
    args = providers.command("github-copilot", "cli", None, None, False, profile)
    full = mode == "full-access"
    assert ("--allow-tool=shell,write" if full else "--deny-tool=shell,write") in args
    assert ("--deny-tool=read" in args) == (mode == "restricted")
    args = providers.command("opencode", "cli", None, None, False, profile)
    selected = args[args.index("--agent") + 1]
    assert selected == ("build" if full else "plan")

    def inspect(args, **kwargs):
        assert args == ["cli", "debug", "config"]
        return CompletedProcess(
            args, 0, stdout=Path(kwargs["env"]["OPENCODE_CONFIG"]).read_bytes()
        )

    monkeypatch.setattr(subprocess, "run", inspect)
    env = providers.opencode.environment(profile, tmp_path, tmp_path, "cli")
    rules = json.loads(Path(env["OPENCODE_CONFIG"]).read_text())["agents"][selected][
        "permissions"
    ]
    assert rules[0]["effect"] == "deny"
    allowed = {rule["action"] for rule in rules if rule["effect"] == "allow"}
    assert ("read" in allowed) == (mode != "restricted")
    assert ("shell" in allowed) == ("edit" in allowed) == full


def test_cursor_permissions(monkeypatch, tmp_path):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.delenv("CURSOR_CONFIG_DIR", raising=False)
    help_text = "--print --output-format --mode ask"
    monkeypatch.setattr(permissions, "inspect_cli", lambda *_: help_text)
    assert permissions.available_modes("cursor", "cli") == ("read-only",)
    help_text += " --force"
    for mode in ("read-only", "full-access"):
        profile = permissions.Profile(mode, tmp_path, (), "test")
        permissions.verify_cli("cursor", "cli", profile)
        args = providers.command("cursor", "cli", None, None, False, profile)
        assert ("--force" in args) == (mode == "full-access")
        assert ("--mode=ask" in args) == (mode == "read-only")
        assert runner.parse_reply("cursor", b'{"result":"ok"}', print) == ("ok", None)
    with pytest.raises(permissions.ProfileError, match="MCP"):
        permissions.verify_cli(
            "cursor", "cli", permissions.Profile("read-only", None, ("mona",), "test")
        )
    (tmp_path / ".cursor").mkdir()
    (tmp_path / ".cursor/mcp.json").write_text('{"mcpServers":{"other":{}}}')
    with pytest.raises(permissions.ProfileError, match="MCP"):
        permissions.verify_cli("cursor", "cli", profile)
