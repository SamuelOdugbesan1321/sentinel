"""Tests for the two-sample KS test (drift.ks_two_sample)."""

import random

import pytest

from app.drift import (
    InsufficientData,
    KsResult,
    ks_drift,
    ks_p_value,
    ks_statistic_sorted,
    ks_two_sample,
)
from app.window_ks import RollingKs

NAN = float("nan")


def gauss_list(seed, n, mean=0.0, sd=1.0):
    rng = random.Random(seed)
    return [rng.gauss(mean, sd) for _ in range(n)]


# ---- D, worked by hand (docs/ks-validation.md) -----------------------------------

def test_hand_computed_example():
    # a = 1 2 3 4 5, b = 3 4 5 6 7 (5 values each, so each step is 0.2)
    #   x:   1    2    3    4    5    6    7
    #   Fa: 0.2  0.4  0.6  0.8  1.0  1.0  1.0
    #   Fb: 0.0  0.0  0.2  0.4  0.6  0.8  1.0
    #  gap: 0.2  0.4  0.4  0.4  0.4  0.2  0.0    -> D = 0.4
    assert ks_statistic_sorted([1, 2, 3, 4, 5], [3, 4, 5, 6, 7]) == pytest.approx(0.4, abs=1e-12)


def test_hand_computed_example_with_ties():
    # a = 1 2 2 3, b = 2 3 3 4 (4 values each, each step 0.25)
    #   x:    1     2     3    4
    #   Fa: 0.25  0.75  1.00  1.0   (both 2s in a are counted at x = 2)
    #   Fb: 0.00  0.25  0.75  1.0
    #  gap: 0.25  0.50  0.25  0.0   -> D = 0.5
    # Stepping through the values one at a time instead of one distinct value at a
    # time would wrongly report a smaller D.
    assert ks_statistic_sorted([1, 2, 2, 3], [2, 3, 3, 4]) == pytest.approx(0.5, abs=1e-12)


def test_identical_samples_give_zero_and_p_of_one():
    values = [float(i) for i in range(40)]
    result = ks_two_sample(values, list(values))
    assert result.statistic == 0.0
    assert result.p_value == 1.0
    assert not ks_drift(result)


def test_samples_that_do_not_overlap_give_one():
    low = [float(i) for i in range(40)]
    high = [1000.0 + i for i in range(40)]
    result = ks_two_sample(low, high)
    assert result.statistic == 1.0
    assert result.p_value < 1e-10
    assert ks_drift(result)


def test_statistic_is_symmetric():
    a, b = gauss_list(1, 80), gauss_list(2, 120, mean=0.3)
    assert ks_two_sample(a, b).statistic == pytest.approx(ks_two_sample(b, a).statistic, abs=1e-15)


def test_one_value_repeated_in_both_samples_is_not_drift():
    result = ks_two_sample([5.0] * 40, [5.0] * 50)
    assert result.statistic == 0.0


def test_constant_against_a_different_constant():
    result = ks_two_sample([5.0] * 40, [7.0] * 40)
    assert result.statistic == 1.0


def test_outliers_move_d_by_at_most_their_share():
    base = gauss_list(1, 100)
    clean = ks_two_sample(base, gauss_list(2, 100))
    with_outlier = ks_two_sample(base, gauss_list(2, 99) + [1e9])
    assert abs(with_outlier.statistic - clean.statistic) <= 0.02 + 1e-12


# ---- p-value, checked against reference values (scipy, computed offline) -----------

def test_p_value_matches_reference_values():
    # Reference: scipy.stats.ks_2samp on the same data. The p-value here is the
    # asymptotic approximation, so it differs slightly from scipy's exact p-value:
    # over 500 random tie-free cases (30-300 values per sample) the median difference
    # was about 0.003 and the largest below 0.04 (tools/check_ks_vs_scipy.py).
    for seed, n, m, shift, d_ref, p_ref in [
        (11, 200, 200, 0.0, 0.1500, 0.02209),
        (12, 200, 200, 0.3, 0.1200, 0.11228),
    ]:
        rng = random.Random(seed)
        a = [rng.gauss(0, 1) for _ in range(n)]
        b = [rng.gauss(shift, 1) for _ in range(m)]
        result = ks_two_sample(a, b)
        assert result.statistic == pytest.approx(d_ref, abs=1e-4)
        assert result.p_value == pytest.approx(p_ref, abs=0.02)


