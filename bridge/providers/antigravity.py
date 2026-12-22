import json
from pathlib import Path

from .base import SERVER_NAME, ProfileError

COMMAND = (
    "agy",
    "--input-format",
    "stream-json",
    "--output-format",
    "stream-json",
    "--disable-slash-commands",
)
HELP = ("--help",)
REQUIRED = (
    "--settings",
    "--disable-slash-commands",
    "--mode",
    "--input-format",
    "--output-format",
)


def connections(profile, executable, inspect_cli):
    connections = {}
    blocked = []
    if profile.cwd and (profile.cwd / ".agents").exists():
        raise ProfileError(
            "Choose a folder without project-level Antigravity settings."
        )
    if profile.servers:
        config = Path.home() / ".gemini/config/mcp_config.json"
        if not config.is_file():
            raise ProfileError(
                "Configure the requested servers in ~/.gemini/config/mcp_config.json."
            )
        configured = json.loads(config.read_text(encoding="utf-8"))["mcpServers"]
        for name, value in configured.items():
            if not SERVER_NAME.fullmatch(name):
                raise ProfileError("Cannot filter local MCP server name.")
            if name in profile.servers and not value.get("disabled"):
                connections[name] = value
            else:
                blocked.append(name)

    return connections, blocked


def configure(args, profile, effort):
    if profile.mode != "full-access":
        args.extend(["--mode", "plan"])
    if effort:
        args.extend(["--effort", effort])


def prepare(args, profile, tmp, payload):
    full = profile.mode == "full-access"
    denied = (
        []
        if full
        else [
            "command",
            "unsandboxed",
            "write_file",
            "read_url",
            "execute_url",
            "download_url",
        ]
    )
    if profile.mode == "restricted":
        denied.append("read_file")
    if not profile.servers:
        denied.append("mcp")
    rules = [f"{action}(*)" for action in denied]
    rules.extend(f"mcp({name}/*)" for name in profile.blocked)
    allowed = [f"mcp({name}/*)" for name in profile.servers]
    if full:
        allowed.extend(["command(*)", "read_file(*)", "write_file(*)", "read_url(*)"])
    settings = {
        "toolPermission": "request-review",
        "permissions": {"allow": allowed, "deny": rules},
    }
    if full:
        settings["agentMode"] = ""
    path = Path(tmp, "settings.json")
    path.write_text(json.dumps(settings), encoding="utf-8")
    args.extend(["--settings", str(path)])
    event = {"event": "user", "message": {"content": payload.decode()}}
    return json.dumps(event).encode() + b"\n"


def parse(stdout, log):
    for event in map(json.loads, stdout.splitlines()):
        if event.get("event") == "error":
            break
        if event.get("event") == "result":
            result = event["result"]
            if result.get("status") == "SUCCESS":
                return result["response"], None
            break
    raise RuntimeError("Antigravity stopped before completing the turn.")
