import json
import os
from pathlib import Path

from .base import ProfileError

COMMAND = ("claude", "-p", "--output-format", "json", "--permission-mode", "dontAsk")
HELP = ("--help",)
REQUIRED = (
    "--permission-mode",
    "dontAsk",
    "--tools",
    "--allowedTools",
    "--strict-mcp-config",
    "--mcp-config",
    "--setting-sources",
)


def configure(args, profile, effort):
    tools = {
        "restricted": [],
        "read-only": ["Read", "Glob", "Grep"],
        "full-access": ["Read", "Glob", "Grep", "Edit", "Write", "Bash", "PowerShell"],
    }[profile.mode]
    args.extend(
        ["--tools", ",".join(tools), "--strict-mcp-config", "--setting-sources", ""]
    )
    allowed = [*tools, *(f"mcp__{name}__*" for name in profile.servers)]
    if allowed:
        args.extend(["--allowedTools", *allowed])
    if effort:
        args.extend(["--effort", effort])


def prepare(args, profile, tmp, payload):
    connections = json.loads(profile.transports)
    if set(connections) != set(profile.servers):
        raise ProfileError("Local MCP snapshot does not match the approved servers.")
    path = Path(tmp, "mcp-config.json")
    with path.open("x", encoding="utf-8") as stream:
        os.chmod(path, 0o600)
        json.dump({"mcpServers": connections}, stream)
    args.extend(["--mcp-config", str(path)])
    return payload


def parse(stdout, log):
    result = json.loads(stdout)
    if result.get("is_error"):
        raise RuntimeError("Claude Code reported an error")
    return result["result"], result.get("session_id")
