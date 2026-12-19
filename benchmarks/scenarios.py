"""Synthetic workloads and independent, single-resource interventions."""

from dataclasses import dataclass

import numpy as np
from scipy.signal import lfilter

from mona_core.detectors.boosting import DAY, WEEK

SPLITS = ("validation", "holdout")
WORKLOADS = ("batch", "interactive")
CASES = (
    "cpu-steady",
    "cpu-noisy",
    "cpu-gradual",
    "cpu-intermittent",
    "ram-step",
    "ram-smooth",
    "ram-variable",
)


@dataclass(frozen=True)
class Incident:
    case: str
    start: int
    demand: np.ndarray

    @property
    def channel(self):
        return 0 if self.case.startswith("cpu-") else 1

    @property
    def stop(self):
        return self.start + len(self.demand)

    def inject(self, control):
        """Add pressure without reducing an already high load."""
        branch = control[self.start : self.stop].copy()
        trace = branch[:, self.channel]
        np.maximum(trace, self.demand, out=trace)
        return branch


def background(rng, workload):
    """Generate two weeks of normal operation, including legitimate saturation."""
    n = 2 * WEEK
    phase = (np.arange(n) % DAY) / DAY
    active = ((phase > 0.32) & (phase < 0.77)).astype(float)
    if workload == "batch":
        active = 1 - active
    noise = lfilter([1], [1, -0.94], rng.normal(size=(2, n)))
    cpu = rng.uniform(8, 28) + active * rng.uniform(22, 40) + 3 * noise[0]
    ram = rng.uniform(32, 54) + 0.22 * cpu + 0.55 * noise[1]
    # Cache fills gradually and is reclaimed periodically.
    ram += 12 * ((np.arange(n) / rng.uniform(300, 1300)) % 1)
    anchor = rng.integers(180, 600) if workload == "batch" else rng.integers(1100, 1900)
    for day in range(14):
        offset = day * DAY
        if rng.random() < (0.9 if workload == "batch" else 0.3):
            start = offset + anchor + rng.integers(-45, 46)
            length = rng.integers(20, 100)
            cpu[start : start + length] = rng.uniform(89, 100) + rng.normal(
                0, rng.uniform(0.2, 2.5), length
            )
        if rng.random() < 0.4:
            start = offset + rng.integers(0, DAY - 180)
            length = rng.integers(30, 180)
            ram[start : start + length] = rng.uniform(85, 99) + rng.normal(
                0, 0.7, length
            )
        for _ in range(12):
            start = offset + rng.integers(0, DAY - 16)
            cpu[start : start + rng.integers(2, 16)] += rng.uniform(30, 85)

    observed = rng.random(n) >= rng.uniform(0.002, 0.035)
    for _ in range(10):
        start = rng.integers(1, n - 60)
        observed[start : start + rng.integers(4, 60)] = False
    observed[0] = True
    values = np.column_stack((cpu, ram)).clip(0, 100).round(1)
    return values, observed


def incident(rng, case, week, values):
    cpu = case.startswith("cpu-")
    length = int(rng.integers(24, 101) if cpu else rng.integers(40, 181))
    start = week * WEEK + int(rng.integers(WEEK - length + 1))
    peak = rng.uniform(91, 100)
    demand = np.full(length, peak)
    if case == "cpu-steady":
        demand += rng.normal(0, rng.uniform(0, 0.6), length)
    elif case == "cpu-noisy":
        demand += rng.normal(0, rng.uniform(2, 6), length)
    elif case == "cpu-intermittent":
        period = rng.integers(5, 15)
        demand[np.arange(length) % period < rng.integers(1, 4)] -= rng.uniform(7, 28)
    elif case == "ram-step":
        if rng.random() < 0.5:
            demand += rng.normal(0, rng.uniform(0.2, 2), length)
    elif case in ("cpu-gradual", "ram-smooth", "ram-variable"):
        rise = int(length * rng.uniform(0.45 if cpu else 0.7, 1.0))
        weights = np.ones(rise)
        if case == "ram-variable":
            weights = rng.lognormal(0, 1.4, rise)
        base = min(values[start, 0 if cpu else 1], peak)
        demand[:rise] = base + (peak - base) * weights.cumsum() / weights.sum()
        demand += rng.normal(0, 0.25 if case == "ram-smooth" else 1, length)
    else:
        raise ValueError(case)
    return Incident(case, start, demand.clip(0, 100).round(1))


def device(seed, split, index):
    """Keep device identity stable when increasing the fleet or changing a case."""
    key = [0x4D4F4E41, SPLITS.index(split), seed, index]
    workload = WORKLOADS[index % len(WORKLOADS)]
    values, observed = background(np.random.default_rng([*key, 0]), workload)
    incidents = [
        incident(np.random.default_rng([*key, 1, week, k, repeat]), case, week, values)
        for week in range(2)
        for k, case in enumerate(CASES)
        for repeat in range(3)
    ]
    return workload, values, observed, incidents
