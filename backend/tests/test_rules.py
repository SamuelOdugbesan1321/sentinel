"""Tests for policy rule validation (rules.py)."""

import pytest
from pydantic import ValidationError

from app.rules import PolicyRule

VALID = {
    "name": "Age drift warning",
    "model_id": "german_credit_v1",
    "metric": "psi",
    "target": "age",
    "comparator": "gt",
    "threshold": 0.10,
    "persistence": 2,
    "severity": "warning",
    "created_by": "compliance_officer",
}


def make(**changes):
    return PolicyRule(**{**VALID, **changes})


def test_valid_psi_rule():
    rule = make()
    assert rule.persistence == 2 and rule.enabled is True


def test_valid_fairness_rule_defaults_persistence():
    data = {k: v for k, v in VALID.items() if k != "persistence"}
    rule = PolicyRule(**{**data, "metric": "dpd", "target": "sex", "threshold": 0.1})
    assert rule.persistence == 1


def test_psi_threshold_above_one_is_allowed():
    assert make(threshold=1.5).threshold == 1.5


def test_zero_persistence_rejected():
    with pytest.raises(ValidationError):
        make(persistence=0)


def test_negative_threshold_rejected():
    with pytest.raises(ValidationError):
        make(threshold=-0.1)


def test_ks_threshold_above_one_rejected():
    with pytest.raises(ValidationError):
        make(metric="ks", threshold=1.5)


def test_unknown_comparator_rejected():
    with pytest.raises(ValidationError):
        make(comparator="equals")


def test_unknown_field_rejected():
    with pytest.raises(ValidationError):
        make(colour="red")


def test_empty_target_rejected():
    with pytest.raises(ValidationError):
        make(target="")
