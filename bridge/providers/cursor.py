import json
import os
from pathlib import Path

from .base import ProfileError

COMMAND = ("cursor-agent", "--print", "--output-format", "json")
HELP = ("--help",)
REQUIRED = ("--print", "--output-format")
MODE_FLAGS = {"read-only": ("--mode", "ask"), "full-access": ("--force",)}


def configure(args, profile, effort):
    if profile.servers:
        raise ProfileError("Cursor cannot isolate selected MCP servers. Disable MCP.")
    args.append("--mode=ask" if profile.mode == "read-only" else "--force")


def connections(profile, executable, inspect_cli):
    if profile.servers:
        raise ProfileError("Cursor cannot isolate selected MCP servers. Disable MCP.")
    # Force can approve every configured server, including project servers.
    roots = {Path.home() / ".cursor"}
    if os.environ.get("CURSOR_CONFIG_DIR"):
        roots.add(Path(os.environ["CURSOR_CONFIG_DIR"]))
    if profile.cwd:
        roots.update(
            folder / ".cursor" for folder in (profile.cwd, *profile.cwd.parents)
        )
    for root in roots:
        path = root / "mcp.json"
        if path.exists() and json.loads(path.read_text(encoding="utf-8")).get(
            "mcpServers"
        ):
            raise ProfileError(
                "Cursor MCP servers configured. Cannot isolate this run."
            )
    return {}, []


def parse(stdout, log):
    result = json.loads(stdout)
    if result.get("is_error"):
        raise RuntimeError("Cursor reported an error")
    return result["result"], None
