"""Interactive Bridge menu, authentication and command-line options."""

import argparse
import asyncio
import os
import shutil
import subprocess
import sys
from contextlib import suppress
from getpass import getpass
from pathlib import Path
from uuid import UUID

import httpx2

from .discovery import Discovery
from .monitor import AGENTS, clean, poll
from .permissions import SERVER_NAME, interactive
from .providers import CODEX_ID, MODEL_ID, MODEL_LOADERS, PROVIDERS, cli_path
from .runner import start_thread

MONA = """\
███    ███╗  ██████╗  ███╗   ██╗  █████╗
████  ████║ ██╔═══██╗ ████╗  ██║ ██╔══██╗
██╔████╔██║ ██║   ██║ ██╔██╗ ██║ ███████║
██║╚██╔╝██║ ██║   ██║ ██║╚██╗██║ ██╔══██║
██║ ╚═╝ ██║ ╚██████╔╝ ██║ ╚████║ ██║  ██║
╚═╝     ╚═╝  ╚═════╝  ╚═╝  ╚═══╝ ╚═╝  ╚═╝"""

BRIDGE = """\
██████╗  ██████╗  ██╗ ██████╗   ██████╗  ███████╗
██╔══██╗ ██╔══██╗ ██║ ██╔══██╗ ██╔════╝  ██╔════╝
██████╔╝ ██████╔╝ ██║ ██║  ██║ ██║  ███╗ █████╗
██╔══██╗ ██╔══██╗ ██║ ██║  ██║ ██║   ██║ ██╔══╝
██████╔╝ ██║  ██║ ██║ ██████╔╝ ╚██████╔╝ ███████╗
╚═════╝  ╚═╝  ╚═╝ ╚═╝ ╚═════╝   ╚═════╝  ╚══════╝"""


def escape_pressed() -> bool:
    return sys.stdin.isatty() and read_key(nonblocking=True) == "\x1b"


def read_key(*, nonblocking: bool = False) -> str:
    if os.name == "nt":
        import msvcrt

        if nonblocking and not msvcrt.kbhit():
            return ""
        win_key = msvcrt.getwch()
        if win_key in ("\x00", "\xe0"):
            return {"H": "up", "P": "down"}.get(msvcrt.getwch(), "")
        return win_key

    import select
    import termios
    import tty

    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    tty.setcbreak(fd, termios.TCSANOW)
    try:
        if nonblocking and not select.select([fd], [], [], 0)[0]:
            return ""
        key = os.read(fd, 1)
        if key == b"\x1b" and select.select([fd], [], [], 0.08)[0]:
            if os.read(fd, 1) in (b"[", b"O") and select.select([fd], [], [], 0.08)[0]:
                return {b"A": "up", b"B": "down"}.get(os.read(fd, 1), "")
        return key.decode(errors="ignore")
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)


def select_option(title: str, options: list[str]) -> int:
    """Return the one-based choice, or zero to go back."""
    print(f"\n{title}")
    rows = [f"{i}. {clean(label)}" for i, label in enumerate(options, 1)]
    if not (sys.stdin.isatty() and sys.stdout.isatty()) or os.getenv("TERM") == "dumb":
        print(*rows, sep="\n")
        while True:
            value = input("Choose an option: ").strip().lower()
            if value in ("", "q", "quit"):
                return 0
            if value in map(str, range(1, len(rows) + 1)):
                return int(value)
            print("Choose a number from the list.")

    width, height = shutil.get_terminal_size()
    count = min(len(rows), max(1, height - 4))
    active = 0
    accent = "" if os.getenv("NO_COLOR") else "\033[1;38;2;94;234;212m"
    print("↑ ↓  Move    Enter  Select    Esc  Back", end="\n\033[?25l")
    try:
        while True:
            start = max(0, active - count + 1)
            for i in range(start, start + count):
                label = rows[i][: max(1, width - 5)]
                row = f"{accent}  ❯ {label}\033[0m" if i == active else f"    {label}"
                print("\033[2K" + row)
            sys.stdout.flush()
            key = read_key()
            if key in ("\x03", "\x04"):
                raise KeyboardInterrupt
            if key in ("\x1b", "q", "Q"):
                return 0
            if key in ("\r", "\n"):
                return active + 1
            if key in ("up", "down"):
                active = (active + (1 if key == "down" else -1)) % len(rows)
            elif key.isdecimal() and 1 <= int(key) <= len(rows):
                active = int(key) - 1
            print(f"\033[{count}A", end="")
    finally:
        print("\033[0m\033[?25h", end="", flush=True)


