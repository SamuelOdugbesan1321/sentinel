"""Tests for computing metric snapshots from stored decisions (runner.py)."""

import random
from datetime import datetime, timedelta, timezone

import pytest

from app.runner import compute_snapshots, numeric_features


def make_rows(n, shift_after=None, seed=1):
    """n synthetic decisions, one per minute. After `shift_after` the feature 'income'
    and the score are shifted upwards."""
    rng = random.Random(seed)
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    rows = []
    for i in range(n):
        shifted = shift_after is not None and i >= shift_after
        income = rng.gauss(50, 10) + (25 if shifted else 0)
        score = min(1.0, max(0.0, rng.gauss(0.5, 0.15) + (0.25 if shifted else 0)))
        sex = "M" if i % 2 == 0 else "F"
        rows.append({
            "decided_at": start + timedelta(minutes=i),
            "features": {"income": income, "city": "X", "age": 30 + i % 20},
            "prediction_score": score,
            "decision_outcome": 1 if score > 0.5 else 0,
            "protected_attrs": {"sex": sex},
        })
    return rows


def of(snaps, metric, target):
    return [s for s in snaps if s["metric"] == metric and s["target"] == target]


def test_only_numeric_features_are_monitored():
    assert numeric_features(make_rows(50)) == ["age", "income"]


def test_snapshot_count_and_window_bounds():
    rows = make_rows(1000)
    snaps = compute_snapshots(rows, baseline_size=400, window_size=100, step=100)
    # stream has 600 records; full windows at counts 100, 200, ..., 600 -> 6 snapshots
    income = of(snaps, "psi", "income")
    assert len(income) == 6
    assert income[0]["window_size"] == 100
    assert income[0]["window_start"] == rows[400]["decided_at"]
    assert income[0]["window_end"] == rows[499]["decided_at"]
    assert income[-1]["window_end"] == rows[999]["decided_at"]
    assert len(of(snaps, "ks", "prediction_score")) == 6
    assert len(of(snaps, "dpd", "sex")) == 6
    assert all(s["p_value"] is not None for s in of(snaps, "ks", "prediction_score"))
    assert all(s["p_value"] is None for s in income)


def test_no_partial_windows_are_reported():
    snaps = compute_snapshots(make_rows(600), baseline_size=400, window_size=150, step=10)
    assert min(s["window_size"] for s in snaps) == 150
    assert min(s["window_end"] for s in snaps) == make_rows(600)[549]["decided_at"]


def test_injected_shift_is_visible_in_psi_and_ks():
    rows = make_rows(1200, shift_after=800)
    snaps = compute_snapshots(rows, baseline_size=400, window_size=200, step=100)
    income = {s["window_end"]: s["value"] for s in of(snaps, "psi", "income")}
    before = [v for t, v in income.items() if t < rows[800]["decided_at"]]
    after = [v for t, v in income.items() if t >= rows[999]["decided_at"]]
    assert max(before) < 0.1
    assert min(after) > 0.25  # the 'significant change' level, with a 25-point shift
    ks = of(snaps, "ks", "prediction_score")
    assert ks[0]["p_value"] > 0.01 and ks[-1]["p_value"] < 1e-6
    # age does not shift
    assert max(s["value"] for s in of(snaps, "psi", "age")) < 0.1


def test_too_few_records_is_rejected():
    with pytest.raises(ValueError):
        compute_snapshots(make_rows(500), baseline_size=400, window_size=200)