"""Causal Hybrid context windows. The longest lagged window needs 3000 samples."""

from typing import NamedTuple

import numpy as np

KEEP = 3100


class Windows(NamedTuple):
    ram: np.ndarray
    hot: np.ndarray
    dense: np.ndarray
    fixed: np.ndarray
    rise: np.ndarray
    hold: np.ndarray
    clip: np.ndarray
    yesterday: np.ndarray
    high_background: np.ndarray


def lag(x, n):
    z = np.zeros_like(x)
    z[n:] = x[:-n]
    return z


def total(x, n):
    a: np.ndarray = np.cumsum(x, dtype=float)
    a[n:] -= a[:-n]
    return a


def features(x, v, h, state, drop) -> Windows:
    # Carry original cumulative sums to avoid changing floating-point order
    # when a chunk drops its left prefix.
    old = state.carry

    def accumulator(name, arr):
        s: np.ndarray = np.cumsum(np.r_[old.get(name, 0.0), arr])
        old[name] = float(s[drop])

        def window(n):
            out = s[1:].copy()
            out[n:] -= s[1:-n]
            return out

        return window

    y = x[:, 1]
    diff = np.diff(y, prepend=state.prior)
    valid = v & np.r_[state.valid, v[:-1]]
    if drop:
        state.prior = float(y[drop - 1])
        state.valid = bool(v[drop - 1])
    volume = accumulator("ram", y * v)

    def avg(n):
        count = total(v, n)
        return count, np.round(volume(n) / np.maximum(count, 1), 5)

    # A full day ending an hour ago keeps new pressure out of the reference.
    # Before three observed hours, allow only critical high-background signals.
    count, mean = avg(2880)
    mature = lag(count, 120) >= 360
    base = np.where(mature, lag(mean, 120), lag(mean, 1))
    high = (base >= 84) & (lag(count, 1) >= 24)
    n, s = avg(20)
    ok = v & (n >= 17)
    fast, f = avg(8)
    critical = (v & (fast >= 7) & (f >= 98.5)) | (ok & (s >= 97.6))
    n2, m = avg(40)
    sd = np.sqrt(
        np.maximum(0, accumulator("sq", y * y * v)(40) / np.maximum(1, n2) - m * m)
    )
    quiet = ok & (n2 >= 36) & (m >= 93) & (sd <= 0.25) & (m - base >= 1.5)
    diffs = total(valid, 30)
    drift = accumulator("diff", valid * diff)(30) / np.maximum(1, diffs)
    jitter = np.sqrt(
        np.maximum(
            0,
            accumulator("delta", valid * diff**2)(30) / np.maximum(1, diffs) - drift**2,
        )
    )
    smooth = ok & (diffs >= 26) & (s >= 93) & (drift > 0.035) & (jitter < 0.39)
    reversal = total(valid & lag(valid, 1) & (diff * lag(diff, 1) < -0.5), 32)
    prior = valid & (y >= 93)
    samples = lag(total(prior, 2880), 120)
    rms = np.sqrt(
        lag(accumulator("high", prior * diff**2)(2880), 120) / np.maximum(1, samples)
    )
    noisy = (
        ok
        & (s >= 93.5)
        & (jitter >= 1.05)
        & (reversal >= 8)
        & (samples >= 120)
        & (jitter >= 1.35 * rms)
    )
    repeated = noisy & (total(noisy, 16) >= 12)
    mem = np.where(high, critical | (mature & (quiet | smooth | repeated)), h)
    # The CPU branch supplements existing hits on dense 12-minute windows.
    y = x[:, 0]
    volume = accumulator("cpu", y * v)
    seen = total(v, 24)
    level = volume(24) / np.maximum(1, seen)
    hot = v & (y >= 86)
    dense = hot & (seen >= 22) & (total(hot, 24) >= 21) & (level >= 90)
    count = lag(total(v, 60), 24)
    ref = lag(volume(60), 24) / np.maximum(1, count)
    fixed = dense & (count >= 48) & (level - ref >= 30)
    rise = dense & (count >= 48) & (level - ref >= np.clip(0.55 * (100 - ref), 15, 30))
    n = total(v, 90)
    hold = dense & (n >= 81) & (volume(90) >= 92 * n) & (total(hot, 90) >= 77)
    clip = dense & (total((y >= 99.99) & v, 24) >= 20)
    yesterday = lag(total((y >= 90) & v, 240), 2760) >= 20
    return Windows(mem, hot, dense, fixed, rise, hold, clip, yesterday, high)
