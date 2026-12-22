"""Local policy, workspace resolution and installed CLI capability checks."""

import hashlib
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import current_thread, main_thread

MODES = ("restricted", "read-only", "workspace-write", "full-access")
SUPPORTED = {
    "codex": MODES,
    "claude-code": MODES[:2],
    "opencode": MODES[:1],
    "github-copilot": MODES[:2],
    "antigravity": MODES[:2],
}
SERVER_NAME = re.compile(r"[a-zA-Z0-9_-]{1,100}")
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


class ProfileError(ValueError):
    """Only fixed, safe-to-display reasons. Never include CLI output."""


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


@dataclass(frozen=True)
class Profile:
    mode: str
    cwd: Path | None
    servers: tuple[str, ...]
    server: str
    blocked: tuple[str, ...] = ()
    identity: str = ""
    # Snapshot only the selected local transports, never serialize them to MONA or logs.
    transports: str = field(default="{}", repr=False)


def workspace(root: Path, requested: str | None, mode: str) -> Path | None:
    if mode == "restricted":
        return None
    if not requested:
        if mode == "workspace-write":
            raise ProfileError(
                "Workspace write requires an existing working directory."
            )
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


def codex_limits(mode: str) -> list[str]:
    flags = ["--disable", "multi_agent"]
    for name in CODEX_DISABLED:
        flags.extend(["--disable", name])
    if mode == "restricted":
        flags.extend(["--disable", "shell_tool", "--disable", "unified_exec"])
    else:
        flags.extend(["--enable", "shell_tool"])
    flags.extend(["-c", "web_search=disabled", "-c", "approval_policy=never"])
    if mode == "workspace-write":
        for setting in (
            "writable_roots=[]",
            "exclude_slash_tmp=true",
            "exclude_tmpdir_env_var=true",
            "network_access=false",
        ):
            flags.extend(["-c", "sandbox_workspace_write." + setting])
    return flags


def verify_cli(provider: str, executable: str, profile: Profile) -> Profile:
    """Probe the installed CLI without starting an analysis or trusting server flags."""
    if profile.mode not in SUPPORTED.get(provider, ()):
        raise ProfileError("Unsupported CLI permission mode.")
    subcommand = {"codex": ["exec"], "opencode": ["run"]}.get(provider, [])
    required = {
        "codex": [
            "--sandbox",
            "--disable",
            "--no-subagents",
            "--ignore-user-config",
            "--ignore-rules",
            "read-only",
            "workspace-write",
            "danger-full-access",
        ],
        "claude-code": [
            "--permission-mode",
            "dontAsk",
            "--tools",
            "--strict-mcp-config",
            "--mcp-config",
            "--setting-sources",
        ],
        "opencode": ["--standalone", "--agent", "--format"],
        "github-copilot": [
            "--disable-builtin-mcps",
            "--disable-mcp-server",
            "--deny-tool",
            "--allow-tool",
            "--excluded-tools",
            "--no-ask-user",
            "--no-custom-instructions",
        ],
        "antigravity": [
            "--settings",
            "--disable-slash-commands",
            "--mode",
            "--input-format",
            "--output-format",
        ],
    }
    help_text = inspect_cli(executable, *subcommand, "--help")
    if any(flag not in help_text for flag in required[provider]):
        raise ProfileError("Installed CLI lacks required permission controls.")
    version = inspect_cli(executable, "--version").strip()
    blocked: list[str] = []
    connections = {}
    if provider == "codex":
        config_home = Path(
            os.environ.get("CODEX_HOME", Path.home() / ".codex")
        ).resolve()
        if profile.cwd and any(
            (p / ".codex").resolve() != config_home
            and (p / ".codex/config.toml").exists()
            for p in (profile.cwd, *profile.cwd.parents)
        ):
            raise ProfileError(
                "Choose a workspace without project-level Codex configuration."
            )
        # Use the same feature switches for inspection and execution. Never echo the inventory.
        raw = inspect_cli(
            executable, "mcp", "list", "--json", *codex_limits(profile.mode)
        )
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
    elif provider in ("claude-code", "github-copilot"):
        connections = local_connections(provider, profile.servers)
    elif provider == "antigravity":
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
