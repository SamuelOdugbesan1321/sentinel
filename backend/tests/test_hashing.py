"""Tests for canonical JSON and record hashing (hashing.py)."""

import hashlib

import pytest
from pydantic import ValidationError

from app.hashing import canonical_json, compute_record_hash
from app.schemas import DecisionRecord


def make(**overrides):
    data = {
        "model_id": "german_credit_v1",
        "decided_at": "2026-01-01T10:00:00Z",
        "features": {"age": 41, "credit_amount": 5200},
        "prediction_score": 0.31,
        "decision_outcome": 1,
        "true_label": 0,
        "protected_attrs": {"sex": "F"},
    }
    data.update(overrides)
    return DecisionRecord(**data)


def test_hash_is_64_hex_characters():
    h = compute_record_hash(make())
    assert len(h) == 64
    int(h, 16)  # raises ValueError if it is not hexadecimal


def test_same_content_gives_same_hash():
    assert compute_record_hash(make()) == compute_record_hash(make())


def test_key_order_does_not_change_hash():
    a = make(features={"age": 41, "credit_amount": 5200})
    b = make(features={"credit_amount": 5200, "age": 41})
    assert compute_record_hash(a) == compute_record_hash(b)


def test_same_instant_in_another_timezone_gives_same_hash():
    utc = make(decided_at="2026-01-01T10:00:00Z")
    local = make(decided_at="2026-01-01T15:00:00+05:00")
    assert compute_record_hash(utc) == compute_record_hash(local)


def test_changing_any_field_changes_the_hash():
    base = compute_record_hash(make())
    assert compute_record_hash(make(prediction_score=0.32)) != base
    assert compute_record_hash(make(decision_outcome=0)) != base
    assert compute_record_hash(make(features={"age": 42, "credit_amount": 5200})) != base
    assert compute_record_hash(make(protected_attrs={"sex": "M"})) != base
    assert compute_record_hash(make(model_id="other_model")) != base


def test_known_value():
    # A fixed expected text and hash, so an accidental format change is caught.
    expected_text = (
        '{"decided_at":"2026-01-01T10:00:00+00:00","decision_outcome":1,'
        '"features":{"age":41,"credit_amount":5200},"model_id":"german_credit_v1",'
        '"prediction_score":0.31,"protected_attrs":{"sex":"F"},"true_label":0}'
    )
    assert canonical_json(make()) == expected_text
    assert compute_record_hash(make()) == hashlib.sha256(expected_text.encode()).hexdigest()
    assert compute_record_hash(make()) == "f3d22440b6514ff6b94c990eac8918eaf8aad491a53c082f32fc7bf965c8282e"


def test_timestamp_without_timezone_is_rejected():
    with pytest.raises(ValidationError):
        make(decided_at="2026-01-01T10:00:00")


def test_nan_in_features_is_rejected():
    with pytest.raises(ValidationError):
        make(features={"age": float("nan")})


def test_infinity_in_protected_attrs_is_rejected():
    with pytest.raises(ValidationError):
        make(protected_attrs={"score": float("inf")})