def test_p_value_at_the_classical_critical_value():
    # For large samples the 5% critical value of D is 1.358 * sqrt((n + m) / (n * m)).
    n = m = 1000
    d_crit = 1.358 * ((n + m) / (n * m)) ** 0.5
    assert ks_p_value(d_crit, n, m) == pytest.approx(0.05, abs=0.005)


def test_p_value_falls_as_d_grows():
    ps = [ks_p_value(d, 100, 100) for d in (0.05, 0.10, 0.15, 0.20, 0.30)]
    assert ps == sorted(ps, reverse=True)
    assert all(0.0 <= p <= 1.0 for p in ps)


# ---- edge cases ---------------------------------------------------------------------

def test_empty_and_tiny_windows_are_rejected():
    ok = gauss_list(1, 50)
    with pytest.raises(InsufficientData):
        ks_two_sample(ok, [])
    with pytest.raises(InsufficientData):
        ks_two_sample(ok, gauss_list(2, 10))
    with pytest.raises(InsufficientData):
        ks_two_sample([None] * 50, ok)


def test_the_sorted_helper_refuses_empty_input():
    with pytest.raises(ValueError):
        ks_statistic_sorted([], [1.0])


def test_missing_values_are_left_out_and_reported():
    base = gauss_list(1, 100)
    comp = gauss_list(2, 80) + [None] * 10 + [NAN] * 10
    result = ks_two_sample(base, comp)
    assert result.n_comparison == 80
    assert result.missing_comparison == pytest.approx(20 / 100, abs=1e-12)
    assert result.statistic == pytest.approx(ks_two_sample(base, gauss_list(2, 80)).statistic, abs=1e-15)


def test_a_small_window_can_use_a_lower_minimum():
    # min_size is a parameter, so the hand example above also runs through the public API
    result = ks_two_sample([1, 2, 3, 4, 5], [3, 4, 5, 6, 7], min_size=5)
    assert result.statistic == pytest.approx(0.4, abs=1e-12)
    assert isinstance(result, KsResult)


# ---- rolling window ----------------------------------------------------------------

def test_rolling_ks_equals_full_recomputation_after_every_update():
    baseline = gauss_list(1, 400)
    rng = random.Random(2)
    live = [None if rng.random() < 0.1 else round(rng.gauss(0.4, 1.2), 1)  # rounding creates ties
            for _ in range(300)]
    window = RollingKs(baseline, window_size=60)
    checked = 0
    for value in live:
        window.add(value)
        if window.usable < 30:
            continue
        full = ks_two_sample(baseline, window.values())
        rolling = window.result()
        assert rolling.statistic == pytest.approx(full.statistic, abs=1e-15)
        assert rolling.p_value == pytest.approx(full.p_value, abs=1e-12)
        assert rolling.n_comparison == full.n_comparison
        assert rolling.missing_comparison == pytest.approx(full.missing_comparison, abs=1e-12)
        checked += 1
    assert checked > 200


def test_rolling_ks_window_is_bounded_and_forgets_old_values():
    window = RollingKs(gauss_list(1, 200), window_size=40)
    window.add_many([100.0 + i for i in range(40)])
    assert window.result().statistic == 1.0  # everything is far above the baseline
    window.add_many(gauss_list(3, 40))
    assert len(window) == 40
    assert window.result().statistic < 0.5  # the far values are gone


def test_rolling_ks_detects_a_shift_and_recovery():
    window = RollingKs(gauss_list(1, 1000), window_size=200)
    window.add_many(gauss_list(2, 200))
    assert not ks_drift(window.result())
    window.add_many(gauss_list(3, 200, mean=1.0))
    assert ks_drift(window.result())
    window.add_many(gauss_list(4, 200))
    assert not ks_drift(window.result())


def test_rolling_ks_needs_enough_usable_values():
    window = RollingKs(gauss_list(1, 200), window_size=50)
    window.add_many(gauss_list(2, 29))
    with pytest.raises(InsufficientData):
        window.result()
    window.add(0.0)
    window.result()


def test_rolling_ks_rejects_a_window_below_the_minimum():
    with pytest.raises(ValueError):
        RollingKs(gauss_list(1, 200), window_size=10)
