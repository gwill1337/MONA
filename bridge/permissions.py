"""Local policy, workspace resolution and installed CLI capability checks."""

import hashlib
import json
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import current_thread, main_thread

from .providers import ADAPTERS
from .providers import SUPPORTED as SUPPORTED
from .providers.base import SERVER_NAME as SERVER_NAME
from .providers.base import Profile as Profile
from .providers.base import ProfileError as ProfileError


@dataclass(frozen=True)
class LocalPolicy:
    server: str
    root: Path
    external: tuple[str, ...] = ()

    @classmethod
    def from_args(cls, client, args):
        root = (
            getattr(args, "workspace_root", None) or Path.home() / "MONA" / "workspaces"
        )
        servers = tuple(sorted(set(getattr(args, "allow_mcp", ()))))
        return cls(str(client.base_url), root.expanduser(), servers)


def workspace(root: Path, requested: str | None, mode: str) -> Path | None:
    if mode == "restricted":
        return None
    if not requested:
        return None
    try:
        path = Path(requested).expanduser()
        if (
            ".." in path.parts
            or str(path).startswith(("\\\\", "//"))
            or (path.anchor and not path.is_absolute())
            or not requested.strip()
        ):
            raise ProfileError(
                "Use a local directory without traversal or network paths."
            )
        if path.is_absolute():
            target = path.resolve(strict=True)
        else:
            base = root.resolve(strict=True)
            target = (base / path).resolve(strict=True)
            if not target.is_relative_to(base):
                raise ProfileError(
                    "Working directory escapes the local workspace root."
                )
        if not target.is_dir() or str(target).startswith(("\\\\", "//")):
            raise ProfileError("Working directory must be a local folder.")
        return target
    except (OSError, RuntimeError) as exc:
        raise ProfileError(
            "Working directory or workspace root is unavailable."
        ) from exc


def profile_for(policy: LocalPolicy, agent: dict) -> Profile:
    settings = agent.get("settings", {})
    mode = settings.get("permissions", "restricted")
    provider = agent["provider"].lower()
    if mode not in SUPPORTED.get(provider, ()):
        raise ProfileError(
            "Unsupported permissions for this CLI. Tool isolation cannot be verified."
        )
    cwd = workspace(policy.root, settings.get("working_directory"), mode)
    servers: tuple[str, ...] = ("mona",) if settings.get("use_mona_mcp", True) else ()
    if mode != "restricted":
        servers += policy.external
    return Profile(mode, cwd, servers, policy.server)


def inspect_cli(executable: str, *flags: str) -> str:
    with TemporaryDirectory(prefix="mona-probe-") as tmp:
        result = subprocess.run(  # noqa: S603
            [executable, *flags],
            cwd=tmp,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=12,
            encoding="utf-8",
            errors="replace",
        )
    if result.returncode:
        raise ProfileError(
            "Could not verify local CLI capabilities. Check installation and configuration."
        )
    return result.stdout


def available_modes(provider, executable):
    adapter = ADAPTERS[provider]
    help_text = inspect_cli(executable, *adapter.HELP)
    if not all(flag in help_text for flag in adapter.REQUIRED):
        return ()
    flags = getattr(adapter, "MODE_FLAGS", {})
    return tuple(
        mode
        for mode in SUPPORTED[provider]
        if all(flag in help_text for flag in flags.get(mode, ()))
    )


def verify_cli(provider: str, executable: str, profile: Profile) -> Profile:
    """Probe the installed CLI without starting an analysis or trusting server flags."""
    if profile.mode not in SUPPORTED.get(provider, ()):
        raise ProfileError("Unsupported CLI permission mode.")
    if profile.mode not in available_modes(provider, executable):
        raise ProfileError("Installed CLI lacks required permission controls.")
    version = inspect_cli(executable, "--version").strip()
    blocked: list[str] = []
    connections = {}
    if hasattr(ADAPTERS[provider], "connections"):
        connections, blocked = ADAPTERS[provider].connections(
            profile, executable, inspect_cli
        )
    elif provider in ("claude-code", "github-copilot"):
        connections = local_connections(provider, profile.servers)
    elif provider == "opencode":
        # Final agent-level rule set controls calls, not server startup.
        connections = dict.fromkeys(profile.servers, "local OpenCode configuration")
    if set(profile.servers) != set(connections):
        raise ProfileError(
            "Requested MCP server is missing or disabled in the local CLI."
        )
    identity = hashlib.sha256(
        json.dumps([executable, version, connections], sort_keys=True).encode()
    ).hexdigest()
    filtered = (
        json.dumps(connections, sort_keys=True)
        if provider in ("claude-code", "github-copilot")
        else "{}"
    )
    return Profile(
        profile.mode,
        profile.cwd,
        profile.servers,
        profile.server,
        tuple(sorted(blocked)),
        identity,
        filtered,
    )


def local_connections(provider, servers):
    if not servers:
        return {}
    if provider == "github-copilot":
        path = (
            Path(os.environ.get("COPILOT_HOME", Path.home() / ".copilot"))
            / "mcp-config.json"
        )
    else:
        path = Path.home() / "MONA" / "claude-mcp.json"
    if not path.is_file():
        raise ProfileError(
            "Missing local MCP file (~/MONA/claude-mcp.json or COPILOT_HOME/mcp-config.json)."
        )
    configured = json.loads(path.read_text(encoding="utf-8"))["mcpServers"]
    return {name: configured[name] for name in servers if name in configured}


APPROVAL = "Local approval required"


def config_key(agent: dict) -> str:
    return json.dumps(
        [
            agent.get(field)
            for field in ("id", "provider", "model", "prompt", "settings")
        ],
        sort_keys=True,
        ensure_ascii=False,
    )


def interactive() -> bool:
    return (
        current_thread() is main_thread() and sys.stdin.isatty() and sys.stdout.isatty()
    )
