"""Replay the five background families used to fit the original classifier."""

import numpy as np
import telemetry as ref
from numpy.lib.stride_tricks import sliding_window_view
from scipy.signal import lfilter

DAY = ref.DAY
N = 14 * DAY
FLEETS = ("server", "shift", "unseen", "transfer", "blind")


def altered_workload(seed, mode):
    cpu_ram, service, latency, queue, server, slots, observed = ref.workload(seed, True)
    if mode == "server":
        return cpu_ram, service, latency, queue, server, slots, observed
    rng = np.random.default_rng(seed + 177049)
    cpu, ram = cpu_ram.T
    regime = seed % 3
    anchor = rng.integers(300, ref.DAY - 300)
    batch_level = rng.uniform(92, 100.3)
    ram_cap = rng.uniform(84, 94)
    for day in range(28):
        start = day * ref.DAY
        if rng.random() < (0.82 if regime != 0 else 0.50):
            j = start + anchor + int(rng.normal(0, 19 if mode == "mixed" else 29))
            n = int(rng.integers(16, 77))
            t = np.linspace(0, 1, n)
            load = batch_level + rng.normal(0, 0.8, n)
            if regime == 1:
                load -= 4 * (np.sin(t * np.pi * 4) > 0.78)
            envelope = np.minimum(t * 9, np.minimum(1, (1 - t) * 12))
            cpu[j : j + n] += np.maximum(0, load - cpu[j : j + n]) * envelope
        if rng.random() < (0.12 if mode == "mixed" else 0.24):
            j = start + rng.integers(80, ref.DAY - 120)
            n = int(rng.integers(8, 26))
            high = rng.uniform(92, 99.7)
            pulse = high - np.abs(rng.normal(0, 1.1, n))
            cpu[j : j + n] = np.maximum(cpu[j : j + n], pulse)
        if rng.random() < 0.25:
            j = start + rng.integers(80, ref.DAY - 350)
            n = int(rng.integers(65, 225))
            t = np.linspace(0, 1, n)
            cache = np.clip(np.minimum(t * 2.1, (1 - t) * 7), 0, 1)
            ram[j : j + n] += np.maximum(0, ram_cap - ram[j : j + n]) * cache
        if mode == "shift":
            # Sporadic missing scrapes as well as the older contiguous outages.
            observed[
                start + rng.choice(ref.DAY, size=4 + regime * 3, replace=False)
            ] = False
    np.clip(cpu_ram, 0, 100, out=cpu_ram)
    return cpu_ram, service, latency, queue, server, slots, observed


