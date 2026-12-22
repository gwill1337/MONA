"""Registered CLI commands, model catalogs and argument validation."""

import asyncio
import re
import shutil
import subprocess
from collections.abc import Callable, Coroutine
from functools import partial
from tempfile import TemporaryDirectory
from types import ModuleType

from . import antigravity, claude, codex, copilot, cursor, opencode
from .base import CODEX_ID as CODEX_ID
from .base import MODEL_ID as MODEL_ID
from .base import Profile, ProfileError

ADAPTERS: dict[str, ModuleType] = {
    "codex": codex,
    "claude-code": claude,
    "antigravity": antigravity,
    "opencode": opencode,
    "github-copilot": copilot,
    "cursor": cursor,
}
MODES = ("restricted", "read-only", "full-access")
SUPPORTED: dict[str, tuple[str, ...]] = {name: MODES for name in ADAPTERS}
SUPPORTED["cursor"] = MODES[1:]


PROVIDERS = {
    "codex": "Codex",
    "antigravity": "Antigravity",
    "claude-code": "Claude Code",
    "opencode": "OpenCode",
    "github-copilot": "GitHub Copilot",
    "cursor": "Cursor Agent",
    "custom": "Custom Agent",
}
# Only local, registered executables. Never run a command supplied by the server.
COMMANDS = {name: adapter.COMMAND for name, adapter in ADAPTERS.items()}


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
    ADAPTERS[provider].configure(args, profile, effort)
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
    "codex": codex.list_models,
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
