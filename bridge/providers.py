"""Registered CLI commands, model catalogs and argument validation."""

import asyncio
import json
import re
import shutil
import subprocess
from collections.abc import Callable, Coroutine
from functools import partial
from itertools import count
from tempfile import TemporaryDirectory

from .permissions import SUPPORTED, Profile, ProfileError, codex_limits

PROVIDERS = {
    "codex": "Codex",
    "antigravity": "Antigravity",
    "claude-code": "Claude Code",
    "opencode": "OpenCode",
    "github-copilot": "GitHub Copilot",
    "cursor": "Cursor Agent",
    "custom": "Custom Agent",
}
CODEX_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._:/+-]{0,199}")

MODEL_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._:/+#@,\[\]=-]{0,199}")


async def list_models(codex: str) -> list[str]:
    """Read all visible models via Codex JSON-RPC without starting a turn."""
    with TemporaryDirectory(prefix="mona-models-") as cwd:
        proc = await asyncio.create_subprocess_exec(
            codex,
            "app-server",
            cwd=cwd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            limit=2**20,
        )
        writer, reader = proc.stdin, proc.stdout
        if not writer or not reader:
            raise RuntimeError("Missing Codex stdio")

        ids = count(1)

        async def request(method, params):
            index = next(ids)
            writer.write(
                json.dumps(dict(id=index, method=method, params=params)).encode()
                + b"\n"
            )
            await writer.drain()
            async for line in reader:
                response = json.loads(line)
                if response.get("id") == index:
                    if "error" in response:
                        raise RuntimeError(f"Codex rejected {method}")
                    return response["result"]
            raise RuntimeError("Codex app-server closed the stream")

        try:
            async with asyncio.timeout(12):
                await request(
                    "initialize",
                    {"clientInfo": {"name": "mona_bridge", "version": "1.0"}},
                )
                writer.write(b'{"method":"initialized","params":{}}\n')
                models: list[str] = []
                params = {"includeHidden": False}
                while True:
                    page = await request("model/list", params)
                    models.extend(item["model"] for item in page["data"])
                    if not page.get("nextCursor"):
                        return list(dict.fromkeys(models))
                    params["cursor"] = page["nextCursor"]
        finally:
            writer.close()
            try:
                await asyncio.wait_for(proc.wait(), 2)
            except TimeoutError:
                proc.kill()
                await proc.wait()


# Only local, registered executables. Never run a command supplied by the server.
COMMANDS = {
    "codex": ("codex", "exec"),
    "claude-code": (
        "claude",
        "-p",
        "--output-format",
        "json",
        "--permission-mode",
        "dontAsk",
        "--tools",
        "",
    ),
    "antigravity": (
        "agy",
        "--mode",
        "plan",
        "--input-format",
        "stream-json",
        "--output-format",
        "stream-json",
    ),
    "opencode": (
        "opencode",
        "run",
        "--standalone",
        "--agent",
        "plan",
        "--format",
        "json",
    ),
    "github-copilot": (
        "copilot",
        "--silent",
        "--no-ask-user",
        "--disable-builtin-mcps",
        "--deny-tool=shell,write",
    ),
    "cursor": ("cursor-agent", "-p", "--mode=ask", "--output-format", "json"),
}


def command(provider, executable, model, effort, mcp, profile: Profile | None = None):
    # Windows may resolve .cmd launchers. Keep prompts on stdin and restrict argv.
    pattern = CODEX_ID if provider == "codex" else MODEL_ID
    if (model is not None and not pattern.fullmatch(model)) or (
        effort is not None and not CODEX_ID.fullmatch(effort)
    ):
        raise ProfileError("Invalid model ID or reasoning effort in agent settings.")
    if (
        profile is None
        or profile.mode not in SUPPORTED.get(provider, ())
        or mcp != ("mona" in profile.servers)
    ):
        raise ProfileError("Missing or incompatible local permission profile.")
    args = [executable, *COMMANDS[provider][1:]]
    if model:
        if provider == "opencode" and effort:
            model = f"{model.partition('#')[0]}#{effort}"
        args.extend(["--model", model])
    if effort and provider in ("claude-code", "antigravity", "github-copilot"):
        args.extend(["--effort", effort])
    if provider == "codex":
        if effort:
            args.extend(["-c", f"model_reasoning_effort={effort}"])
        args.extend(codex_limits(profile.mode))
        if not profile.servers:
            args.append("--ignore-user-config")
        else:
            for name in profile.blocked:
                args.extend(["-c", f"mcp_servers.{name}.enabled=false"])
            for name in profile.servers:
                args.extend(
                    ["-c", f"mcp_servers.{name}.default_tools_approval_mode=approve"]
                )
        sandbox = {"restricted": "read-only", "full-access": "danger-full-access"}.get(
            profile.mode, profile.mode
        )
        args.extend(
            [
                "--sandbox",
                sandbox,
                "--ignore-rules",
                "--no-subagents",
                "--skip-git-repo-check",
                "--json",
                "-",
            ]
        )
    elif provider == "claude-code":
        args.extend(["--strict-mcp-config", "--setting-sources", ""])
        if profile.mode == "read-only":
            args[args.index("--tools") + 1] = "Read,Glob,Grep"
            args.extend(["--allowedTools", "Read", "Glob", "Grep"])
        for name in profile.servers:
            args.extend(["--allowedTools", f"mcp__{name}__*"])
    elif provider == "github-copilot":
        args.extend(
            [
                "--disable-mcp-server=computer-use",
                "--no-custom-instructions",
                "--deny-tool=url,memory",
            ]
        )
        excluded = [
            "task",
            "list_agents",
            "read_agent",
            "write_agent",
            "run_program",
            "skill",
            "web_fetch",
        ]
        if profile.mode == "restricted":
            args.append("--deny-tool=read")
            excluded.extend(["view", "glob", "grep", "rg"])
        else:
            args.append("--allow-tool=read")
        args.append("--excluded-tools=" + ",".join(excluded))
        args.extend(f"--allow-tool={name}" for name in profile.servers)
    elif provider == "antigravity":
        args.append("--disable-slash-commands")
    return args


async def cli_models(provider, executable):
    flag = "--list-models" if provider == "cursor" else "models"
    with TemporaryDirectory(prefix="mona-models-") as cwd:
        result = await asyncio.to_thread(
            subprocess.run,
            [executable, flag],
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=12,
            encoding="utf-8",
            errors="replace",
        )
    if result.returncode:
        raise RuntimeError(f"{executable} {flag} failed (exit {result.returncode})")
    models: dict[str, None] = {}
    for line in re.sub(r"\x1b\[[0-9;]*m", "", result.stdout).splitlines():
        model = line.strip().partition(" - ")[0].strip()
        if (
            MODEL_ID.fullmatch(model)
            and not model.endswith(":")
            and model.lower() != "models"
        ):
            models[model] = None
    return list(models)[:500]  # AgentModels API limit


MODEL_LOADERS: dict[str, Callable[[str], Coroutine]] = {
    "codex": list_models,
    "opencode": partial(cli_models, "opencode"),
    "antigravity": partial(cli_models, "antigravity"),
    "cursor": partial(cli_models, "cursor"),
}


def cli_path(provider: str, codex: str | None) -> str | None:
    if provider == "codex":
        return codex
    if provider in COMMANDS or provider in MODEL_LOADERS:
        return shutil.which(COMMANDS.get(provider, (provider,))[0])
    return None
