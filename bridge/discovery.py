"""Reconcile enabled MONA agents with background monitors."""

import argparse
from itertools import count
from threading import Event, Lock
from time import sleep
from uuid import UUID

import httpx2

from .monitor import AGENTS, Monitor, clean, poll
from .permissions import LocalPolicy
from .providers import PROVIDERS
from .runner import start_thread


class Discovery:
    def __init__(self, client, codex, args):
        self.client, self.codex, self.args = client, codex, args
        self.policy = LocalPolicy.from_args(client, args)
        self.monitors: dict[UUID, Monitor] = {}
        self.stop, self.lock = Event(), Lock()
        self.retiring: list[Monitor] = []
        self.error = ""

    def run(self, monitor: Monitor) -> None:
        session = argparse.Namespace(**vars(self.args), monitor=monitor)
        session.agent = monitor.agent_id
        session.after_id = None  # Explicit replay belongs only to --agent.
        try:
            poll(self.client, self.codex, session)
        except (Exception, SystemExit) as exc:
            monitor.update(f"Monitoring stopped: {type(exc).__name__}")
            monitor.stop.set()

    def connect(self, uid: UUID) -> Monitor:
        # Called with the discovery lock held.
        monitor = self.monitors.get(uid)
        if monitor is None or monitor.stop.is_set():
            monitor = self.monitors[uid] = Monitor(uid, Event(), policy=self.policy)
            start_thread(self.run, monitor)
        return monitor

    def load(self) -> dict[UUID, dict]:
        agents = {}
        for offset in count(0, 1000):
            params = {"enabled": True, "limit": 1000, "offset": offset}
            page = self.client.get(AGENTS, params=params).raise_for_status().json()
            if not isinstance(page, list):
                raise ValueError("Invalid agents page")
            for agent in page:
                if agent["enabled"] is True and agent["provider"].lower() not in {
                    "webhook",
                    "custom",
                }:
                    agents[UUID(agent["id"])] = agent
            if len(page) < 1000:
                break
        return agents

    def sync_agents(self) -> dict[UUID, Monitor]:
        # Serialize whole snapshots, so a slow page cannot undo a newer refresh.
        with self.lock:
            if self.stop.is_set():
                return {}
            try:
                agents = self.load()
            except (
                httpx2.HTTPError,
                KeyError,
                TypeError,
                ValueError,
                AttributeError,
            ) as exc:
                self.error = f"Agent refresh failed ({type(exc).__name__}). Keeping previous connections."
            else:
                if self.stop.is_set():
                    return {}
                self.error = ""
                self.retiring = [m for m in self.retiring if m.started]
                for uid in self.monitors.keys() - agents.keys():
                    old = self.monitors.pop(uid)
                    old.stop.set()
                    if old.started:
                        self.retiring.append(old)
                for uid, agent in agents.items():
                    monitor = self.connect(uid)
                    monitor.observe(agent)
                    name = PROVIDERS.get(agent["provider"].lower(), agent["provider"])
                    monitor.label = clean(
                        f"{agent.get('name', uid)} | {name} | {agent.get('model') or 'CLI default'}"
                    )
            return {uid: m for uid, m in self.monitors.items() if not m.stop.is_set()}

    def discover(self):
        while not self.stop.wait(15):
            self.sync_agents()

    def close(self):
        self.stop.set()
        with self.lock:
            active = [*self.monitors.values(), *self.retiring]
            for monitor in active:
                monitor.stop.set()
        if any(m.started for m in active):
            print("Waiting for active analysis to finish...")
            while any(m.started for m in active):
                sleep(0.1)
