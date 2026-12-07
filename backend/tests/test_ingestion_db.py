"""Tests for storing ingested decisions in the database."""

import uuid

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.rows import dict_row

from app.db import DATABASE_URL
from app.hashing import compute_record_hash
from app.main import app
from app.schemas import DecisionRecord


def _database_reachable() -> bool:
    try:
        psycopg.connect(DATABASE_URL, connect_timeout=3).close()
        return True
    except psycopg.Error:
        return False


pytestmark = pytest.mark.skipif(
    not _database_reachable(), reason="TimescaleDB is not reachable"
)


def query(sql, params=()):
    with psycopg.connect(DATABASE_URL, row_factory=dict_row) as conn:
        return conn.execute(sql, params).fetchall()


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def model_id():
    """A unique model id for each test. Its rows are removed afterwards."""
    mid = "test_" + uuid.uuid4().hex[:8]
    yield mid
    with psycopg.connect(DATABASE_URL) as conn:
        conn.execute("DELETE FROM decision_records WHERE model_id = %s", (mid,))
        conn.execute("DELETE FROM ingest_batches WHERE model_id = %s", (mid,))
        conn.execute("DELETE FROM model_registry WHERE model_id = %s", (mid,))


def register(client, mid):
    r = client.post(
        "/api/v1/models",
        json={"model_id": mid, "display_name": "Test model", "model_type": "credit"},
    )
    assert r.status_code == 201


def record(mid, age=41, score=0.31):
    return {
        "model_id": mid,
        "decided_at": "2026-01-01T10:00:00Z",
        "features": {"age": age, "credit_amount": 5200},
        "prediction_score": score,
        "decision_outcome": 1,
        "true_label": 0,
        "protected_attrs": {"sex": "F"},
    }


def test_register_model_and_reject_duplicate(client, model_id):
    body = {"model_id": model_id, "display_name": "Test model", "model_type": "credit"}
    first = client.post("/api/v1/models", json=body)
    assert first.status_code == 201
    assert first.json()["model_id"] == model_id
    assert first.json()["version"] == "1"
    second = client.post("/api/v1/models", json=body)
    assert second.status_code == 409
    rows = query("SELECT model_type FROM model_registry WHERE model_id = %s", (model_id,))
    assert len(rows) == 1
    assert rows[0]["model_type"] == "credit"


def test_ingest_stores_batch_records_and_hashes(client, model_id):
    register(client, model_id)
    payload = [record(model_id, age=30), record(model_id, age=41), record(model_id, age=55)]
    r = client.post("/api/v1/decisions", json=payload)
    assert r.status_code == 202
    body = r.json()
    assert body["accepted"] == 3
    batch_id = body["batch_id"]

    batch = query(
        "SELECT model_id, source_type, record_count FROM ingest_batches WHERE batch_id = %s",
        (batch_id,),
    )
    assert len(batch) == 1
    assert batch[0]["model_id"] == model_id
    assert batch[0]["source_type"] == "api"
    assert batch[0]["record_count"] == 3

    rows = query(
        """
        SELECT features->>'age' AS age, protected_attrs->>'sex' AS sex, record_hash
        FROM decision_records
        WHERE batch_id = %s
        ORDER BY (features->>'age')::int
        """,
        (batch_id,),
    )
    assert [row["age"] for row in rows] == ["30", "41", "55"]
    assert all(row["sex"] == "F" for row in rows)
    expected_hashes = {compute_record_hash(DecisionRecord(**p)) for p in payload}
    assert {row["record_hash"] for row in rows} == expected_hashes


def test_unknown_model_is_rejected_and_nothing_is_stored(client, model_id):
    r = client.post("/api/v1/decisions", json=[record(model_id)])
    assert r.status_code == 404
    assert query("SELECT 1 FROM ingest_batches WHERE model_id = %s", (model_id,)) == []
    assert query("SELECT 1 FROM decision_records WHERE model_id = %s", (model_id,)) == []


def test_each_request_creates_its_own_batch(client, model_id):
    register(client, model_id)
    a = client.post("/api/v1/decisions", json=[record(model_id, age=30)]).json()
    b = client.post(
        "/api/v1/decisions", json=[record(model_id, age=31), record(model_id, age=32)]
    ).json()
    assert a["batch_id"] != b["batch_id"]
    counts = query(
        """
        SELECT batch_id::text AS batch_id, count(*) AS n
        FROM decision_records WHERE model_id = %s GROUP BY batch_id
        """,
        (model_id,),
    )
    assert {row["batch_id"]: row["n"] for row in counts} == {a["batch_id"]: 1, b["batch_id"]: 2}
