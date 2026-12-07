"""Tests for breach episodes and recovery (evaluator.find_episodes)."""

from app.evaluator import build_recovery_message, find_alerts, find_episodes

VALUES = [0.05, 0.12, 0.13, 0.14, 0.05, 0.20, 0.30]


def series(values):
    return [
        {"snapshot_id": f"s{i}", "window_end": f"t{i}", "value": v}
        for i, v in enumerate(values)
    ]


def summary(values, comparator, threshold, persistence):
    """[(index of the alert window, index of the recovery window or None), ...]"""
    out = []
    for e in find_episodes(series(values), comparator, threshold, persistence):
        rec = e.recovery
        out.append((int(e.alert.snapshot_id[1:]), None if rec is None else int(rec["snapshot_id"][1:])))
    return out


def test_persistence_two_episodes_with_recovery():
    # episode 1: windows 1-3 breach, alert at 2, window 4 (0.05) is the recovery
    # episode 2: windows 5-6 breach, alert at 6, no recovery yet
    assert summary(VALUES, "gt", 0.10, 2) == [(2, 4), (6, None)]


def test_persistence_one():
    assert summary(VALUES, "gt", 0.10, 1) == [(1, 4), (5, None)]


def test_persistence_three_only_the_long_episode():
    assert summary(VALUES, "gt", 0.10, 3) == [(3, 4)]


def test_a_short_run_has_no_episode_and_no_recovery():
    assert summary([0.2, 0.05], "gt", 0.10, 2) == []


def test_breach_lasting_to_the_end_has_no_recovery():
    assert summary([0.05, 0.2, 0.3], "gt", 0.10, 2) == [(2, None)]


def test_recovery_carries_its_window_and_value():
    episode = find_episodes(series(VALUES), "gt", 0.10, 2)[0]
    assert episode.recovery == {"snapshot_id": "s4", "window_end": "t4", "value": 0.05}


def test_find_alerts_is_the_alert_part_of_the_episodes():
    episodes = find_episodes(series(VALUES), "gt", 0.10, 2)
    assert find_alerts(series(VALUES), "gt", 0.10, 2) == [e.alert for e in episodes]


def test_recovery_message():
    rule = {"name": "Age drift warning", "metric": "psi", "target": "age",
            "comparator": "gt", "threshold": 0.10}
    msg = build_recovery_message(rule, {"snapshot_id": "s4", "window_end": "t4", "value": 0.05})
    assert "Age drift warning" in msg
    assert "PSI of 'age'" in msg
    assert "0.0500" in msg
    assert "no longer > 0.1" in msg
    assert "t4" in msg