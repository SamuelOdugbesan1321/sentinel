"""Tests for rolling-window PSI (window.py)."""

import random

import pytest

from app.drift import InsufficientData, interpret, psi_numeric
from app.window import RollingFeatureMonitor, RollingPsi

NAN = float("nan")


def stream(seed, n, mean=0.0, sd=1.0, missing=0.0):
    rng = random.Random(seed)
    out = []
    for _ in range(n):
        out.append(None if rng.random() < missing else rng.gauss(mean, sd))
    return out


def test_incremental_psi_equals_full_recomputation_after_every_update():
    # The core validation: after each single add() the rolling result must equal
    # psi_numeric() run from scratch on exactly the records now in the window.
    baseline = stream(1, 500)
    live = stream(2, 400, mean=0.4, sd=1.2, missing=0.1)
    window = RollingPsi(baseline, window_size=60)
    checked = 0
    for value in live:
        window.add(value)
        if window.usable < 30:
            continue  # too few usable values; covered by its own test
        full = psi_numeric(baseline, window.values())
        rolling = window.result()
        assert rolling.psi == pytest.approx(full.psi, abs=1e-12)
        assert rolling.n_comparison == full.n_comparison
        assert rolling.missing_comparison == pytest.approx(full.missing_comparison, abs=1e-12)
        assert rolling.n_bins == full.n_bins and rolling.status == full.status
        checked += 1
    assert checked > 300  # the window was evicting records for most of the run


def test_window_never_holds_more_than_window_size():
    window = RollingPsi(stream(1, 200), window_size=40)
    window.add_many(stream(2, 500))
    assert len(window) == 40
    assert window.usable == 40


def test_old_records_leave_the_window():
    window = RollingPsi(stream(1, 200), window_size=40)
    first = [100.0 + i for i in range(40)]  # far above the baseline
    window.add_many(first)
    assert window.values() == first
    newer = stream(3, 40)
    window.add_many(newer)
    assert window.values() == newer  # none of the first 40 remain


def test_constant_baseline_matches_full_recomputation():
    baseline = [5.0] * 100
    window = RollingPsi(baseline, window_size=50)
    live = [5.0] * 20 + [7.0] * 40 + [5.0] * 10
    window.add_many(live)
    full = psi_numeric(baseline, window.values())
    assert window.result().psi == pytest.approx(full.psi, abs=1e-12)
    assert window.result().status == "constant_baseline"


def test_values_outside_the_baseline_range_land_in_the_outer_bins():
    baseline = [float(i) for i in range(100)]
    window = RollingPsi(baseline, window_size=50)
    window.add_many([-1000.0] * 25 + [1000.0] * 25)
    full = psi_numeric(baseline, window.values())
    assert window.result().psi == pytest.approx(full.psi, abs=1e-12)
    assert window.result().psi > 0.25


def test_missing_values_take_a_slot_but_are_not_binned():
    baseline = stream(1, 300)
    window = RollingPsi(baseline, window_size=50)
    window.add_many(stream(2, 40) + [None, NAN, None, None, NAN])
    assert len(window) == 45 and window.usable == 40
    result = window.result()
    assert result.missing_comparison == pytest.approx(5 / 45, abs=1e-12)
    full = psi_numeric(baseline, window.values())
    assert result.psi == pytest.approx(full.psi, abs=1e-12)


def test_result_needs_enough_usable_values():
    window = RollingPsi(stream(1, 200), window_size=50)
    window.add_many(stream(2, 29))
    with pytest.raises(InsufficientData):
        window.result()
    window.add(0.1)  # the 30th usable value
    window.result()  # no error now


def test_a_window_of_only_missing_values_is_insufficient():
    window = RollingPsi(stream(1, 200), window_size=50)
    window.add_many([None] * 50)
    with pytest.raises(InsufficientData):
        window.result()


def test_window_smaller_than_the_minimum_is_rejected():
    with pytest.raises(ValueError):
        RollingPsi(stream(1, 200), window_size=10)


def test_baseline_that_is_too_small_is_rejected():
    with pytest.raises(InsufficientData):
        RollingPsi(stream(1, 10), window_size=50)


def test_same_distribution_stays_stable():
    window = RollingPsi(stream(1, 2000), window_size=500)
    window.add_many(stream(2, 1500))
    assert interpret(window.result().psi) == "stable"


def test_a_shift_in_the_stream_is_detected_once_it_fills_the_window():
    window = RollingPsi(stream(1, 2000), window_size=200)
    window.add_many(stream(2, 200))  # same distribution as the baseline
    assert interpret(window.result().psi) == "stable"
    window.add_many(stream(3, 200, mean=1.5))  # the population shifts
    assert interpret(window.result().psi) == "significant"
    window.add_many(stream(4, 200))  # and then recovers
    assert interpret(window.result().psi) == "stable"


def test_a_returned_result_is_not_changed_by_later_updates():
    window = RollingPsi(stream(1, 200), window_size=50)
    window.add_many(stream(2, 50))
    snapshot = window.result()
    psi_before = snapshot.psi
    window.add_many(stream(3, 50, mean=3.0))
    assert snapshot.psi == psi_before


def test_monitor_tracks_each_feature_separately():
    rng = random.Random(7)
    baseline = [{"age": rng.gauss(40, 8), "amount": rng.gauss(3000, 500)}
                for _ in range(2000)]
    monitor = RollingFeatureMonitor(baseline, ["age", "amount"], window_size=500)
    assert monitor.results() == {"age": None, "amount": None}  # nothing added yet
    for _ in range(500):  # amount drifts, age does not
        monitor.add_record({"age": rng.gauss(40, 8), "amount": rng.gauss(4500, 500)})
    results = monitor.results()
    assert interpret(results["age"].psi) == "stable"
    assert interpret(results["amount"].psi) == "significant"


def test_monitor_treats_an_absent_feature_as_missing():
    baseline = [{"age": float(i % 50)} for i in range(200)]
    monitor = RollingFeatureMonitor(baseline, ["age"], window_size=40)
    for i in range(40):
        monitor.add_record({"age": float(i)} if i % 4 else {})
    result = monitor.results()["age"]
    assert result.missing_comparison == pytest.approx(10 / 40, abs=1e-12)


def test_small_windows_overstate_drift_because_of_sampling_noise():
    # Even with no drift at all, PSI from few records is inflated: with 10 bins the
    # average is about 0.11 at 100 records but about 0.02 at 500 (see
    # docs/integration-notes.md). So the window size must be chosen with this in mind.
    def average_no_drift_psi(window_size):
        total = 0.0
        for seed in range(30):
            window = RollingPsi(stream(1000 + seed, 2000), window_size=window_size)
            window.add_many(stream(5000 + seed, window_size))
            total += window.result().psi
        return total / 30

    small, large = average_no_drift_psi(100), average_no_drift_psi(500)
    assert small > 0.08 and large < 0.05
    assert small > 2 * large
