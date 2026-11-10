"""Rule-breach test suite (Status Update 8).

Known drift or bias is injected into synthetic decision streams, and the real
rolling-window code (runner.compute_snapshots) plus the real episode logic
(evaluator.find_episodes) must raise an alert after the injection, raise none
before it or without it, and record a recovery when the shift stops.
No database is needed. Seeds are fixed, so the tests are repeatable.
"""
import random
from datetime import datetime, timedelta, timezone

import pytest

from app.evaluator import find_episodes
from app.runner import compute_snapshots

T0 = datetime(2025, 1, 1, tzinfo=timezone.utc)
N, BASELINE, WINDOW, STEP, ONSET = 1000, 300, 200, 50, 600
AGE_SD = 11.0


def make_rows(seed):
    rng = random.Random(seed)
    rows = []
    for i in range(N):
        rows.append({
            "decided_at": T0 + timedelta(hours=i),
            "features": {"age": rng.gauss(40, AGE_SD), "credit_amount": rng.gauss(3300, 2800)},
            "prediction_score": rng.random(),
            "decision_outcome": 1 if rng.random() < 0.77 else 0,
            "protected_attrs": {"sex": "F" if rng.random() < 0.31 else "M"},
        })
    return rows


def series(rows, metric, target):
    pts = []
    for s in compute_snapshots(rows, BASELINE, WINDOW, STEP):
        if s["metric"] == metric and s["target"] == target:
            idx = int((s["window_end"] - T0).total_seconds() // 3600)
            pts.append({"snapshot_id": idx, "window_end": idx, "value": s["value"]})
    return sorted(pts, key=lambda p: p["window_end"])


def shift_age(rows, start, stop, sd_multiple):
    for r in rows[start:stop]:
        r["features"]["age"] += sd_multiple * AGE_SD


def flip_female_positives(rows, share, seed):
    rng = random.Random(seed + 99)
    for r in rows[ONSET:]:
        if r["protected_attrs"]["sex"] == "F" and r["decision_outcome"] == 1 and rng.random() < share:
            r["decision_outcome"] = 0


@pytest.mark.parametrize("shift_sd", [0.5, 1.0, 2.0])
@pytest.mark.parametrize("seed", range(5))
def test_injected_drift_raises_an_alert_only_after_the_onset(shift_sd, seed):
    rows = make_rows(seed)
    shift_age(rows, ONSET, N, shift_sd)
    episodes = find_episodes(series(rows, "psi", "age"), "gt", 0.25, 2)
    assert len(episodes) >= 1
    assert all(e.alert.window_end >= ONSET for e in episodes)


@pytest.mark.parametrize("seed", range(10))
def test_no_injection_means_no_drift_alert(seed):
    rows = make_rows(seed)
    assert find_episodes(series(rows, "psi", "age"), "gt", 0.25, 2) == []


@pytest.mark.parametrize("seed", range(5))
def test_injected_bias_raises_an_alert_only_after_the_onset(seed):
    rows = make_rows(seed)
    flip_female_positives(rows, 0.5, seed)
    episodes = find_episodes(series(rows, "dpd", "sex"), "gt", 0.2, 3)
    assert len(episodes) >= 1
    assert all(e.alert.window_end >= ONSET for e in episodes)


@pytest.mark.parametrize("seed", range(10))
def test_no_injection_means_no_bias_alert(seed):
    rows = make_rows(seed)
    assert find_episodes(series(rows, "dpd", "sex"), "gt", 0.2, 3) == []


@pytest.mark.parametrize("seed", range(5))
def test_recovery_is_recorded_when_the_shift_stops(seed):
    rows = make_rows(seed)
    shift_age(rows, ONSET, ONSET + 100, 2.0)  # a short, strong shift that then ends
    episodes = find_episodes(series(rows, "psi", "age"), "gt", 0.25, 2)
    assert len(episodes) == 1
    assert episodes[0].recovery is not None
    assert episodes[0].recovery["window_end"] > episodes[0].alert.window_end


def test_evaluation_is_repeatable():
    def run():
        rows = make_rows(3)
        shift_age(rows, ONSET, N, 1.0)
        return [(e.alert.window_end, round(e.alert.value, 6))
                for e in find_episodes(series(rows, "psi", "age"), "gt", 0.25, 2)]
    assert run() == run()