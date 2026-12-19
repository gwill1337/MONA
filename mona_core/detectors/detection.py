"""MONA Hybrid uses MONA Shape for CPU and MONA Trend for RAM until a profile applies."""

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from mona_core.detectors.anomaly_core import TICK, as_utc, fill, grid
from mona_core.detectors.boosting import (
    DAY,
    WINDOW,
    Profile,
    features,
    margin,
    ram_margin,
)
from mona_core.detectors.context import Context
from mona_core.detectors.detector_names import ADAPTIVE_GB, HYBRID, SHAPE, TREND

DETECTION_LOOKBACK_MINUTES = 5
MERGE_TICKS = 15
# MONA Shape needs two readings. MONA Trend and MONA Adaptive GB use three for model confirmation.
WARMUP = 4


def _minimum(values, count):
    return sliding_window_view(
        np.pad(values, (count - 1, 0), constant_values=-np.inf), count
    ).min(1)


def _shape(h):
    y = h[:, -24:]
    d = np.diff(y)
    mu = y.mean(1)

    # Four paths. Penalize clipping and complete recoveries rather than treating 100 as unique.
    p = np.mean(y >= 95, 1)
    change = np.abs(d)
    clipped = np.mean(y >= 99.99, 1)
    level = np.clip((mu - 90) / 9, 0, 1)
    plateau = level + 0.24 * p - 0.45 * clipped - 0.15 * np.mean(change > 2, 1)
    scatter = level + 0.42 * np.mean(change > 1.8, 1) - 0.32 * clipped
    # A sequence of several rises followed by saturation, without a single dominant jump.
    ramp = h[:, -38:-8].reshape(-1, 10, 3).mean(2)
    g = np.diff(ramp, axis=1)
    rise = np.maximum(0, g.sum(1))
    distributed = np.clip((rise - g.max(1)) / 30, 0, 1) * np.mean(g > 0.35, 1)
    climb = distributed + 0.68 * np.clip((y[:, -8:].mean(1) - 91) / 7, 0, 1)
    # Deep short dips with a fast rebound on a mostly high plateau.
    low = y[:, 2:-2]
    depth = np.minimum(y[:, :-4], y[:, 4:]) - low
    rebounds = np.sum((depth > 4) & (low < 94), 1)
    cycling = 0.72 * p + 0.65 * np.tanh(rebounds / 2) + 0.14 * level
    scores = np.stack([plateau, scatter, climb, cycling])
    return scores.max(0), scores.argmax(0)


def memory_step(y, ages):
    # Score abrupt changes separately so a veto here cannot block a slow leak.
    score = np.full(len(y), -100.0)
    for w in [11, 16, 24]:
        high = y[:, -w:]
        before = y[:, -w - 6 : -w]
        change = high.mean(1) - before.mean(1)
        visible = ages >= w + 5
        jump = high[:, 0] - before[:, -1]
        eligible = (high.min(1) > 88.5) & (change > 12) & (jump > 8) & visible
        spread = high.std(1)
        jitter = np.diff(high, axis=1).std(1)
        flat = np.ptp(high, axis=1) < 0.015
        strength = np.where(
            flat, 5.0, np.minimum(3.0, jitter) + np.minimum(2.0, spread)
        )
        score = np.maximum(
            score, np.where(eligible, strength + 0.004 * change + 0.001 * w, -100)
        )
    cold = (ages < 30) & (y[:, -11:].min(1) > 88.7)
    return np.where(cold, 6 + np.mean(y[:, -11:], 1) * 0.001, score)


def _ram_candidates(y, seen):
    """MONA Trend gate, including repeated-step exceptions on sparse windows."""
    mean = y[:, -6:].mean(1)
    selected = (mean >= 82) & (seen[:, -10:].sum(1) >= 8)
    # All ordinary step/cold rules already require nine samples out of ten.
    rare = np.flatnonzero(~selected & (mean > 83) & seen[:, -1])
    if not len(rare):
        return selected & seen[:, -1]
    for w in (54, 94):
        v = y[rare, -w:]
        d = np.diff(v)
        repeated = (
            sum((part.max(1) > 2.3) for part in np.array_split(d, 3, axis=1)) >= 3
        )
        selected[rare] |= (
            (mean[rare] >= 88.5)
            & repeated
            & (d.min(1) > -3)
            & (v[:, -5:].mean(1) > v[:, :5].mean(1) + 10)
            & (seen[rare, -w:].mean(1) > 0.92)
        )
    for w in (54, 90, 114):
        v = y[rare, -w:]
        d = np.diff(v)
        parts = np.array_split(d, 3, axis=1)
        repeated = sum((p.max(1) > 2.1) for p in parts) >= 3
        steady = (
            (np.stack([p.sum(1) for p in parts]).min(0) > 1.5)
            & (np.median(abs(np.diff(v[:, -16:], n=2)), 1) > 0.22)
            & (v[:, -7:].mean(1) > v[:, -20:-13].mean(1) + 0.8)
        )
        steady &= (
            (d[:, -15:].min(1) < -0.24)
            & (mean[rare] > 87)
            & (np.median(abs(np.diff(v[:, -12:], n=2)), 1) > 0.31)
        )
        selected[rare] |= (
            (seen[rare, -w:].mean(1) > 0.96)
            & (d.min(1) > -3)
            & (d.max(1) < 10)
            & (mean[rare] - v[:, :6].mean(1) > 12)
            & (repeated | steady)
        )
    return selected & seen[:, -1]


