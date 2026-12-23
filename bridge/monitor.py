"""Poll and authorize anomaly analysis for one agent."""

import argparse
import asyncio
import json
import os
import subprocess
import sys
from collections import deque
from collections.abc import Callable
from concurrent.futures import Future
from itertools import count
from pathlib import Path
from threading import Event, Lock, current_thread, main_thread
from time import monotonic, sleep
from uuid import UUID

import httpx2

from .permissions import (
    APPROVAL,
    LocalPolicy,
    Profile,
    ProfileError,
    available_modes,
    config_key,
    interactive,
    profile_for,
    verify_cli,
)
from .providers import ADAPTERS, MODEL_LOADERS, cli_path
from .runner import RUNNERS, start_thread, thinking

AGENTS = "integrations/agents"


def clean(label: str) -> str:
    return "".join(c if c.isprintable() else " " for c in label)


class Monitor:
    def __init__(self, agent_id: UUID, stop: Event, foreground=False, policy=None):
        self.agent_id, self.stop, self.foreground = agent_id, stop, foreground
        self.history: deque[tuple[int, str]] = deque(maxlen=150)
        self.sequence, self.status, self.started = count(1), "connecting", 0.0
        self.policy = policy or LocalPolicy("", Path.home() / "MONA" / "workspaces")
        self.guard = Lock()
        self.agent: dict = {}
        self.key = ""
        self.approved: tuple[str, Profile] | None = None
        self.label = str(agent_id)
        self.path = f"{AGENTS}/{agent_id}"

    def log(self, text: str) -> None:
        text = "\n".join(clean(line) for line in text.split("\n"))
        if self.foreground:
            print(text, flush=True)
        else:
            self.history.append((next(self.sequence), text))

    def update(self, status: str) -> None:
        if status != self.status:
            self.status = status
            self.log(status)

    def view(self, escape_pressed: Callable[[], bool]) -> None:
        print("\nEsc  Back to menu (monitoring continues)")
        last = 0
        while True:
            if sys.stdout.isatty():
                print("\r\033[2K", end="")
            for index, text in self.history.copy():
                if index > last:
                    print(text, flush=True)
                    last = index
            if sys.stdout.isatty():
                print(
                    thinking(self.started) if self.started else self.status,
                    end="",
                    flush=True,
                )
            if not sys.stdin.isatty() or escape_pressed():
                print()
                return
            sleep(0.125)

    def observe(self, agent: dict) -> str:
        key = config_key(agent)
        with self.guard:
            if key != self.key:
                self.agent, self.key, self.approved = agent, key, None
                mode = agent.get("settings", {}).get("permissions", "restricted")
                if mode != "restricted":
                    self.update(APPROVAL)
                elif self.status != "connecting":
                    self.update("Waiting for anomalies...")
        return key

    def revoke(self) -> None:
        with self.guard:
            self.approved = None
            self.update(APPROVAL)

    def review(self, codex) -> None:
        if not interactive() or self.stop.is_set():
            return
        with self.guard:
            agent, key = self.agent, self.key
        try:
            provider = agent["provider"].lower()
            requested = profile_for(self.policy, agent)
            if requested.mode == "restricted":
                return
            executable = cli_path(provider, codex)
            if not executable:
                raise ProfileError("Local CLI missing from PATH.")
            profile = verify_cli(provider, executable, requested)
        except ProfileError as exc:
            self.update(str(exc))
            print(exc)
            return
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
            self.update("Could not verify local CLI configuration.")
            print(self.status)
            return

        print("\nApprove this configuration for this bridge process only?")
        for label, value in (
            ("MONA", profile.server),
            ("UUID", str(self.agent_id)),
            ("Provider", provider),
            ("Model", agent.get("model") or "CLI default"),
            ("Prompt", agent.get("prompt", "")),
            ("Permissions", profile.mode),
            ("Working directory", str(profile.cwd or "Temporary directory")),
            ("MCP servers", profile.servers),
            ("Settings", agent.get("settings", {})),
        ):
            print(f"{label}: {clean(json.dumps(value, ensure_ascii=False))}")
        print(
            "The working directory does not limit all reads. MCP tools may change remote systems."
        )
        if profile.mode == "full-access":
            print(
                "WARNING: commands run with your account's privileges, including network access."
            )
        if input("Type APPROVE to allow this configuration: ").strip() == "APPROVE":
            with self.guard:
                if not self.stop.is_set() and key == self.key:
                    self.approved = (key, profile)
                    self.update("Waiting for anomalies...")
                    print("Local approval granted.")
                else:
                    print("Agent changed. Review the new configuration.")

    def send_report(self, client, agent, uid, reply, duration_ms):
        if not reply or not reply.strip():
            self.log(f"No final text for #{uid}. Nothing saved in MONA.")
            return
        payload = dict(
            anomaly_id=uid,
            response=reply,
            duration_ms=duration_ms,
            agent_updated_at=agent.get("updated_at"),
        )
        try:
            client.post(
                f"{self.path}/analyses", json=payload, timeout=10
            ).raise_for_status()
        except httpx2.HTTPStatusError as exc:
            self.log(f"MONA rejected report #{uid} (HTTP {exc.response.status_code}).")
        except (httpx2.HTTPError, ValueError) as exc:
            self.log(f"Could not confirm saving #{uid} in MONA ({type(exc).__name__}).")
        else:
            self.log(f"Report #{uid} saved in MONA.")

    def dispatch(self, agent, episode, codex, open_chat, *, client=None):
        provider, uid = agent["provider"].lower(), episode["id"]
        if (
            self.stop.is_set()
            or agent.get("enabled") is not True
            or agent.get("id") != str(self.agent_id)
        ):
            return
        key = self.observe(agent)
        self.log(
            clean(f"Anomaly #{uid} | Model: {agent.get('model') or 'CLI default'}")
        )
        if provider not in RUNNERS:
            return self.log(
                f"No CLI integration for {clean(provider)} yet. Analysis skipped."
            )
        executable = cli_path(provider, codex)
        if not executable:
            return self.update(
                f"{clean(provider)} CLI is missing from PATH. Analysis skipped."
            )
        try:
            requested = profile_for(self.policy, agent)
            if requested.mode != "restricted" and not self.approved:
                self.update(APPROVAL)
                return
            profile = verify_cli(provider, executable, requested)

            def current():
                with self.guard:
                    return (
                        not self.stop.is_set()
                        and key == self.key
                        and (
                            profile.mode == "restricted"
                            or self.approved == (key, profile)
                        )
                        and profile_for(self.policy, agent) == requested
                    )

            if not current():
                if not self.stop.is_set() and key == self.key:
                    self.revoke()
                return
            self.started = monotonic()
            reply = RUNNERS[provider](
                executable,
                agent,
                episode,
                open_chat,
                None if self.foreground else self.log,
                profile=profile,
                current=current,
            )
            elapsed = monotonic() - self.started
            self.log(f"[ Done #{uid} in {elapsed:.1f}s ]")
            if agent.get("settings", {}).get("save_in_mona") is True and current():
                self.send_report(client, agent, uid, reply, round(elapsed * 1000))
            if current():
                self.update("Waiting for anomalies...")
        except ProfileError as exc:
            self.update(str(exc))
        except PermissionError as exc:
            self.update(
                f"Local access denied for #{uid} during CLI setup or execution "
                f"(OS error {getattr(exc, 'winerror', None) or exc.errno}). No automatic retry."
            )
        except subprocess.TimeoutExpired:
            self.update(f"Timeout for #{uid}. Result unknown. No automatic retry.")
        except (Exception, SystemExit) as exc:
            self.update(
                f"Analysis failed for #{uid} ({type(exc).__name__}). No automatic retry."
            )
        finally:
            self.started = 0.0

    def publish(self, client, provider, codex):
        executable = cli_path(provider, codex)
        if not self.stop.is_set() and (
            provider in ADAPTERS or (executable and provider in MODEL_LOADERS)
        ):
            try:
                catalog: dict[str, object] = {}
                if provider in ADAPTERS:
                    catalog["permissions"] = (
                        list(available_modes(provider, executable))
                        if executable
                        else []
                    )
                models: list[str] = []
                if executable and provider in MODEL_LOADERS:
                    try:
                        models = asyncio.run(MODEL_LOADERS[provider](executable))
                    except (
                        OSError,
                        RuntimeError,
                        ValueError,
                        KeyError,
                        subprocess.TimeoutExpired,
                    ):
                        if provider not in ADAPTERS:
                            raise
                        self.log(
                            "Model catalog unavailable. Reporting CLI permissions only."
                        )
                catalog["models"] = models
                if not self.stop.is_set():
                    client.put(self.path + "/models", json=catalog).raise_for_status()
                    self.log(f"Published {len(models)} models to MONA.")
            except (
                OSError,
                RuntimeError,
                ValueError,
                KeyError,
                subprocess.TimeoutExpired,
                httpx2.HTTPError,
            ) as exc:
                self.log(
                    f"Model list unavailable ({type(exc).__name__}). Retrying in 60s."
                )
                return monotonic() + 60
        return monotonic() + 300


