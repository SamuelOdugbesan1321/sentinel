from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_ingest_accepts_valid_record():
    payload = [{
        "model_id": "credit_v1",
        "decided_at": "2026-01-01T10:00:00Z",
        "features": {"income": 52000, "age": 41},
        "prediction_score": 0.31,
        "decision_outcome": 1,
        "protected_attrs": {"gender": "F"},
    }]
    r = client.post("/api/v1/decisions", json=payload)
    assert r.status_code == 202
    assert r.json() == {"accepted": 1}


def test_ingest_rejects_out_of_range_score():
    payload = [{
        "model_id": "credit_v1",
        "decided_at": "2026-01-01T10:00:00Z",
        "features": {},
        "prediction_score": 1.7,
        "decision_outcome": 1,
    }]
    r = client.post("/api/v1/decisions", json=payload)
    assert r.status_code == 422
