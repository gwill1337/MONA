"""Check reproducibility and channel isolation on generated devices."""

import numpy as np

from benchmarks.scenarios import CASES, device
from mona_core.detectors.boosting import WEEK


def test_reproducible_independent_scenarios():
    workload, values, valid, cases = device(0, "validation", 0)
    twin = device(0, "validation", 0)
    assert workload == twin[0]
    np.testing.assert_array_equal(values, twin[1])
    np.testing.assert_array_equal(valid, twin[2])
    assert not np.array_equal(values, device(0, "holdout", 0)[1])
    assert not np.array_equal(values, device(1, "validation", 0)[1])
    assert not np.array_equal(values, device(0, "validation", 1)[1])
    assert valid[0] and not valid.all()
    assert values.shape == (2 * WEEK, 2)
    assert 0 <= values.min() <= values.max() <= 100
    for week in range(2):
        labels = [c.case for c in cases if c.start // WEEK == week]
        assert sorted(labels) == sorted(CASES * 3)
    for case, other in zip(cases, twin[3], strict=True):
        assert (case.start, case.case) == (other.start, other.case)
        assert case.start // WEEK == (case.stop - 1) // WEEK
        np.testing.assert_array_equal(case.demand, other.demand)
        branch = case.inject(values)
        control = values[case.start : case.stop]
        assert not np.shares_memory(branch, values)
        assert np.all((branch >= control) & (branch <= 100))
        k = 1 - case.channel
        np.testing.assert_array_equal(branch[:, k], control[:, k])
    np.testing.assert_array_equal(values, twin[1])