def _adaptive(profile, slots, h, seen, k, base, gate, novel, exempt):
    y = h[:, :, k]
    candidates = base | (
        seen[:, -1]
        & (((y[:, -10:] >= (90 if k == 0 else 84)) & seen[:, -10:]).sum(1) >= 8)
    )
    p = np.full(len(y), -np.inf)
    if candidates.any():
        p[candidates] = margin(profile.trees[k], features(y[candidates]))
    p = _minimum(p, 3)
    allow = ~profile.habitual[k, slots % DAY] | exempt
    return allow & (((base & gate) & (p > -0.7)) | (novel & (p > 2.45)))


def _cpu(h, seen, profile, slots, warm):
    y = h[:, :, 0]
    ok = seen[:, -10:]
    eligible = seen[:, -1] & (ok.sum(1) >= 8) & (((y[:, -10:] >= 86) & ok).sum(1) >= 7)
    score, path = _shape(y)
    base = (
        _minimum(np.where(eligible, score, -np.inf), 2).astype("f")
        >= 1.1119887828826904
    )
    a = y[:, -20:]
    d = np.diff(a)
    jitter = abs(d).mean(1)
    ramp = np.diff(y[:, -36:-6].reshape(-1, 10, 3).mean(2))
    climb = (ramp.sum(1) - ramp.max(1) > 16) & ((ramp > 0.4).sum(1) >= 5)
    dip = ((d > 5).sum(1) >= 2) & ((d < -5).sum(1) >= 2)
    cold = base & (climb | dip | (jitter < 0.85) | (jitter >= 2.1))
    reason = np.array(
        [
            "sustained pressure",
            "noisy saturation",
            "distributed rise",
            "repeated rebounds",
        ]
    )[path]
    if profile is None:
        return cold, reason
    level = a[:, -10:].mean(1)
    gate = (level >= 93) & ((a[:, -16:] > 88).sum(1) >= 12)
    novel = (level >= 95) & ((a >= 93).sum(1) >= 16)
    exempt = (level > 99) & (y[:, -30:].min(1) > 95)
    ml = _adaptive(profile, slots, h, seen, 0, base, gate, novel, exempt)
    pressure = (level >= 97) & ((a >= 94).sum(1) >= 16) & (jitter > 1.5)
    confirmed = climb | dip | (jitter >= 2.2) | ((a.mean(1) >= 97) & (jitter < 0.68))
    hit = ml & ((gate & base) | pressure | climb) & confirmed
    return np.where(warm, hit, cold), np.where(
        base, reason, "unusual sustained pressure"
    )


def _ram(h, seen, ages, profile, slots, warm):
    y = h[:, :, 1]
    candidates = _ram_candidates(y, seen)
    p = np.full(len(y), -np.inf)
    if candidates.any():
        p[candidates] = ram_margin(h[candidates])
    step = candidates & (memory_step(y, ages) >= 2.702159881591797)
    base = step | (_minimum(p, 3) >= 5.148765563964844)
    b = y[:, -60:].reshape(-1, 6, 10).mean(2)
    level = b[:, -1]
    d = np.diff(b)
    trend = (
        ((d > 0.3).sum(1) >= 4)
        & (np.median(d, 1) > 0.6)
        & (d.max(1) < 0.72 * np.maximum(1, d.sum(1)))
        & (level >= 86)
    )
    cold = base & (trend | (level >= 95.5))
    reason = np.where(
        trend,
        "distributed growth",
        np.where(step, "held step or high startup", "sustained pressure"),
    )
    if profile is None:
        return cold, reason
    growth = ((d > 0.35).sum(1) >= 4) & (np.median(d, 1) > 0.65) & (level >= 86)
    gate = growth | (level >= 96)
    novel = (growth & (level >= 90)) | (level >= 98)
    ml = _adaptive(
        profile, slots, h, seen, 1, base, gate, novel, growth | (level >= 98.5)
    )
    return np.where(warm, ml & (trend | (level >= 98)), cold), reason


