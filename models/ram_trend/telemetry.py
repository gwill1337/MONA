"""Synthetic background telemetry for the MONA Trend classifier."""

import numpy as np
from scipy.signal import lfilter

DAY = 2880

WARM = 14 * DAY

N = 28 * DAY

LABELS = {
    1: "Request burst",
    2: "Scheduled job",
    4: "Ordinary load plateau",
    8: "Memory job or reclaim",
}


def jitter(rng, n, local, correlation):
    return lfilter(
        [np.sqrt(1 - correlation**2)], [1, -correlation], rng.normal(0, local, n)
    )


def generate(seed):
    rng = np.random.default_rng(seed)
    t = np.arange(N)
    day = t // DAY
    slot = t % DAY
    weekend = day % 7 >= 5
    quantity = rng.uniform(0.8, 1.25)
    floor = (19, 39, 62)[seed % 3] + rng.uniform(-4, 4)
    ram_floor = rng.uniform(35, 66)
    start = rng.normal(8 * 120, 32, 28)[day]
    stop = rng.normal(18 * 120, 50, 28)[day]
    ramp = np.minimum(
        np.clip((slot - start) / 140, 0, 1), np.clip((stop - slot) / 160, 0, 1)
    )
    envelopes = (0.45 + 0.55 * (~weekend)) * ramp
    variation = rng.uniform(0.75, 1.3, 28)[day]
    cpu = floor + quantity * variation * 16 * envelopes + rng.normal(0, 1.55, 28)[day]
    cpu += jitter(rng, N, 1.25, 0.82) + rng.normal(0, 0.65, N)
    ram = ram_floor + quantity * 3 * envelopes + rng.normal(0, 0.85, 28)[day]
    ram += jitter(rng, N, 0.52, 0.97) + rng.normal(0, 0.24, N)
    rps = np.maximum(4, 15 + 20 * envelopes)
    task = np.zeros((N, 3))
    mask = np.zeros(N, dtype=np.uint8)
    events = {s: 0 for s in LABELS}

    def pulse(k, n, a, b, flag, style, job=None):
        n = min(n, N - k)
        if n < 3:
            return
        if style == "burst":
            w = np.r_[1.0, rng.uniform(0.67, 1.18, n - 2), 0.45]
        elif style == "plateau":
            w = np.ones(n) + jitter(rng, n, 0.12, 0.65)
            w[:3] *= [0.55, 0.85, 1.0]
            w[-3:] *= [1.0, 0.82, 0.55]
        elif style == "reclaim":
            w = np.exp(-np.arange(n) / (n / 2))
        else:
            w = np.clip(
                np.minimum(
                    (np.arange(n) + 1) / (n * 0.20), (n - np.arange(n)) / (n * 0.18)
                ),
                0,
                1,
            )
            w *= 1 + jitter(rng, n, 0.10, 0.76)
        if flag in (1, 4):
            rps[k : k + n] += a * w / 0.65
        if job is not None:
            task[k : k + n, job] += 1 if style == "plateau" else w
        cpu[k : k + n] += a * w
        ram[k : k + n] += b * w
        mask[k : k + n] |= flag
        if k >= WARM:
            events[flag] += 1

    shift = rng.integers(-65, 65)
    for d in range(28):
        offset = d * DAY
        regular = d % 7 < 5
        for _ in range(rng.poisson((31 if regular else 18) * quantity)):
            hrs = rng.normal(13, 3.4) if rng.random() < 0.8 else rng.uniform(0, 24)
            k = offset + int(np.clip(120 * hrs, 0, DAY - 1))
            pulse(
                k,
                int(rng.integers(2, 17)),
                rng.uniform(3, 22),
                rng.uniform(0, 2.5),
                1,
                "burst",
            )
        for job, clock in enumerate((2.5, 12.8, 19.5)):
            if rng.random() < (0.91 if regular else 0.66):
                k = offset + int(clock * 120 + shift + rng.normal(0, 23))
                pulse(
                    k,
                    int(rng.integers(28, 100)),
                    rng.uniform(6, 22),
                    rng.uniform(0.5, 5),
                    2,
                    "scheduled",
                    job,
                )
        for _ in range(rng.poisson(3.3)):
            k = offset + int(rng.integers(90, DAY - 130))
            pulse(
                k,
                int(rng.integers(32, 145)),
                rng.uniform(3.5, 9.5),
                rng.uniform(0, 2.8),
                4,
                "plateau",
            )
        for _ in range(rng.poisson(2.0)):
            k = offset + int(rng.integers(90, DAY - 120))
            size = rng.uniform(3.0, 8.5) * rng.choice([-1.0, 1.0], p=[0.4, 0.6])
            pulse(
                k,
                int(rng.integers(22, 154)),
                rng.uniform(0, 4),
                size,
                8,
                "reclaim" if size < 0 else "scheduled",
            )
    # Traffic drift across the month. Context contains observable traffic, not the hidden CPU label.
    drift = np.maximum(0, day - 9) * quantity * 0.48 * envelopes
    cpu += drift
    rps += drift / 0.65
    rps = np.maximum(0, rps + rng.normal(0, 1.15, N))
    x = np.clip(np.column_stack([cpu, ram]), 0, 100)
    rng = np.random.default_rng(seed + 930000)
    days = rng.choice(np.arange(14, 28), 6, replace=False)
    slots = sorted(
        [
            d * DAY + h * 120 + int(rng.integers(-36, 37))
            for d, h in zip(days, [2, 6, 9, 13, 17, 21])
        ]
    )
    return x, rps, task, mask, events, slots