def choose_model(provider: str, codex: str | None) -> str | None:
    models: list[str] = []
    executable = cli_path(provider, codex)
    if executable and provider in MODEL_LOADERS:
        print(f"Loading {PROVIDERS[provider]} models...", flush=True)
        with suppress(
            OSError,
            RuntimeError,
            ValueError,
            KeyError,
            TypeError,
            subprocess.TimeoutExpired,
        ):
            models = asyncio.run(MODEL_LOADERS[provider](executable))
            if provider == "codex":
                models.sort(key=lambda model: model != "gpt-6-luna")
    if not models:
        print("Could not parse models for this agent.")
    choice = select_option("Choose a model", [*models, "Use custom"])
    if not choice:
        return None
    if choice <= len(models):
        return models[choice - 1]
    while model := input("Model ID (Enter to cancel): ").strip():
        pattern = CODEX_ID if provider == "codex" else MODEL_ID
        if pattern.fullmatch(model):
            return model
        print("Invalid model ID.")
    return None


def add_agent(client: httpx2.Client, codex: str | None) -> UUID | None:
    choice = select_option("Choose an agent provider", list(PROVIDERS.values()))
    if not choice:
        return None
    provider = list(PROVIDERS)[choice - 1]
    name = input("Agent name (Enter to cancel): ").strip()
    if not name or not (model := choose_model(provider, codex)):
        return None
    prompt = input("Custom prompt (optional): ").strip()
    enabled = input("Enable this agent now? [y/N] ").strip().lower() in {"y", "yes"}
    settings: dict[str, object] = {}
    if provider == "codex":
        settings["reasoning_effort"] = "low"
    elif provider == "cursor":
        settings.update(permissions="read-only", use_mona_mcp=False)
    data = dict(
        provider=provider,
        name=name,
        model=model,
        prompt=prompt,
        enabled=enabled,
        settings=settings,
    )
    response = client.post(AGENTS, json=data)
    if response.status_code == 403:
        print("Only MONA administrators can add agents.")
        return None
    saved = response.raise_for_status().json()
    if not enabled or not saved.get("enabled"):
        print(f"Agent saved but disabled. UUID: {saved['id']}")
        return None
    return UUID(saved["id"])


def use_uuid(client: httpx2.Client) -> UUID | None:
    while value := input("Agent UUID (Enter to cancel): ").strip():
        try:
            uid = UUID(value)
        except ValueError:
            print("Invalid UUID. Copy it from MONA Integrations.")
            continue
        response = client.get(f"{AGENTS}/{uid}")
        if response.status_code == 404:
            print("Agent not found.")
        elif response.raise_for_status().json()["provider"].lower() in {
            "webhook",
            "custom",
        }:
            print("This provider does not use the bridge.")
        elif not response.json().get("enabled"):
            print("Agent disabled. Enable it in MONA to start analysis.")
            return None
        else:
            return uid
    return None


