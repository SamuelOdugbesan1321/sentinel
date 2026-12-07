"""Tests for the health, model registration and ingestion endpoints."""

import pytest
from fastapi.testclient import TestClient

from app.db import get_conn
from app.main import app


@pytest.fixture
def client():
    # These tests never reach the database, so the connection is replaced by None.
    app.dependency_overrides[get_conn] = lambda: None
    yield TestClient(app)
    app.dependency_overrides.clear()


def record(**overrides):
    data = {
        "model_id": "credit_v1",
        "decided_at": "2026-01-01T10:00:00Z",
        "features": {"income": 52000, "age": 41},
        "prediction_score": 0.31,
        "decision_outcome": 1,
        "protected_attrs": {"gender": "F"},
    }
    data.update(overrides)
    return data


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_ingest_rejects_out_of_range_score(client):
    r = client.post("/api/v1/decisions", json=[record(prediction_score=1.7)])
    assert r.status_code == 422


def test_ingest_rejects_timestamp_without_timezone(client):
    r = client.post("/api/v1/decisions", json=[record(decided_at="2026-01-01T10:00:00")])
    assert r.status_code == 422


def test_ingest_rejects_empty_batch(client):
    r = client.post("/api/v1/decisions", json=[])
    assert r.status_code == 422


def test_ingest_rejects_mixed_models_in_one_request(client):
    r = client.post("/api/v1/decisions", json=[record(model_id="a"), record(model_id="b")])
    assert r.status_code == 422


def test_register_model_rejects_invalid_id(client):
    r = client.post(
        "/api/v1/models",
        json={"model_id": "bad id", "display_name": "x", "model_type": "credit"},
    )
    assert r.status_code == 422