def telemetry_for(seed, mode):
    if mode == "original":
        return altered_workload(seed, "server")
    if mode == "shift":
        return altered_workload(seed, "shift")
    # A separate server workload family. Shift interactive peaks and create
    # a gradual change in utilization across the scored weeks.
    data = altered_workload(seed, "server")
    x, _, _, _, _, _, observed = data
    rng = np.random.default_rng(seed + 310033)
    ticks = np.arange(len(x))
    hours = (ticks % ref.DAY) / 120
    shape = np.clip(np.minimum((hours - 7) / 4, (19 - hours) / 4), 0, 1)
    drift = rng.uniform(-3.0, 5.0) * np.minimum((ticks // ref.DAY) / 24, 1)
    x[:, 0] = np.clip(x[:, 0] + drift * shape, 0, 100)
    for day in range(28):
        start = day * ref.DAY + int(rng.integers(850, 2000))
        length = int(rng.integers(9, 42))
        x[start : start + length, 0] = np.clip(
            x[start : start + length, 0] + rng.uniform(5, 14) * np.hanning(length),
            0,
            100,
        )
        if rng.random() < 0.55:
            observed[start + int(rng.integers(length))] = False
    return data


def alternative(r):
    t = np.arange(N)
    phase = np.cos(2 * np.pi * t / DAY + r.uniform(0, 6.28))
    cpu = r.uniform(17, 57) + r.uniform(6, 16) * phase + ref.jitter(r, N, 3, 0.91)
    ram = r.uniform(40, 70) + 3 * phase + ref.jitter(r, N, 1.2, 0.985)
    latency = 18 + 0.22 * cpu + r.gamma(2, 2, N)
    queue = r.poisson(0.6, N).astype(float)
    ok = r.random(N) > 0.004
    anchor = r.integers(150, 2400)
    for day in range(14):
        base = day * DAY
        for _ in range(r.poisson(14)):
            j = base + r.integers(0, DAY - 80)
            n = r.integers(4, 66)
            cpu[j : j + n] += r.uniform(10, 39) * np.hanning(n) ** 0.45
        if r.random() < 0.72:
            j = base + anchor + r.integers(-60, 60)
            n = r.integers(18, 82)
            cpu[j : j + n] = np.maximum(
                cpu[j : j + n], r.uniform(88, 99) + ref.jitter(r, n, 1.6, 0.6)
            )
        if r.random() < 0.55:
            j = base + r.integers(20, DAY - 300)
            n = r.integers(90, 275)
            target = r.uniform(78, 94)
            ram[j : j + n] += np.maximum(0, target - ram[j : j + n]) * (
                1 - np.exp(-np.arange(n) / 30)
            )
        j = base + r.integers(20, DAY - 50)
        ok[j : j + r.integers(4, 35)] = False
        j = base + r.integers(20, DAY - 50)
        latency[j : j + 15] += r.uniform(20, 95)
        queue[j : j + 15] += r.uniform(3, 9)
    return (
        np.clip(np.column_stack([cpu, ram]), 0, 100),
        None,
        latency,
        queue,
        None,
        None,
        ok,
    )


def background(r, n):
    t = np.arange(n)
    busy = (np.sin(t * 2 * np.pi / 2880 + r.uniform(0, 6.28)) > 0).astype(float)
    load = lfilter([0.025], [1, -0.975], busy)
    cpu = (
        r.uniform(12, 48)
        + load * r.uniform(10, 26)
        + lfilter([1], [1, -0.82], r.normal(0, 1.7, n))
    )
    ram = (
        r.uniform(39, 70)
        + load * 6
        + np.mod(t + r.integers(300), 300) / 60
        + r.normal(0, 0.32, n)
    )
    seen = r.random(n) > 0.003
    shift = r.integers(150, 2300)
    for i in range(14):
        for _ in range(r.poisson(12)):
            j = i * 2880 + r.integers(40, 2700)
            w = r.integers(4, 91)
            cpu[j : j + w] += r.uniform(8, 37) * np.hanning(w)
        if r.random() < 0.6:
            j = i * 2880 + shift + r.integers(-55, 56)
            w = r.integers(14, 73)
            cpu[j : j + w] = np.maximum(
                cpu[j : j + w], r.uniform(90, 100) + r.normal(0, 1.1, w)
            )
        if r.random() < 0.4:
            j = i * 2880 + r.integers(40, 2650)
            w = r.integers(36, 200)
            ram[j : j + w] = np.maximum(
                ram[j : j + w], r.uniform(80, 93) + r.normal(0, 0.25, w)
            )
        j = i * 2880 + r.integers(0, 2800)
        seen[j : j + r.integers(5, 26)] = False
    return (
        np.clip(np.column_stack([cpu, ram]), 0, 100),
        None,
        None,
        None,
        None,
        None,
        seen,
    )


def views(x):
    return sliding_window_view(x, 120, axis=0).transpose(0, 2, 1)


def candidates(x, ok, active, k):
    v = x[:, k]
    high = ref.avg(v >= 92, 10) >= 0.65 if not k else ref.avg(v, 6) >= 82
    return np.flatnonzero(active & ok & high & (ref.avg(ok, 10) >= 0.8))


def replay(seed, mode):
    rng = np.random.default_rng([seed, 51])
    if mode == "blind":
        data = background(rng, N)
    elif mode == "unseen":
        data = alternative(rng)
    else:
        data = telemetry_for(seed, "shift" if mode == "transfer" else mode)
    offset = int(rng.integers(0, N)) if mode == "transfer" else 0
    interval = slice(offset, offset + N)
    values = np.pad(data[0][interval], ((120, 0), (0, 0)))
    observed = np.pad(data[-1][interval], (120, 0))
    if mode == "transfer":
        values = values.round(1)
    indices = np.maximum.accumulate(np.where(observed, np.arange(len(values)), 0))
    return values[indices], observed, np.arange(len(values)) >= 120