def advance(context: Context, data, valid, origin, profile, switch):
    """Evaluate only unseen slots with enough prior predictions for confirmation."""
    start = context.state.tick
    prefix = WINDOW - 1 + WARMUP
    tail = context.x[-prefix:]
    # Seed the left boundary even when every stored slot is missing.
    seed = context.state.fill_seed
    earlier = np.flatnonzero(context.v[:-prefix])
    if len(earlier):
        seed = context.x[earlier[-1]]
    pad = prefix - len(tail)
    seen = np.r_[np.zeros(pad, bool), context.v[-prefix:], valid]
    values = np.vstack((seed, np.zeros((pad, 2)), tail, data))
    filled = fill(values, np.r_[True, seen])[1:]
    h = sliding_window_view(filled, WINDOW, axis=0).transpose(0, 2, 1)
    seen = sliding_window_view(seen, WINDOW)
    ages = np.arange(start - WARMUP, start + len(valid))
    times = origin + ages * TICK
    warm = (
        times >= switch
        if profile is not None and switch is not None
        else np.zeros(len(times), bool)
    )
    slots = (
        np.rint((times - profile.origin) / TICK).astype(int)
        if profile is not None
        else ages
    )
    cpu, cpu_reason = _cpu(h, seen, profile, slots, warm)
    # Context uses only CPU base hits and independently owns high-background
    # RAM. Mixed batches keep the complete confirmation and warm-up windows.
    base = np.zeros_like(data, dtype=bool)
    base[:, 0] = cpu[WARMUP:]
    final, high = context.push(data, valid, base)
    if high.all():
        ram_reason = np.full(len(ages), "")
    else:
        ram, ram_reason = _ram(h, seen, ages, profile, slots, warm)
        final[~high, 1] = ram[WARMUP:][~high]
        context.record_hits(final)
    contextual = np.column_stack((final[:, 0] & ~base[:, 0], high))
    return (
        final,
        contextual,
        h[WARMUP:],
        warm[WARMUP:],
        cpu_reason[WARMUP:],
        ram_reason[WARMUP:],
    )


def detect(
    rows,
    origin,
    cutoff,
    profile: Profile | None = None,
    switch=None,
    *,
    previous=None,
    context: Context | None = None,
    stop: int | None = None,
    resume: bool = False,
):
    """Consume one aligned batch. Replays before cutoff seed state without opening."""
    if context is None:
        context = Context()
        context.state.tick = max(
            0, round((as_utc(rows[0].timestamp).timestamp() - origin) / TICK)
        )
    first = context.state.tick
    if stop is None:
        stop = round((as_utc(rows[-1].timestamp).timestamp() - origin) / TICK) + 1
    if stop <= first:
        return []
    data, valid, sources = grid(rows, origin, stop - first, offset=first)
    if not sources:
        context.push(data, valid, np.zeros_like(data, dtype=bool))
        return []
    final, contextual, h, warm, cpu_reason, ram_reason = advance(
        context, data, valid, origin, profile, switch
    )
    if as_utc(sources[max(sources)].timestamp).timestamp() < cutoff:
        return []
    ages = np.arange(first, stop)
    cpu, ram = final.T
    hits = np.flatnonzero(cpu | ram)
    if resume:
        # Replayed, unpublished hits cannot own an episode. Only a stored
        # opening can absorb fresh evidence across the publication boundary.
        hits = np.asarray(
            [i for i in hits if as_utc(sources[i].timestamp).timestamp() >= cutoff],
            dtype=int,
        )
    result = []
    previous_slot = None
    if previous is not None and previous.last_hit_at is not None:
        previous_slot = round(
            (as_utc(previous.last_hit_at).timestamp() - origin) / TICK
        )
    for segment in np.split(hits, np.flatnonzero(np.diff(hits) > MERGE_TICKS) + 1):
        if not len(segment):
            continue
        i = segment[0]
        row = sources[i]
        end = as_utc(sources[segment[-1]].timestamp)
        if end.timestamp() < cutoff:
            continue
        extending = previous_slot is not None and ages[i] <= previous_slot + MERGE_TICKS
        if extending and ages[segment[-1]] <= previous_slot:
            continue
        if not extending and as_utc(row.timestamp).timestamp() < cutoff:
            continue

        explanation = previous.reason if extending else ""
        pressure = []
        for j in segment:
            if extending and ages[j] <= previous_slot:
                continue
            for k, label, initial_method, hit, reason in [
                (0, "CPU", SHAPE, cpu, cpu_reason),
                (1, "RAM", TREND, ram, ram_reason),
            ]:
                if hit[j]:
                    method = ADAPTIVE_GB if warm[j] else initial_method
                    mean = h[j, -10:, k].mean()
                    if j == i:
                        pressure.append(mean)
                    path = f"{method} · {label} {reason[j]}"
                    if contextual[j, k]:
                        cause = (
                            "CPU sustained pressure"
                            if k == 0
                            else "RAM pressure above high baseline"
                        )
                        path = f"{HYBRID} · {cause}"
                    if path not in explanation:
                        if explanation:
                            explanation += " | "
                        explanation += f"{path} (5 min mean {mean:.1f}%)"
        if extending:
            previous.last_hit_at = end
            previous.reason = explanation
            continue
        result.append(
            dict(
                metric_id=row.id,
                cpu=row.cpu,
                ram=row.ram,
                device=row.device,
                timestamp=as_utc(row.timestamp),
                last_hit_at=end,
                reason=explanation,
                score=round(float(max(pressure)) / 100, 4),
            )
        )
    return result