def menu(client: httpx2.Client, codex: str | None, args: argparse.Namespace) -> None:
    registry = Discovery(client, codex, args)
    preferred = None
    try:
        monitors = registry.sync_agents()
        if registry.error:
            print(registry.error)
        print(f"Background monitoring: {len(monitors)} connected agent(s).")
        start_thread(registry.discover)
        options = [
            "Add agent",
            "Waiting for anomalies",
            "Connected agents",
            "Quit the bridge",
        ]
        while (choice := select_option("MONA Bridge", options)) in (1, 2, 3):
            if choice == 1:
                action = select_option(
                    "Add agent", ["Use UUID", "Create agent", "Back"]
                )
                if action not in (1, 2):
                    continue
                uid = use_uuid(client) if action == 1 else add_agent(client, codex)
                if uid:
                    with registry.lock:
                        registry.connect(uid)
                    preferred = uid
                    print(f"Agent successfully added | UUID: {uid}")
                continue
            monitors = registry.sync_agents()
            if registry.error:
                print(registry.error)
            if not monitors:
                print("No enabled agents connected.")
            elif choice == 2:
                ids = sorted(monitors, key=lambda uid: uid != preferred)
                if index := select_option(
                    "Choose an agent", [monitors[uid].label for uid in ids]
                ):
                    preferred = ids[index - 1]
                    monitors[preferred].view(escape_pressed)
            else:
                print("\nConnected agents")
                for uid, monitor in monitors.items():
                    label = monitor.label
                    state = "Thinking..." if monitor.started else monitor.status
                    print(f"  {label} | {state}\n    UUID: {uid}")
                while True:
                    extended = [
                        m
                        for m in monitors.values()
                        if not m.stop.is_set()
                        and m.agent.get("settings", {}).get("permissions", "restricted")
                        != "restricted"
                    ]
                    if not interactive() or not extended:
                        select_option("Enter or Esc to return", ["Back"])
                        break
                    labels = [
                        ("Revoke" if m.approved else "Review") + f" | {m.label}"
                        for m in extended
                    ]
                    index = select_option("Local permissions", ["Back", *labels])
                    if index < 2:
                        break
                    selected = extended[index - 2]
                    if selected.approved:
                        selected.revoke()
                        print("Local approval revoked. Active calls may finish.")
                    else:
                        selected.review(codex)
    finally:
        registry.close()


def main() -> None:
    if not sys.stdout.isatty() or shutil.get_terminal_size().columns < 50:
        print("MONA BRIDGE")
    elif os.getenv("NO_COLOR") or os.getenv("TERM") == "dumb":
        print(f"\n{MONA}\n\n{BRIDGE}\n")
    else:
        print(f"\n\033[38;2;94;234;212m{MONA}\033[0m\n\n\033[97m{BRIDGE}\033[0m\n")

    parser = argparse.ArgumentParser(prog="python -m bridge")
    parser.add_argument("mona_url")
    parser.add_argument("after_id", nargs="?", type=int)
    parser.add_argument("--agent", type=UUID, help="UUID copied from MONA Integrations")
    parser.add_argument("--open-chat", action="store_true")
    parser.add_argument(
        "--workspace-root",
        type=Path,
        help="Base for relative working directories (~/MONA/workspaces)",
    )
    parser.add_argument(
        "--allow-mcp",
        action="append",
        default=[],
        metavar="NAME",
        help="Allow a locally configured external MCP for approved profiles (repeatable)",
    )
    args = parser.parse_args()
    if any(
        not SERVER_NAME.fullmatch(n)
        or n.lower() in {"mona", "shell", "write", "read", "url", "memory"}
        for n in args.allow_mcp
    ):
        parser.error("Use a non-reserved local MCP server name.")
    if args.after_id is not None and not args.agent:
        parser.error("Explicit replay requires --agent UUID.")
    url = httpx2.URL(args.mona_url)
    if not url.host or url.userinfo or url.query or url.fragment:
        parser.error("Expected a MONA base URL.")
    local = url.scheme == "http" and url.host in {"localhost", "127.0.0.1", "::1"}
    if url.scheme != "https" and not local:
        sys.exit(
            "Use HTTPS for remote MONA servers. HTTP is allowed only on localhost."
        )
    base = args.mona_url.rstrip("/") + "/api/v1/"
    with httpx2.Client(base_url=base, timeout=40, trust_env=not local) as client:
        login = client.post(
            "auth/login",
            json={
                "username": input("MONA username: "),
                "password": getpass("MONA password: "),
            },
        ).raise_for_status()
        if (
            local
        ):  # HTTPX won't send MONA's Secure cookie over local HTTP automatically.
            client.headers["Cookie"] = "user_session=" + login.cookies["user_session"]
        start = poll if args.agent else menu
        start(client, shutil.which("codex"), args)


def cli() -> None:
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print("\nMONA Bridge stopped.", flush=True)
    except httpx2.HTTPError as exc:
        sys.exit(f"MONA request failed: {exc}")
    except (OSError, RuntimeError, ValueError) as exc:
        sys.exit(f"Bridge failed: {exc}")
