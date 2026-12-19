"""Replay aligned telemetry with the runtime scorers and joint episode rules."""

from copy import deepcopy

import numpy as np

from benchmarks.scenarios import device
from mona_core.detectors.anomaly_core import TICK, fill
from mona_core.detectors.boosting import DAY, WEEK, fit_profile
from mona_core.detectors.context import Context
from mona_core.detectors.detection import MERGE_TICKS, advance


def signals(values, observed, offset, profile, *, context=None):
    """Replay the production pipeline with a device origin of epoch zero."""
    if context is None:
        context = Context()
        context.state.tick = offset
    if context.state.tick != offset:
        raise ValueError("Incorrect replay cursor")
    result = np.empty_like(values, dtype=bool)
    for start in range(0, len(values), DAY):
        batch = slice(start, start + DAY)
        valid = observed[batch]
        x = np.where(valid[:, None], values[batch], 0.0)
        result[batch] = advance(context, x, valid, 0.0, profile, WEEK * TICK)[0]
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


def replay_incident(case, values, observed, profile, *, prefix=None):
    if prefix is None:
        prefix = Context()
        signals(
            values[: case.start], observed[: case.start], 0, profile, context=prefix
        )
    injected = case.inject(values)
    hits = signals(
        injected,
        observed[case.start : case.stop],
        case.start,
        profile,
        context=deepcopy(prefix),
    )
    changed = (injected != values[case.start : case.stop]).any(axis=1)
    return hits, int((changed & observed[case.start : case.stop]).sum())


def trials(values, observed, cases, profile):
    """Fork each intervention before its start, advancing only the clean history."""
    context = Context()
    hits = np.zeros_like(values, dtype=bool)
    branches = [None] * len(cases)
    for i, case in sorted(enumerate(cases), key=lambda item: item[1].start):
        a = context.state.tick
        span = slice(a, case.start)
        hits[span] = signals(values[span], observed[span], a, profile, context=context)
        branches[i] = replay_incident(case, values, observed, profile, prefix=context)
    a = context.state.tick
    hits[a:] = signals(values[a:], observed[a:], a, profile, context=context)
    return hits, branches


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

    hits, branches = trials(values, observed, cases, profile)
    starts = openings(hits)
    for week in range(2):
        begin, end = week * WEEK, (week + 1) * WEEK
        events = []
        for case, (branch, changed) in zip(cases, branches, strict=True):
            if begin <= case.start < end:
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
