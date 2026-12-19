"""Test the evaluation protocol without asserting a target detector score."""

from datetime import UTC, datetime
from types import SimpleNamespace

import numpy as np
import pytest

from benchmarks.metrics import detection, summarize
from benchmarks.replay import openings, replay_device, replay_incident, score, signals
from benchmarks.run import main
from benchmarks.scenarios import Incident, device
from mona_core.detectors.anomaly_core import TICK, fill
from mona_core.detectors.boosting import DAY, WEEK, fit_profile
from mona_core.detectors.detection import MERGE_TICKS, detect


def test_joint_episode_continuity_across_weeks():
    hits = np.zeros((2 * WEEK, 2), bool)
    hits[WEEK - 1, :] = True
    hits[WEEK - 1 + MERGE_TICKS, 1] = True
    hits[WEEK + 2 * MERGE_TICKS, 0] = True
    assert np.flatnonzero(openings(hits)).tolist() == [WEEK - 1, WEEK + 2 * MERGE_TICKS]


@pytest.mark.parametrize(
    "control,branch,delay,overlap",
    [
        ([], [(20, 0), (21, 0), (39, 0)], 0, False),
        ([], [(39, 0)], 19, False),
        ([], [(20, 1), (21, 0)], None, False),
        ([(5, 1)], [(20, 0)], None, False),
        ([(4, 1)], [(20, 0)], 0, False),
        ([(39, 1)], [(20, 0)], None, True),
        ([(40, 1)], [], None, False),
    ],
)
def test_paired_credit(control, branch, delay, overlap):
    case = Incident("cpu-noisy", 20, np.ones(20))
    hits = np.zeros((60, 2), bool)
    injected = np.zeros_like(hits)
    for point in control:
        hits[point] = True
    for point in branch:
        injected[point] = True
    result = score(case, hits, openings(hits), injected[20:40])
    assert result["delay_ticks"] == delay
    assert result["control_opened"] is overlap


def test_counts_use_device_time_and_hit_only_delays():
    def week(delays, fp):
        return {
            "incidents": [
                dict(
                    case="ram-step",
                    delay_ticks=d,
                    control_opened=False,
                    changed_ticks=1,
                )
                for d in delays
            ],
            "false_openings": fp,
            "observed_ticks": WEEK // 2,
        }

    result = summarize([week([0, None, 8], [10, 50]), week([None], [80])])
    assert result["hits"] == result["misses"] == 2
    assert result["recall"] == result["coverage"] == 0.5
    assert result["median_minutes"] == 2
    assert result["p95_minutes"] == pytest.approx(3.8)
    assert result["fp_per_device_week"] == 1.5
    assert result["resources"]["cpu"]["recall"] is None
    assert detection(week([None], [])["incidents"])["median_minutes"] is None


def test_short_branch_matches_full_replay_and_ignores_missing_values():
    _, values, observed, cases = device(42, "validation", 1)
    profile = fit_profile(fill(values[:WEEK], observed[:WEEK]), observed[:WEEK], 0)
    assert profile is not None
    case = cases[-1]
    observed[case.start - 140 : case.start + 4] = False
    short, changed = replay_incident(case, values, observed, profile)
    full = values[: case.stop].copy()
    full[case.start :] = case.inject(values)
    full[~observed[: case.stop]] = np.nan
    expected = signals(full, observed[: case.stop], 0, profile)
    assert changed > 0
    np.testing.assert_array_equal(short, expected[case.start :])
    assert not short[:4].any()


def test_both_policies_share_trials_and_week_one_outcomes():
    hybrid = list(replay_device(42, "validation", 0, "hybrid"))
    initial = list(replay_device(42, "validation", 0, "initial"))
    assert hybrid[0] == initial[0]
    for a, b in zip(hybrid, initial, strict=True):
        assert len(a["incidents"]) == len(b["incidents"]) == 21
        assert a["observed_ticks"] == b["observed_ticks"]
        for left, right in zip(a["incidents"], b["incidents"], strict=True):
            for key in ("case", "start", "stop", "observed_ticks", "changed_ticks"):
                assert left[key] == right[key]


def test_batched_openings_match_public_detector_at_switch():
    # Place the profile switch exactly on a replay batch boundary.
    values = np.full((DAY + 150, 2), 30.0)
    values[DAY - 90 : DAY - 50, 0] = 98.5
    values[DAY - 5 : DAY + 48, 1] = 99.0
    values[DAY + 80 :, 0] = 98.5
    observed = np.ones(len(values), bool)
    observed[DAY - 80 : DAY - 78] = False
    observed[DAY + 14 : DAY + 25] = False
    origin = WEEK - DAY
    history = np.full((WEEK, 2), 30.0)
    history[origin:] = values[:DAY]
    mask = np.ones(WEEK, bool)
    mask[origin:] = observed[:DAY]
    profile = fit_profile(fill(history, mask), mask, 0)
    assert profile is not None
    hits = signals(values, observed, origin, profile)
    cold = signals(values[:DAY], observed[:DAY], origin, None)
    np.testing.assert_array_equal(cold, hits[:DAY])

    rows, actual = [], []
    previous = None
    for i in range(DAY - 240, len(values)):
        if not observed[i]:
            continue
        tick = origin + i
        rows.append(
            SimpleNamespace(
                id=i,
                device="test",
                timestamp=datetime.fromtimestamp(tick * TICK, UTC),
                cpu=values[i, 0],
                ram=values[i, 1],
            )
        )
        events = detect(
            rows[-180:],
            0,
            tick * TICK - 300,
            profile if tick >= WEEK else None,
            WEEK * TICK,
            previous=previous,
        )
        for event in events:
            previous = SimpleNamespace(**event)
            actual.append(
                (event["metric_id"], "CPU" in event["reason"], "RAM" in event["reason"])
            )
    assert any(i < DAY for i, _, _ in actual)
    assert any(i >= DAY for i, _, _ in actual)
    assert actual == [(i, *hits[i]) for i in np.flatnonzero(openings(hits))]


@pytest.mark.parametrize(
    "args", [["--split", "holdout"], ["--suite", "quality", "--seed", "-1"]]
)
def test_cli_rejects_misleading_options(args):
    with pytest.raises(SystemExit, match="2"):
        main(args)
