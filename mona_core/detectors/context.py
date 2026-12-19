"""Per-history pressure decisions on the 30-second Hybrid grid."""

from typing import Annotated

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

from mona_core.detectors.boosting import DAY
from mona_core.detectors.context_windows import KEEP, Windows, features

Slot = Annotated[int, Field(ge=0, lt=2**40)]
Level = Annotated[float, Field(ge=0, le=100.001)]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, strict=True)


class Signature(Record):
    mean: Level
    sd: Level
    t: Slot
    avg: Level = 0


class Background(Record):
    start: Slot
    bg: Level | None
    median: Level | None
    full: bool = False
    short: Signature | None = None


class Recovered(Background):
    length: int = Field(ge=1, le=240)
    sig: Signature
    normal: bool
    own: bool


class Run(Background):
    last: Slot
    sig: Signature | None = None
    eligible: bool = False
    limit: int = Field(default=0, ge=0, le=240)
    personal: int = Field(default=0, ge=0, le=240)
    irregular: bool = False
    due: bool = False
    guard: bool = False
    escape: int = Field(default=0, ge=0, le=90)
    local_sum: float = 0
    recent: list[float] = Field(default_factory=list, max_length=25)
    summed: Slot | None = None
    similar: bool = False
    triggered: bool = False
    sent: bool = False


class State(Record):
    tick: Slot = 0
    carry: dict[str, float] = Field(default_factory=dict, max_length=6)
    fill_seed: tuple[Level, Level] = (0.0, 0.0)
    prior: Level = 0
    valid: bool = False
    active: Run | None = None
    pending: list[Run] = Field(default_factory=list, max_length=3)
    past: list[Recovered] = Field(default_factory=list, max_length=3500)
    reminders: list[tuple[Slot, Level]] = Field(default_factory=list, max_length=1500)
    bursts: list[tuple[Slot, Level]] = Field(default_factory=list, max_length=500)
    last_cpu: int = -100
    last_hit: int = -100

    def check(self) -> None:
        for t in (self.last_cpu, self.last_hit):
            if not -100 <= t < self.tick:
                raise ValueError("Invalid hit cursor")
        if set(self.carry) != {"ram", "cpu", "sq", "high", "delta", "diff"}:
            raise ValueError("Invalid accumulator set")
        for times in (
            [q.start for q in self.past],
            [q.last for q in self.pending],
            [t for t, _ in self.reminders],
            [t for t, _ in self.bursts],
        ):
            if times and (times[-1] >= self.tick or times != sorted(set(times))):
                raise ValueError("Invalid Context chronology")
        for q in self.past:
            if (
                not self.tick - 7 * DAY
                <= q.start
                <= q.sig.t
                < q.start + q.length
                <= self.tick
                or (q.normal and q.bg is None)
                or (q.own and q.median is None)
            ):
                raise ValueError("Invalid recovered run")
        for r in [*self.pending, self.active]:
            if r is None:
                continue
            if (
                not r.start <= r.last < self.tick
                or self.tick - r.last > 10
                or (r.eligible and r.median is None)
            ):
                raise ValueError("Invalid CPU run")
            if any(
                sig and not r.start <= sig.t <= r.last for sig in (r.sig, r.short)
            ) or (r.summed is not None and r.summed != r.last and not r.similar):
                raise ValueError("Invalid CPU signature")


def matches(a: Signature, b: Signature) -> bool:
    return abs(a.mean - b.mean) <= 3 and max(a.sd, b.sd) <= 2 * min(a.sd, b.sd) + 0.15


def anchor(peers: list[Recovered], personal: bool) -> int:
    """Find a pair of similar durations on distinct device days."""
    for i, q in enumerate(peers):
        for r in peers[i + 1 :]:
            allowed = (
                max(6, 0.1 * min(q.length, r.length))
                if personal
                else max(10, 0.25 * min(q.length, r.length))
            )
            if q.start // DAY != r.start // DAY and abs(q.length - r.length) <= allowed:
                return max(q.length, r.length)
    return 0


def deadline(n: int) -> int:
    return n + max(10, int(n * 0.1)) if n else 0


def signature(y, v, i, t) -> Signature:
    z = y[i - 19 : i + 1][v[i - 19 : i + 1]]
    return Signature(mean=float(z.mean()), sd=float(z.std()), t=t)


