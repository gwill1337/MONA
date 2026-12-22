import json
import os
import re
import subprocess
from pathlib import Path

from .base import ProfileError

COMMAND = ("opencode", "run", "--standalone", "--format", "json")
HELP = ("run", "--help")
REQUIRED = ("--standalone", "--agent", "--format")


def agent(mode):
    return "build" if mode == "full-access" else "plan"


def configure(args, profile, effort):
    args.extend(["--agent", agent(profile.mode)])


def environment(profile, tmp, cwd, executable):
    actions = [f"{name}_*" for name in profile.servers]
    if profile.mode != "restricted":
        actions.extend(["read", "glob", "grep"])
    if profile.mode == "full-access":
        actions.extend(["edit", "shell", "external_directory"])
    rules = [dict(action="*", resource="*", effect="deny")]
    rules.extend(dict(action=name, resource="*", effect="allow") for name in actions)
    config = {"agents": {agent(profile.mode): {"permissions": rules}}}
    path = Path(tmp, "opencode.json")
    path.write_text(json.dumps(config), encoding="utf-8")
    env = dict(os.environ, OPENCODE_CONFIG=str(path))
    if profile.cwd:
        # Outside our temporary project a local config may override the run policy.
        result = subprocess.run(  # noqa: S603
            [executable, "debug", "config"],
            cwd=cwd,
            env=env,
            capture_output=True,
            stdin=subprocess.DEVNULL,
            timeout=12,
        )
        if (
            result.returncode
            or json.loads(result.stdout)
            .get("agents", {})
            .get(agent(profile.mode), {})
            .get("permissions")
            != rules
        ):
            raise ProfileError("Cannot verify OpenCode permissions in this directory.")
    return env


def parse(stdout, log):
    chat, messages = None, []
    for event in map(json.loads, stdout.splitlines()):
        if not chat:
            uid = event.get("sessionID") or (event.get("part") or {}).get("sessionID")
            if isinstance(uid, str) and re.fullmatch(r"ses_[a-zA-Z0-9_-]{1,128}", uid):
                chat = f"opencode://session/{uid}"
        match event:
            case {"type": "error"} | {"event": "error"}:
                raise RuntimeError("OpenCode reported an error")
            case {"type": "text", "part": {"text": text}}:
                messages.append(text)
    return "\n\n".join(messages), chat
