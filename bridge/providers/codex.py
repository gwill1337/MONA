import asyncio
import json
import os
import subprocess
from itertools import count
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID

from .base import SERVER_NAME, ProfileError

COMMAND = ("codex", "exec")
HELP = ("exec", "--help")
REQUIRED = (
    "--sandbox",
    "--disable",
    "--no-subagents",
    "--ignore-user-config",
    "--ignore-rules",
    "read-only",
    "danger-full-access",
)
CODEX_DISABLED = (
    "apps",
    "plugins",
    "hooks",
    "browser_use",
    "computer_use",
    "view_image",
    "js_repl",
    "multi_agent_v2",
    "image_generation",
)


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


def codex_limits(mode: str) -> list[str]:
    flags = ["--disable", "multi_agent"]
    for name in CODEX_DISABLED:
        flags.extend(["--disable", name])
    if mode == "restricted":
        flags.extend(["--disable", "shell_tool", "--disable", "unified_exec"])
    else:
        flags.extend(["--enable", "shell_tool"])
    flags.extend(["-c", "web_search=disabled", "-c", "approval_policy=never"])
    return flags


def connections(profile, executable, inspect_cli):
    connections = {}
    blocked = []
    config_home = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")).resolve()
    if profile.cwd and any(
        (p / ".codex").resolve() != config_home and (p / ".codex/config.toml").exists()
        for p in (profile.cwd, *profile.cwd.parents)
    ):
        raise ProfileError(
            "Choose a workspace without project-level Codex configuration."
        )
    # Use the same feature switches for inspection and execution. Never echo the inventory.
    raw = inspect_cli(executable, "mcp", "list", "--json", *codex_limits(profile.mode))
    for item in json.loads(raw):
        name = item["name"]
        if not item["enabled"]:
            continue
        if not SERVER_NAME.fullmatch(name):
            raise ProfileError("Cannot safely filter a configured MCP server name.")
        if name in profile.servers:
            connections[name] = item["transport"]
        else:
            blocked.append(name)

    return connections, blocked


def configure(args, profile, effort):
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


def parse(stdout, log):
    chat, completed, messages = None, False, []
    for event in map(json.loads, stdout.splitlines()):
        match event:
            case {"type": "error"}:
                raise RuntimeError("Codex reported an error")
            case {"type": "thread.started", "thread_id": uid}:
                chat = f"codex://threads/{UUID(uid)}"
            case {"type": "turn.completed"}:
                completed = True
            case {"type": "item.completed", "item": item}:
                if item["type"] == "agent_message":
                    messages.append(item["text"])
                    log(item["text"])
                elif item["type"] == "mcp_tool_call":
                    log(f"{item['tool']}: {item['status']}")

    if not completed:
        raise RuntimeError("Codex stopped before completing the turn.")
    return messages[-1] if messages else "", chat