def avg(a, n):
    cs = np.r_[0.0, np.cumsum(a)]
    i = np.arange(1, len(cs))
    lo = np.maximum(0, i - n)
    return (cs[i] - cs[lo]) / (i - lo)


def telemetry(seed):
    x, rps, task, flags, _, slots = generate(seed)
    rng = np.random.default_rng(seed + 90124)
    # Desktop/lab launches, ordinary service batch jobs and near-limit cache.
    for d in range(28):
        j = d * DAY
        for _ in range(rng.poisson(5)):
            k = j + int(rng.integers(60, DAY - 120))
            span = int(rng.integers(1, 4))
            x[k : k + span, 0] = np.maximum(x[k : k + span, 0], rng.uniform(92, 100))
        for _ in range(rng.poisson(0.9)):
            k = j + int(rng.integers(60, DAY - 120))
            span = int(rng.integers(5, 21))
            x[k : k + span, 0] = np.maximum(x[k : k + span, 0], rng.uniform(86, 98))
            task[k : k + span, 0] = 1
        for _ in range(rng.poisson(0.45)):
            k = j + int(rng.integers(60, DAY - 120))
            span = int(rng.integers(16, 100))
            x[k : k + span, 1] = np.maximum(x[k : k + span, 1], rng.uniform(72, 88))
    server = (seed // 3) % 2 == 0
    if not server:
        rps[:] = 0
        task[:] = 0
    latency = 13 + 0.32 * rps + rng.lognormal(0.7, 0.50, N)
    queue = rng.poisson(0.7 + 0.005 * rps).astype(float)
    if server:
        for _ in range(100):
            j = int(rng.integers(200, N - 40))
            span = int(rng.integers(2, 14))
            latency[j : j + span] += rng.uniform(8, 44)
            queue[j : j + span] += rng.integers(1, 7)
    return x, np.column_stack([rps, task]), latency, queue, server, slots


def workload(seed, stress):
    x, f, lat, q, server, slots = telemetry(seed)
    observed = np.ones(N, bool)
    if stress:
        rng = np.random.default_rng(seed + 92713)
        server = True
        if not f[:, 0].any():
            _, rps, tasks, *_ = generate(seed)
            f = np.column_stack([rps, tasks])
        days = np.arange(N) // DAY
        hour = np.arange(N) % DAY / 120
        sched = np.clip(np.minimum((hour - 6.5) / 2, (21.5 - hour) / 2), 0, 1)
        step = (days >= 19) * rng.uniform(4, 10)
        x[:, 0] += sched * (rng.uniform(2, 7) + step) + rng.normal(0, 1.1, 28)[days]
        f[:, 0] += sched * step / 0.65
        for day in range(28):
            offset = DAY * day
            # Nightly reports, midday batch runs, afternoon flash demand.
            for clock in (2, 12, 17.5):
                j = offset + int((clock + rng.normal(0, 0.3)) * 120)
                n = int(rng.integers(25, 100))
                wave = np.sin(np.linspace(0, np.pi, n)) ** 0.23
                amp = rng.uniform(9, 25)
                x[j : j + n, 0] += wave * amp
                if clock == 17.5:
                    f[j : j + n, 0] += wave * amp / 0.65
                    lat[j : j + n] += wave * rng.uniform(8, 38)
                    q[j : j + n] += wave * rng.uniform(1, 7)
                else:
                    f[j : j + n, 1] += wave
                    x[j : j + n, 1] += wave * rng.uniform(2, 8)
            for _ in range(2):
                j = offset + int(rng.integers(60, DAY - 200))
                n = int(rng.integers(8, 28))
                observed[j : j + n] = False
        x = np.clip(x, 0, 100)
    return x, f, lat, q, server, slots, observed
