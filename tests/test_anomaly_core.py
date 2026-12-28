from datetime import UTC, datetime, timedelta, timezone

import numpy as np
import pytest

from mona_core.detectors.anomaly_core import as_utc, fill, grid, known_anomaly_mask, to_epoch
from mona_core.detectors.boosting import (
    WEEK,
    dump_model,
    fit_profile,
    load_model,
    ram_margin,
)
from mona_core.db.tables import Metric
from mona_core.detectors.detection import detect

T0 = 1_700_000_000.0  # integer epoch: keeps float arithmetic exact in the tests


def _ts(n, step=15.0):
    return T0 + np.arange(n) * step


def _dt(epoch):
    return datetime.fromtimestamp(float(epoch), UTC)


# ─── time helpers ───────────────────────────────────────────────────────────
class TestTimeHelpers:
    def test_as_utc_treats_naive_as_utc(self):
        result = as_utc(datetime(2026, 1, 1, 12, 0))

        assert result == datetime(2026, 1, 1, 12, 0, tzinfo=UTC)

    def test_as_utc_converts_other_timezones(self):
        plus_two = timezone(timedelta(hours=2))

        result = as_utc(datetime(2026, 1, 1, 14, 0, tzinfo=plus_two))

        assert result == datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
        assert result.utcoffset() == timedelta(0)

    def test_to_epoch_mixes_naive_and_aware(self):
        base = datetime(2026, 1, 1, tzinfo=UTC).timestamp()
        values = [datetime(2026, 1, 1, tzinfo=UTC), datetime(2026, 1, 1, 0, 0, 30)]

        assert to_epoch(values).tolist() == [base, base + 30]

    def test_to_epoch_accepts_generator_and_empty_input(self):
        assert to_epoch(v for v in []).shape == (0,)


def _series(n=31, step=60.0, cpu=30.0, ram=30.0):
    ts = T0 + np.arange(n) * step
    return ts, np.full(n, cpu), np.full(n, ram)


def _excluded(mask):
    return np.flatnonzero(mask).tolist()


class TestKnownAnomalyMask:
    def test_no_anomalies_excludes_nothing(self):
        ts, cpu, ram = _series()

        assert not known_anomaly_mask(ts, cpu, ram, []).any()

    def test_none_timestamps_are_ignored(self):
        ts, cpu, ram = _series()

        # None is not allowed by the type hint, but the DB column may return it
        mask = known_anomaly_mask(ts, cpu, ram, [None])  # type: ignore[arg-type]

        assert not mask.any()

    def test_empty_series(self):
        empty = np.array([])

        mask = known_anomaly_mask(empty, empty, empty, [_dt(T0)])

        assert mask.shape == (0,)

    def test_excludes_five_minutes_around_anomaly(self):
        ts, cpu, ram = _series()

        mask = known_anomaly_mask(ts, cpu, ram, [_dt(ts[15])])

        # +-5 min at 1 point/min, boundaries included
        assert _excluded(mask) == list(range(10, 21))

    def test_anomaly_between_samples(self):
        ts, cpu, ram = _series()

        mask = known_anomaly_mask(ts, cpu, ram, [_dt(ts[15] + 30)])

        assert _excluded(mask) == list(range(11, 21))

    def test_naive_timestamps_are_treated_as_utc(self):
        ts, cpu, ram = _series()
        naive = _dt(ts[15]).replace(tzinfo=None)

        mask = known_anomaly_mask(ts, cpu, ram, [naive])

        assert _excluded(mask) == list(range(10, 21))

    def test_high_cpu_episode_is_excluded_entirely(self):
        ts, cpu, ram = _series()
        cpu[8:23] = 90  # episode runs past the +-5 min window
        cpu[25:28] = 90  # separate episode, must stay

        mask = known_anomaly_mask(ts, cpu, ram, [_dt(ts[15])])

        assert _excluded(mask) == list(range(8, 23))

    def test_high_ram_episode_is_excluded_too(self):
        ts, cpu, ram = _series()
        ram[8:23] = 85

        mask = known_anomaly_mask(ts, cpu, ram, [_dt(ts[15])])

        assert _excluded(mask) == list(range(8, 23))

    def test_anomaly_far_from_any_sample_does_not_extend_episode(self):
        ts, cpu, ram = _series()
        cpu[-5:] = 90
        anomaly_time = _dt(ts[-1] + 600)  # 10 min after the last sample

        mask = known_anomaly_mask(ts, cpu, ram, [anomaly_time])

        assert not mask.any()


def samples(x):
    return [
        Metric(
            id=i, device="d", timestamp=_dt(T0 + 30 * i), cpu=float(cpu), ram=float(ram)
        )
        for i, (cpu, ram) in enumerate(x)
    ]


def test_causal_fill_keeps_real_zeros_and_missing_mask():
    rows = samples([(0, 40), (75, 55), (40, 30)])
    x, ok, sources = grid([rows[0], rows[2]], T0 - 30, 4)
    np.testing.assert_array_equal(ok, [False, True, False, True])
    np.testing.assert_array_equal(fill(x, ok), [[0, 0], [0, 40], [0, 40], [40, 30]])
    assert list(sources) == [1, 3]


