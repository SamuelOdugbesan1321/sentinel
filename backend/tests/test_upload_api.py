"""Tests for the file upload endpoint."""

import json
import os
import uuid

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.rows import dict_row

from app.db import get_conn
from app.main import app

DB_URL = os.environ.get("DATABASE_URL", "postgresql://sentinel:sentinel@localhost:5432/sentinel")
HEADER = "decided_at,prediction_score,decision_outcome,true_label,attr_sex,amount,purpose\n"
GOOD1 = "2025-01-01T00:00:00Z,0.8,1,1,F,120.5,A40\n"
GOOD2 = "2025-01-01T01:00:00Z,0.2,0,0,M,300,A41\n"
BAD = "2025-01-01T02:00:00Z,1.7,1,1,F,5,A40\n"


# ---- tests that never reach the database (the connection dependency is replaced) ----

@pytest.fixture
def no_db_client():
    app.dependency_overrides[get_conn] = lambda: None
    yield TestClient(app)
    app.dependency_overrides.clear()


def upload(client, name, content, model_id="m1"):
    return client.post(
        "/api/v1/decisions/upload",
        params={"model_id": model_id},
        files={"file": (name, content)},
    )


def test_unsupported_file_type_is_415(no_db_client):
    assert upload(no_db_client, "data.xlsx", b"x").status_code == 415


def test_empty_csv_is_422(no_db_client):
    assert upload(no_db_client, "data.csv", b"").status_code == 422


def test_csv_missing_a_required_column_is_422(no_db_client):
    r = upload(no_db_client, "data.csv", b"decided_at,decision_outcome\n2025-01-01T00:00:00Z,1\n")
    assert r.status_code == 422 and "prediction_score" in r.json()["detail"]


def test_invalid_json_file_is_422(no_db_client):
    assert upload(no_db_client, "data.json", b"not json").status_code == 422


def test_file_with_only_invalid_rows_is_422_with_row_errors(no_db_client):
    r = upload(no_db_client, "data.csv", (HEADER + BAD + BAD).encode())
    assert r.status_code == 422
    detail = r.json()["detail"]
    assert detail["rejected"] == 2 and detail["errors"][0]["row"] == 2


# ---- tests against the real database (skipped when it is not reachable) ----

@pytest.fixture
def db():
    try:
        conn = psycopg.connect(DB_URL, row_factory=dict_row, connect_timeout=3)
    except psycopg.OperationalError:
        pytest.skip("database not reachable")
    yield conn
    conn.close()


@pytest.fixture
def model_id(db):
    mid = f"test_{uuid.uuid4().hex[:8]}"
    yield mid
    db.rollback()
    db.execute("DELETE FROM decision_records WHERE model_id = %s", (mid,))
    db.execute("DELETE FROM ingest_batches WHERE model_id = %s", (mid,))
    db.execute("DELETE FROM model_registry WHERE model_id = %s", (mid,))
    db.commit()


@pytest.fixture
def client(db):
    return TestClient(app)


def register(client, mid):
    r = client.post("/api/v1/models", json={"model_id": mid, "display_name": "t", "model_type": "credit"})
    assert r.status_code == 201


def test_csv_upload_stores_good_rows_and_reports_bad_ones(client, db, model_id):
    register(client, model_id)
    r = upload(client, "d.csv", (HEADER + GOOD1 + BAD + GOOD2).encode(), model_id)
    assert r.status_code == 202
    body = r.json()
    assert body["accepted"] == 2 and body["rejected"] == 1
    assert body["errors"][0]["row"] == 3

    batch = db.execute(
        "SELECT source_type, record_count FROM ingest_batches WHERE batch_id = %s", (body["batch_id"],)
    ).fetchone()
    assert batch["source_type"] == "csv" and batch["record_count"] == 2
    rows = db.execute(
        "SELECT features, protected_attrs, record_hash FROM decision_records "
        "WHERE model_id = %s ORDER BY decided_at", (model_id,)
    ).fetchall()
    assert len(rows) == 2
    assert rows[0]["features"] == {"amount": 120.5, "purpose": "A40"}
    assert rows[0]["protected_attrs"] == {"sex": "F"}
    assert all(len(r_["record_hash"]) == 64 for r_ in rows)


def test_json_upload_is_stored_with_source_json(client, db, model_id):
    register(client, model_id)
    records = [
        {"decided_at": "2025-01-01T00:00:00Z", "features": {"amount": 1},
         "prediction_score": 0.5, "decision_outcome": 1},
        {"decided_at": "2025-01-01T01:00:00Z", "features": {"amount": 2},
         "prediction_score": 0.6, "decision_outcome": 1, "true_label": 0},
    ]
    r = upload(client, "d.json", json.dumps(records).encode(), model_id)
    assert r.status_code == 202 and r.json()["accepted"] == 2 and r.json()["rejected"] == 0
    batch = db.execute(
        "SELECT source_type, record_count FROM ingest_batches WHERE batch_id = %s", (r.json()["batch_id"],)
    ).fetchone()
    assert batch["source_type"] == "json" and batch["record_count"] == 2


def test_upload_for_an_unregistered_model_is_404_and_stores_nothing(client, db, model_id):
    r = upload(client, "d.csv", (HEADER + GOOD1).encode(), model_id)
    assert r.status_code == 404
    count = db.execute(
        "SELECT count(*) AS n FROM decision_records WHERE model_id = %s", (model_id,)
    ).fetchone()["n"]
    assert count == 0


def test_all_rows_invalid_stores_no_batch(client, db, model_id):
    register(client, model_id)
    r = upload(client, "d.csv", (HEADER + BAD).encode(), model_id)
    assert r.status_code == 422
    batches = db.execute(
        "SELECT count(*) AS n FROM ingest_batches WHERE model_id = %s", (model_id,)
    ).fetchone()["n"]
    assert batches == 0