def wait_for_episode(client: httpx2.Client, path: str, params: dict) -> httpx2.Response:
    # Don't block delivery of Ctrl+C in the Windows foreground console.
    if os.name != "nt" or current_thread() is not main_thread():
        return client.get(path, params=params)
    result: Future[httpx2.Response] = Future()

    def request():
        try:
            result.set_result(client.get(path, params=params))
        except BaseException as exc:
            result.set_exception(exc)

    worker = start_thread(request)
    while worker.is_alive():
        worker.join(0.1)
    return result.result()


def poll(client: httpx2.Client, codex: str | None, args: argparse.Namespace) -> None:
    monitor = getattr(args, "monitor", None) or Monitor(
        args.agent, Event(), foreground=True, policy=LocalPolicy.from_args(client, args)
    )
    after, refresh, provider = args.after_id, 0.0, None
    while not monitor.stop.is_set():
        try:
            if not provider:
                response = client.get(monitor.path)
                if response.status_code == 404:
                    monitor.update("Agent no longer exists in MONA.")
                    monitor.stop.set()
                    return
                agent = response.raise_for_status().json()
                if agent.get("enabled") is not True:
                    monitor.update(
                        "Agent disabled. Enable it in MONA to start analysis."
                    )
                    monitor.stop.set()
                    return
                provider = agent["provider"].lower()
                if agent["id"] != str(args.agent) or provider in {"webhook", "custom"}:
                    raise ValueError("Invalid bridge agent")
                monitor.log(
                    clean(
                        f"{provider} agent {args.agent} | Model: {agent.get('model') or 'CLI default'}"
                    )
                )
                monitor.observe(agent)
                if monitor.status == "connecting":
                    monitor.update(
                        "Waiting for anomalies..."
                        + (" Ctrl+C  Exit" if monitor.foreground else "")
                    )
                if monitor.foreground and monitor.status == APPROVAL:
                    monitor.review(codex)

            # Capture the cursor before model discovery can delay polling.
            first = after is None and not refresh
            if not first and monotonic() >= refresh:
                refresh = monitor.publish(client, provider, codex)
            if monitor.stop.is_set():
                return
            params = {"after": after} if after is not None else {}
            if first:
                params["timeout"] = 1
            response = wait_for_episode(client, monitor.path + "/poll", params)
            if monitor.stop.is_set():
                return
            if response.status_code in (404, 409):
                monitor.update(
                    "Agent disabled."
                    if response.status_code == 409
                    else "Agent no longer exists in MONA."
                )
                monitor.stop.set()
                return
            response.raise_for_status()
            if response.status_code == 204:
                after = int(response.headers["X-Cursor"])
                continue
            episode = response.json()
            agent = episode.pop("agent")
            if agent["id"] != str(args.agent):
                raise ValueError("Agent UUID mismatch")
            if (
                agent.get("enabled") is not True
                or agent["provider"].lower() in {"webhook", "custom"}
            ):
                monitor.stop.set()
                return
            provider, after = agent["provider"].lower(), episode["id"]
            monitor.dispatch(agent, episode, codex, args.open_chat, client=client)
        except httpx2.HTTPError as exc:
            if monitor.foreground:
                raise
            monitor.update(
                f"MONA request failed ({type(exc).__name__}). Retrying in 5s."
            )
            monitor.stop.wait(5)
