import json
import os
from pathlib import Path

from .base import ProfileError

COMMAND = ("copilot", "--silent", "--no-ask-user", "--disable-builtin-mcps")
HELP = ("--help",)
REQUIRED = (
    "--disable-builtin-mcps",
    "--disable-mcp-server",
    "--deny-tool",
    "--allow-tool",
    "--excluded-tools",
    "--no-ask-user",
    "--no-custom-instructions",
)


def configure(args, profile, effort):
    if profile.mode == "full-access":
        args.append("--allow-tool=shell,write")
    else:
        args.append("--deny-tool=shell,write")
    if effort:
        args.extend(["--effort", effort])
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


def environment(profile, tmp, cwd, executable):
    connections = json.loads(profile.transports)
    if set(connections) != set(profile.servers):
        raise ProfileError("Local MCP snapshot does not match the approved servers.")
    path = Path(tmp, "mcp-config.json")
    with path.open("x", encoding="utf-8") as stream:
        os.chmod(path, 0o600)
        json.dump({"mcpServers": connections}, stream)
    return dict(os.environ, COPILOT_HOME=tmp)


def parse(stdout, log):
    return stdout.decode().strip(), None
