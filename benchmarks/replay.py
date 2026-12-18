"""Replay aligned telemetry with the runtime scorers and joint episode rules."""

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from benchmarks.scenarios import device
from mona_core.anomaly_core import fill
from mona_core.boosting import DAY, WEEK, WINDOW, fit_profile
from mona_core.detection import MERGE_TICKS, WARMUP, _cpu, _ram


def signals(values, observed, offset, profile):
    """Score every slot in bounded batches. The device origin is epoch zero."""
    filled = fill(values, observed)
    padded = np.pad(filled, ((WINDOW - 1, 0), (0, 0)))
    windows = sliding_window_view(padded, WINDOW, axis=0).transpose(0, 2, 1)
    masks = sliding_window_view(np.pad(observed, (WINDOW - 1, 0)), WINDOW)
    result = np.empty_like(values, dtype=bool)
    for start in range(0, len(values), DAY):
        # The minimum-score filters need preceding predictions across batches.
        first = max(0, start - WARMUP)
        end = min(start + DAY, len(values))
        h, seen = windows[first:end], masks[first:end]
        ages = np.arange(offset + first, offset + end)
        warm = ages >= WEEK
        cpu, _ = _cpu(h, seen, profile, ages, warm)
        ram, _ = _ram(h, seen, ages, profile, ages, warm)
        result[start:end] = np.column_stack((cpu, ram))[start - first :]
    return result


def openings(hits):
    """Return a mask of joint episode starts. A gap of exactly 15 ticks merges."""
    ticks = np.flatnonzero(hits.any(axis=1))
    starts = np.zeros(len(hits), dtype=bool)
    if len(ticks):
        starts[ticks[0]] = True
        starts[ticks[1:][np.diff(ticks) > MERGE_TICKS]] = True
    return starts


def score(case, control_hits, control_starts, branch_hits):
    """Only credit a new opening on the injected resource inside [start, stop)."""
    start, stop = case.start, case.stop
    prior = control_hits[max(0, start - MERGE_TICKS) : start]
    starts = openings(np.vstack((prior, branch_hits)))[len(prior) :]
    matched = np.flatnonzero(starts & branch_hits[:, case.channel])
    overlap = bool(control_starts[start:stop].any())
    return {
        "case": case.case,
        "start": start,
        "stop": stop,
        "control_opened": overlap,
        "delay_ticks": int(matched[0]) if len(matched) and not overlap else None,
    }


def replay_incident(case, values, observed, profile):
    # Include the entire receptive field. Start on a real observation so
    # forward filling at the left edge agrees with a full replay.
    first = max(0, case.start - WINDOW - WARMUP)
    while first and not observed[first]:
        first -= 1
    injected = case.inject(values)
    branch = np.vstack((values[first : case.start], injected))
    hits = signals(branch, observed[first : case.stop], first, profile)
    changed = (injected != values[case.start : case.stop]).any(axis=1)
    return hits[case.start - first :], int(
        (changed & observed[case.start : case.stop]).sum()
    )


def replay_device(seed, split, index, detector):
    workload, values, observed, cases = device(seed, split, index)
    profile = None
    if detector == "hybrid":
        valid = observed[:WEEK]
        profile = fit_profile(fill(values[:WEEK], valid), valid, 0.0)
        if profile is None:
            raise ValueError(f"Insufficient profile history for device {index}")
    elif detector != "initial":
        raise ValueError(detector)

    hits = signals(values, observed, 0, profile)
    starts = openings(hits)
    for week in range(2):
        begin, end = week * WEEK, (week + 1) * WEEK
        events = []
        for case in cases:
            if begin <= case.start < end:
                branch, changed = replay_incident(case, values, observed, profile)
                event = score(case, hits, starts, branch)
                event["observed_ticks"] = int(observed[case.start : case.stop].sum())
                event["changed_ticks"] = changed
                events.append(event)
        yield {
            "device": index,
            "workload": workload,
            "week": week + 1,
            "observed_ticks": int(observed[begin:end].sum()),
            "false_openings": (begin + np.flatnonzero(starts[begin:end])).tolist(),
            "incidents": events,
        }