def test_mona_trend_reference_margins():
    h = np.random.default_rng(3).uniform(0, 100, (3, 120, 2))
    h[1, -30:, 1] = 98
    h[2, :, 1] = np.linspace(45, 98, 120)
    np.testing.assert_allclose(
        ram_margin(h), [3.36028855, 4.92684588, 5.74850824], atol=1e-7
    )


@pytest.mark.parametrize("level,expected", [(95.4, 0), (95.5, 1)])
def test_held_ram_step_threshold(level, expected):
    x = np.full((130, 2), 30.0)
    x[-11:, 1] = level
    rows = samples(x)
    events = detect(rows, T0, T0 + 119 * 30)
    assert len(events) == expected
    if events:
        assert events[0]["metric_id"] == 129
        assert events[0]["reason"].startswith("MONA Trend · RAM ")
        assert events[0]["score"] == 0.955


def test_missing_ticks_do_not_create_pressure():
    rows = samples(np.full((140, 2), 98.0))
    assert not detect(rows[::4], T0, T0 + 126 * 30)


def test_profile_training_is_deterministic_and_saved_per_device():
    values = np.random.default_rng(431).uniform(8, 35, (WEEK, 2))
    for day in range(3):
        values[day * 2880 + 500 : day * 2880 + 540, 0] = 97.0
    valid = np.ones(WEEK, bool)
    profile = fit_profile(values, valid, T0)
    repeat = fit_profile(values, valid, T0)
    assert profile is not None and repeat is not None
    np.testing.assert_array_equal(profile.trees, repeat.trees)
    assert profile.habitual[0, 520]
    assert not profile.habitual[1].any()
    assert not profile.habitual[0, 1600]
    assert fit_profile(values, np.zeros(WEEK, bool), T0) is None
    saved = dump_model({"first": profile})
    loaded = load_model(saved, ["first"])["first"]
    np.testing.assert_array_equal(loaded.trees, profile.trees)
    np.testing.assert_array_equal(loaded.habitual, profile.habitual)
    with pytest.raises(ValueError):
        load_model(saved, ["second"])
    with pytest.raises(ValueError):
        load_model(b"unknown format", ["first"])
    profile.trees[0, 0, 0, 2] = 7
    with pytest.raises(ValueError, match="tree indices"):
        load_model(dump_model({"first": profile}), ["first"])


def test_adaptive_cpu_daily_suppression_and_day_seven_boundary():
    from mona_core.detectors.boosting import DAY, Profile

    # Constant positive margins isolate recurrence and hold behavior.
    trees = np.zeros((2, 32, 7, 5))
    trees[:, :, 0, 4] = 0.1
    profile = Profile(trees, np.zeros((2, DAY), bool), T0)
    x = np.full((160, 2), 30.0)
    x[-30:, 0] = 98
    rows = samples(x)
    cutoff = T0 + 149 * 30
    # Look back far enough to include the first hit even when adaptive opens early.
    events = detect(rows, T0, T0 + 130 * 30, profile, T0)
    assert len(events) == 1
    assert events[0]["reason"].startswith("MONA Adaptive GB · CPU ")
    profile.habitual[0] = True
    # The habitual mask suppresses GB. Independent pressure can still open.
    supplemental = detect(rows, T0, T0 + 130 * 30, profile, T0)
    assert len(supplemental) == 1
    assert supplemental[0]["metric_id"] == 151
    assert "Adaptive GB" not in supplemental[0]["reason"]
    assert supplemental[0]["reason"].startswith("MONA Hybrid · CPU sustained")
    before = detect(rows, T0, cutoff, profile, T0 + WEEK * 30)
    assert len(before) == 1
    assert "MONA Shape · CPU " in before[0]["reason"]
    assert "Adaptive GB" not in before[0]["reason"]


def test_adaptive_ram_reason():
    from mona_core.detectors.boosting import DAY, Profile

    trees = np.zeros((2, 32, 7, 5))
    trees[:, :, 0, 4] = 0.1
    profile = Profile(trees, np.zeros((2, DAY), bool), T0)
    x = np.full((140, 2), 30.0)
    x[-12:, 1] = 99
    events = detect(samples(x), T0, T0 + 128 * 30, profile, T0)
    assert len(events) == 1
    assert events[0]["reason"].startswith("MONA Adaptive GB · RAM ")


def test_merge_across_adaptive_switch():
    from mona_core.detectors.boosting import DAY, Profile

    profile = Profile(np.zeros((2, 32, 7, 5)), np.zeros((2, DAY), bool), T0)
    x = np.full((160, 2), 30.0)
    x[-34:, 0] = 98
    rows = samples(x)
    events = detect(rows, T0, T0 + 140 * 30, profile, T0 + 153 * 30)
    assert len(events) == 1
    assert events[0]["metric_id"] == 147
    assert events[0]["reason"].startswith("MONA Hybrid · CPU sustained")
    assert "MONA Shape · CPU " in events[0]["reason"]
    assert "MONA Adaptive GB · CPU " in events[0]["reason"]
    assert not detect(rows, T0, T0 + 154 * 30, profile, T0 + 153 * 30)
