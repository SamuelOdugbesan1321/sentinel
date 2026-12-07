"""Tests for duplicate handling when decisions are ingested."""

import uuid

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.rows import dict_row

from app.db import DATABASE_URL
from app.main import app


def _database_reachable() -> bool:
    try:
        psycopg.connect(DATABASE_URL, connect_timeout=3).close()
        return True
    except psycopg.Error:
        return False


pytestmark = pytest.mark.skipif(
    not _database_reachable(), reason="TimescaleDB is not reachable"
)

CSV_HEADER = "decided_at,prediction_score,decision_outcome,true_label,age,credit_amount\n"


def query(sql, params=()):
    with psycopg.connect(DATABASE_URL, row_factory=dict_row) as conn:
        return conn.execute(sql, params).fetchall()


def _cleanup(mid):
    with psycopg.connect(DATABASE_URL) as conn:
        conn.execute("DELETE FROM decision_records WHERE model_id = %s", (mid,))
        conn.execute("DELETE FROM ingest_batches WHERE model_id = %s", (mid,))
        conn.execute("DELETE FROM model_registry WHERE model_id = %s", (mid,))


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def model_id():
    mid = "test_" + uuid.uuid4().hex[:8]
    yield mid
    _cleanup(mid)


@pytest.fixture
def other_model_id():
    mid = "test_" + uuid.uuid4().hex[:8]
    yield mid
    _cleanup(mid)


def register(client, mid):
    r = client.post(
        "/api/v1/models",
        json={"model_id": mid, "display_name": "Test model", "model_type": "credit"},
    )
    assert r.status_code == 201


def record(mid, age=41):
    return {
        "model_id": mid,
        "decided_at": "2026-01-01T10:00:00Z",
        "features": {"age": age, "credit_amount": 5200},
        "prediction_score": 0.31,
        "decision_outcome": 1,
        "true_label": 0,
    }


def stored_count(mid):
    return query("SELECT count(*) AS n FROM decision_records WHERE model_id = %s", (mid,))[0]["n"]


def test_sending_the_same_records_twice_stores_them_once(client, model_id):
    register(client, model_id)
    payload = [record(model_id, age=30), record(model_id, age=31), record(model_id, age=32)]
    first = client.post("/api/v1/decisions", json=payload)
    assert first.status_code == 202
    assert first.json()["accepted"] == 3 and first.json()["duplicates"] == 0

    second = client.post("/api/v1/decisions", json=payload)
    assert second.status_code == 409
    assert stored_count(model_id) == 3
    batches = query("SELECT record_count FROM ingest_batches WHERE model_id = %s", (model_id,))
    assert [b["record_count"] for b in batches] == [3]


def test_a_repeat_inside_one_request_is_stored_once(client, model_id):
    register(client, model_id)
    payload = [record(model_id, age=30), record(model_id, age=30), record(model_id, age=31)]
    r = client.post("/api/v1/decisions", json=payload)
    assert r.status_code == 202
    assert r.json()["accepted"] == 2 and r.json()["duplicates"] == 1
    assert stored_count(model_id) == 2
    batch = query("SELECT record_count FROM ingest_batches WHERE batch_id = %s", (r.json()["batch_id"],))
    assert batch[0]["record_count"] == 2


def test_overlapping_requests_store_only_the_new_records(client, model_id):
    register(client, model_id)
    client.post("/api/v1/decisions", json=[record(model_id, age=30), record(model_id, age=31)])
    r = client.post("/api/v1/decisions", json=[record(model_id, age=31), record(model_id, age=32)])
    assert r.status_code == 202
    assert r.json()["accepted"] == 1 and r.json()["duplicates"] == 1
    assert stored_count(model_id) == 3


def test_the_same_record_for_another_model_is_not_a_duplicate(client, model_id, other_model_id):
    register(client, model_id)
    register(client, other_model_id)
    a = client.post("/api/v1/decisions", json=[record(model_id)])
    b = client.post("/api/v1/decisions", json=[record(other_model_id)])
    assert a.status_code == 202 and b.status_code == 202
    assert b.json()["duplicates"] == 0


def test_csv_upload_reports_duplicates_and_all_duplicate_upload_is_409(client, model_id):
    register(client, model_id)
    rows = (
        "2026-01-01T10:00:00Z,0.3,1,0,30,5200\n"
        "2026-01-01T10:00:00Z,0.3,1,0,30,5200\n"
        "2026-01-01T11:00:00Z,0.4,0,1,31,100\n"
    )
    files = {"file": ("d.csv", (CSV_HEADER + rows).encode())}
    first = client.post("/api/v1/decisions/upload", params={"model_id": model_id}, files=files)
    assert first.status_code == 202
    assert first.json()["accepted"] == 2 and first.json()["duplicates"] == 1
    assert first.json()["rejected"] == 0

    files = {"file": ("d.csv", (CSV_HEADER + rows).encode())}
    again = client.post("/api/v1/decisions/upload", params={"model_id": model_id}, files=files)
    assert again.status_code == 409
    assert stored_count(model_id) == 2