def recover(state, r, y, v, offset):
    """Remember a run only after observing five minutes of recovery."""
    a = r.start
    b = r.last + 1
    if b - a > 240 or not r.sig or v[a - offset : b - offset].mean() < 0.9:
        return
    z = slice(b - offset, b - offset + 10)
    low = (v[z] & (y[z] < 75)).sum() >= 8
    personal = (
        r.eligible and (v[z] & (y[z] <= min(r.median + 4, r.sig.mean - 8))).sum() >= 8
    )
    short = low and b - a <= 120 and r.short is not None
    normal = low and r.bg is not None and (not r.limit or b - a <= deadline(r.limit))
    own = personal and (not r.personal or b - a <= deadline(r.personal))
    if short or normal or own:
        state.past.append(
            Recovered(
                start=a,
                length=b - a,
                sig=r.sig,
                short=r.short if short else None,
                normal=bool(normal),
                own=bool(own),
                bg=r.bg,
                median=r.median,
                full=r.full,
            )
        )


def qualify(r, sig, clip, past):
    bg = r.median
    r.sig = sig
    r.full = bool(clip)
    r.eligible = (
        bg is not None and bg <= 83 and sig.mean - bg >= 10 and (bool(clip) or bg >= 70)
    )
    peers = [q for q in past if matches(sig, q.sig)]
    r.limit = anchor(
        [q for q in peers if q.normal and (r.bg is None or abs(q.bg - r.bg) <= 15)],
        False,
    )
    r.personal = (
        anchor(
            [
                q
                for q in peers
                if q.own
                and q.full == clip
                and abs(q.median - bg) <= 5
                and abs((r.start - q.start + DAY // 2) % DAY - DAY // 2) <= 60
            ],
            True,
        )
        if r.eligible
        else 0
    )


def short_start(r, sig, level, yesterday, state):
    t = sig.t
    sig.avg = level
    r.short = sig
    peers = [q for q in state.past if q.short and matches(sig, q.short)]
    times = [q.short.t for q in peers]
    fast = len({q.start // DAY for q in peers}) >= 2 and (
        sum(t - u < DAY for u in times) >= 2
        or t - times[-1] < min(DAY / 2, np.median(np.diff(times)) / 2)
    )
    pulse = False
    if fast:
        fresh = not any(t - u < DAY and abs(m - sig.mean) <= 3 for u, m in state.bursts)
        if fresh:
            state.bursts.append((t, sig.mean))
        pulse = fresh or sig.mean >= 98
    agree = [q for q in peers if abs(q.short.avg - level) <= 4]
    r.irregular = any(
        q.start // DAY != u.start // DAY
        and 240 <= (q.start - u.start) % DAY <= DAY - 240
        for q in agree
        for u in agree
    )
    r.due = not any(
        t - u < 3 * DAY and abs(m - sig.mean) <= 3 for u, m in state.reminders
    )
    r.guard = bool(yesterday) and any(
        abs(r.start - q.start - DAY) <= 120 for q in agree
    )
    r.escape = min(90, max((q.length for q in agree), default=0) + 10)
    r.local_sum = 0.0
    r.recent = []
    return pulse


def recurrence_hit(r, state, y, v, i, t, f: Windows) -> bool:
    """Check reminder, recurrence and overrun once a fixed shift qualifies."""
    age = t - r.start
    # Guard uses a local 24-sample sum starting at the first fixed shift.
    begin = i - (t - r.short.t) - 23
    if r.irregular or r.guard:
        lo = max(begin, r.summed - t + i + 1) if r.summed is not None else begin
        for j in range(lo, i + 1):
            r.local_sum += float(y[j] * v[j])
            r.recent.append(r.local_sum)
        r.summed = t
        r.recent = r.recent[-25:]
        count = int(v[i - 23 : i + 1].sum())
        avg = (r.local_sum - (r.recent[0] if len(r.recent) == 25 else 0)) / max(
            1, count
        )
        visible = (
            count >= 22 and (v[i - 23 : i + 1] & (y[i - 23 : i + 1] >= 86)).sum() >= 21
        )
        overdue = visible and age + 1 > r.escape and avg >= 90
    else:
        visible = False
        avg = 0.0
        overdue = False
    fire = (
        (r.due or overdue or (visible and avg >= 98))
        if r.irregular
        else f.fixed[i] and not f.yesterday[i]
    )
    if fire:
        r.similar = True
        state.reminders.append((t, r.short.mean))
    return bool(fire or (r.guard and overdue))


def active_tick(r, state, y, v, i, t, f: Windows) -> bool:
    """Supplement CPU at most once per run, respecting prior Hybrid hits."""
    _, _, dense, fixed, rise, hold, clip, yesterday, _ = f
    a = r.start
    age = t - a
    if r.sig is None:
        if not (rise[i] or hold[i] or clip[i]):
            return False
        qualify(r, signature(y, v, i, t), clip[i], state.past)
    grouped = False
    if fixed[i] and r.short is None:
        start = i - 23
        local = y[start : i + 1][v[start : i + 1]]
        grouped = short_start(
            r, signature(y, v, i, t), float(local.mean()), yesterday[i], state
        )
    if r.short is not None and not r.similar:
        grouped = recurrence_hit(r, state, y, v, i, t, f) or grouped
    if r.sent or state.last_cpu >= a:
        return False
    limit = r.limit
    if limit >= 120:
        grouped = False
    if limit and age >= deadline(limit) and dense[i]:
        grouped = True
    if (
        not limit
        and t == r.sig.t
        and ((rise[i] and not fixed[i]) or (hold[i] and not rise[i]))
    ):
        grouped = True
    if grouped or clip[i]:
        r.triggered = True
    if not r.triggered:
        return False
    if (
        r.personal
        and not (clip[i] and not r.full)
        and not (age >= deadline(r.personal) and dense[i])
    ):
        return False
    r.sent = True
    return True


class Context:
    def __init__(self) -> None:
        self.state = State()
        self.x = np.empty((0, 2))
        self.v: np.ndarray = np.empty(0, bool)

    def record_hits(self, hits: np.ndarray) -> None:
        indices = np.flatnonzero(hits.any(axis=1))
        if len(indices):
            self.state.last_hit = self.state.tick - len(hits) + int(indices[-1])

    def push(
        self, x: np.ndarray, v: np.ndarray, h: np.ndarray
    ) -> tuple[np.ndarray, np.ndarray]:
        """Consume new slots once. Return final hits and RAM replacement mask."""
        if (
            not len(v)
            or x.shape != h.shape
            or x.shape != (len(v), 2)
            or v.dtype != bool
            or h.dtype != bool
            or not np.isfinite(x).all()
        ):
            raise ValueError("Invalid chunk")
        s = self.state
        tick = s.tick
        n = len(self.v)
        offset = tick - n
        x = np.vstack((self.x, x))
        v = np.r_[self.v, v]
        drop = max(0, len(v) - KEEP)
        f = features(x, v, np.r_[np.zeros(n, bool), h[:, 1]], s, drop)
        z = h.copy()
        z[:, 1] = f.ram[n:]
        y = x[:, 0]
        previous = np.maximum.accumulate(
            np.where(h[:, 0], tick + np.arange(len(h)), s.last_cpu)
        )
        for index in np.flatnonzero(f.hot[n:]):
            i = int(index) + n
            t = offset + i
            s.last_cpu = int(previous[index])
            r = s.active
            if r is None or t - r.last > 5:
                if r is not None and r.sig is not None and r.last + 11 > offset:
                    s.pending.append(r)
                pre = slice(max(0, i - 60), i)
                bg = y[pre][v[pre]]
                r = Run(
                    start=t,
                    last=t,
                    bg=float(bg.mean()) if len(bg) >= 48 else None,
                    median=float(np.median(bg)) if len(bg) >= 48 else None,
                )
                s.active = r
            r.last = t
            while s.pending and s.pending[0].last + 11 <= t:
                recover(s, s.pending.pop(0), y, v, offset)
            if f.dense[i] and (r.sig is None or r.short is None):
                prune(s, t)
            if active_tick(r, s, y, v, i, t, f):
                z[index, 0] = True
        s.last_cpu = int(previous[-1])
        s.tick += len(h)
        r = s.active
        if r is not None and s.tick - r.last > 5:
            if r.sig is not None:
                s.pending.append(r)
            s.active = None
        while s.pending and s.pending[0].last + 11 <= s.tick:
            recover(s, s.pending.pop(0), y, v, offset)
        prune(s, s.tick)
        self.record_hits(z)
        if drop:
            # Preserve causal fill across outages longer than the stored tail.
            dropped = np.flatnonzero(v[:drop])
            if len(dropped):
                cpu, ram = x[dropped[-1]]
                s.fill_seed = (float(cpu), float(ram))
        self.x = x[drop:].copy()
        self.v = v[drop:].copy()
        return z, f.high_background[n:]


def prune(s: State, t: int) -> None:
    s.past = [q for q in s.past if t - q.start <= 7 * DAY]
    s.reminders = [(u, m) for u, m in s.reminders if t - u < 3 * DAY]
    s.bursts = [(u, m) for u, m in s.bursts if t - u < DAY]
