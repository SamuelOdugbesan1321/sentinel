"""Tests for breach checks and alert messages (evaluator.py)."""

import pytest

from app.evaluator import AlertCandidate, build_message, find_alerts, is_breach
from app.rules import Comparator

VALUES = [0.05, 0.12, 0.13, 0.14, 0.05, 0.20, 0.30]


def series(values):
    return [
        {"snapshot_id": f"s{i}", "window_end": f"t{i}", "value": v}
        for i, v in enumerate(values)
    ]


def alert_indices(values, comparator, threshold, persistence):
    found = find_alerts(series(values), comparator, threshold, persistence)
    return [int(c.snapshot_id[1:]) for c in found]


def test_no_breach_gives_no_alerts():
    assert alert_indices([0.01, 0.02, 0.03], "gt", 0.10, 1) == []


def test_persistence_one_alerts_once_per_episode():
    # breach episodes are indices 1-3 and 5-6; one alert at the start of each
    assert alert_indices(VALUES, "gt", 0.10, 1) == [1, 5]


def test_persistence_two_alerts_when_the_run_reaches_two():
    assert alert_indices(VALUES, "gt", 0.10, 2) == [2, 6]


def test_persistence_three_skips_the_short_episode():
    # the second episode is only 2 windows long, so it never alerts
    assert alert_indices(VALUES, "gt", 0.10, 3) == [3]


def test_persistence_longer_than_the_series_never_alerts():
    assert alert_indices(VALUES, "gt", 0.10, 10) == []


def test_empty_series():
    assert find_alerts([], "gt", 0.10, 1) == []


def test_comparators_at_the_threshold_value():
    # a value exactly equal to the threshold breaches only gte and lte
    one = series([0.10])
    assert len(find_alerts(one, "gt", 0.10, 1)) == 0
    assert len(find_alerts(one, "gte", 0.10, 1)) == 1
    assert len(find_alerts(one, "lt", 0.10, 1)) == 0
    assert len(find_alerts(one, "lte", 0.10, 1)) == 1


def test_comparator_may_be_the_enum_or_a_database_string():
    assert is_breach(0.2, Comparator.gt, 0.1) is True
    assert is_breach(0.2, "gt", 0.1) is True
    assert is_breach(0.2, "lt", 0.1) is False


def test_candidate_carries_the_triggering_window():
    found = find_alerts(series([0.2, 0.3]), "gt", 0.1, 2)
    assert found == [AlertCandidate("s1", "t1", 0.3, 2)]


def test_message_names_rule_metric_value_and_run():
    rule = {
        "name": "Age drift warning", "metric": "psi", "target": "age",
        "comparator": "gt", "threshold": 0.10, "persistence": 2,
    }
    msg = build_message(rule, AlertCandidate("s1", "t1", 0.2282, 2))
    assert "Age drift warning" in msg
    assert "PSI of 'age'" in msg
    assert "0.2282" in msg
    assert "> 0.1" in msg
    assert "2 consecutive" in msg