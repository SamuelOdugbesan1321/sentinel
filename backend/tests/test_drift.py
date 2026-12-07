"""Tests for PSI (drift.py)."""

import math

import pytest

from app.drift import (
    InsufficientData,
    interpret,
    psi_categorical,
    psi_from_proportions,
    psi_numeric,
)

NAN = float("nan")


def test_hand_computed_reference_example():
    # Worked by hand in docs/psi-validation.md:
    # 0.1374 + 0.0112 + 0.0091 + 0.0705 = 0.2282
    psi = psi_from_proportions([0.25, 0.25, 0.25, 0.25], [0.10, 0.20, 0.30, 0.40])
    assert psi == pytest.approx(0.2282, abs=5e-5)


def test_identical_distributions_give_zero():
    assert psi_from_proportions([0.2, 0.3, 0.5], [0.2, 0.3, 0.5]) == 0


def test_psi_is_symmetric_when_no_bin_is_empty():
    a, b = [0.1, 0.2, 0.3, 0.4], [0.25, 0.25, 0.25, 0.25]
    assert psi_from_proportions(a, b) == pytest.approx(psi_from_proportions(b, a))


def test_empty_bin_in_actual_gives_finite_positive_psi():
    psi = psi_from_proportions([0.25, 0.25, 0.25, 0.25], [0.0, 0.5, 0.25, 0.25])
    assert math.isfinite(psi) and psi > 0


def test_empty_bin_in_expected_gives_finite_positive_psi():
    psi = psi_from_proportions([0.0, 0.5, 0.25, 0.25], [0.25, 0.25, 0.25, 0.25])
    assert math.isfinite(psi) and psi > 0


def test_bin_empty_in_both_adds_nothing():
    assert psi_from_proportions([0.5, 0.5, 0.0], [0.5, 0.5, 0.0]) == 0


def test_invalid_proportions_are_rejected():
    with pytest.raises(ValueError):
        psi_from_proportions([0.5, 0.5], [0.3, 0.3, 0.4])
    with pytest.raises(ValueError):
        psi_from_proportions([1.2, -0.2], [0.5, 0.5])
    with pytest.raises(ValueError):
        psi_from_proportions([0.5, 0.4], [0.5, 0.5])
    with pytest.raises(ValueError):
        psi_from_proportions([], [])


def test_numeric_identical_samples_give_zero():
    data = [float(i) for i in range(200)]
    result = psi_numeric(data, list(data))
    assert result.psi == 0
    assert result.status == "ok"


def test_numeric_shifted_sample_is_flagged_as_significant():
    base = [float(i) for i in range(200)]
    shifted = [v + 100 for v in base]
    result = psi_numeric(base, shifted)
    assert result.psi > 0.25
    assert interpret(result.psi) == "significant"


def test_numeric_comparison_outside_baseline_range_is_still_counted():
    base = [float(i) for i in range(100)]
    far = [1000.0 + i for i in range(100)]
    result = psi_numeric(base, far)
    assert math.isfinite(result.psi) and result.psi > 0.25


def test_numeric_missing_values_are_excluded_and_reported():
    base = [float(i) for i in range(100)] + [None] * 10 + [NAN] * 10
    comp = [float(i) for i in range(100)]
    result = psi_numeric(base, comp)
    assert result.n_baseline == 100
    assert result.missing_baseline == pytest.approx(20 / 120)
    assert result.missing_comparison == 0
    assert result.psi == 0


def test_small_window_is_refused():
    with pytest.raises(InsufficientData):
        psi_numeric([1.0] * 8, [1.0] * 100)
    with pytest.raises(InsufficientData):
        psi_numeric([float(i) for i in range(100)], [1.0, 2.0, 3.0])


def test_window_that_is_all_missing_is_refused():
    with pytest.raises(InsufficientData):
        psi_numeric([float(i) for i in range(100)], [None] * 100)


def test_constant_baseline_and_same_comparison_gives_zero_and_flag():
    result = psi_numeric([1.0] * 50, [1.0] * 50)
    assert result.psi == 0
    assert result.status == "constant_baseline"


def test_constant_baseline_but_changed_comparison_is_detected():
    result = psi_numeric([1.0] * 50, [1.0] * 25 + [2.0] * 25)
    assert result.status == "constant_baseline"
    assert result.psi > 0.25


def test_binary_column_works():
    base = [0.0] * 60 + [1.0] * 40
    assert psi_numeric(base, list(base)).psi == 0
    flipped = [0.0] * 20 + [1.0] * 80
    assert psi_numeric(base, flipped).psi > 0.25


def test_categorical_same_distribution_gives_zero():
    data = ["a"] * 50 + ["b"] * 30 + ["c"] * 20
    assert psi_categorical(data, list(data)).psi == 0


def test_categorical_shift_is_detected():
    base = ["a"] * 50 + ["b"] * 30 + ["c"] * 20
    comp = ["a"] * 20 + ["b"] * 30 + ["c"] * 50
    assert psi_categorical(base, comp).psi > 0.25


def test_categorical_new_category_in_comparison_is_finite():
    base = ["a"] * 50 + ["b"] * 50
    comp = ["a"] * 40 + ["b"] * 40 + ["z"] * 20
    result = psi_categorical(base, comp)
    assert math.isfinite(result.psi) and result.psi > 0
    assert result.n_bins == 3


def test_categorical_missing_values_are_excluded():
    base = ["a"] * 40 + ["b"] * 40 + [None] * 20
    comp = ["a"] * 40 + ["b"] * 40
    result = psi_categorical(base, comp)
    assert result.missing_baseline == pytest.approx(0.2)
    assert result.psi == 0


def test_interpret_thresholds():
    assert interpret(0.05) == "stable"
    assert interpret(0.1) == "moderate"
    assert interpret(0.25) == "moderate"
    assert interpret(0.2501) == "significant"
