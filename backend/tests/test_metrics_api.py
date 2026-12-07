"""Tests for the metrics endpoints (metrics_api.py)."""

import random
import uuid
from datetime import datetime, timedelta, timezone

import psycopg
import pytest
from fastapi.testclient import TestClient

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


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def model_id():
    """A unique model id for each test. Its rows are removed afterwards."""
    mid = "test_" + uuid.uuid4().hex[:8]
    yield mid
    with psycopg.connect(DATABASE_URL) as conn:
        conn.execute("DELETE FROM metric_snapshots WHERE model_id = %s", (mid,))
        conn.execute("DELETE FROM decision_records WHERE model_id = %s", (mid,))
        conn.execute("DELETE FROM ingest_batches WHERE model_id = %s", (mid,))
        conn.execute("DELETE FROM model_registry WHERE model_id = %s", (mid,))


def make_decisions(model_id, n, shift_from=None, seed=7):
    """n decisions one minute apart. From index `shift_from` the feature 'income' is
    shifted up by 25 (its standard deviation is 10)."""
    rng = random.Random(seed)
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    records = []
    for i in range(n):
        shifted = shift_from is not None and i >= shift_from
        score = min(1.0, max(0.0, rng.gauss(0.5, 0.15)))
        records.append({
            "model_id": model_id,
            "decided_at": (start + timedelta(minutes=i)).isoformat(),
            "features": {"income": rng.gauss(50, 10) + (25 if shifted else 0),
                         "city": "X"},
            "prediction_score": score,
            "decision_outcome": 1 if score > 0.5 else 0,
            "protected_attrs": {"sex": "M" if i % 2 == 0 else "F"},
        })
    return records


@pytest.fixture
def loaded_model(client, model_id):
    """A registered model with 900 stored decisions; income shifts at decision 700."""
    response = client.post("/api/v1/models", json={
        "model_id": model_id, "display_name": "Test model", "model_type": "credit"})
    assert response.status_code == 201
    response = client.post("/api/v1/decisions", json=make_decisions(model_id, 900, 700))
    assert response.status_code == 202
    return model_id


RUN = {"baseline": 300, "window": 200, "step": 100}


def test_model_list_includes_the_model_with_its_counts(client, loaded_model):
    rows = {r["model_id"]: r for r in client.get("/api/v1/models").json()}
    assert rows[loaded_model]["decisions"] == 900
    assert rows[loaded_model]["snapshots"] == 0


def test_run_stores_snapshots_and_lists_the_series(client, loaded_model):
    response = client.post(f"/api/v1/models/{loaded_model}/metrics/run", params=RUN)
    assert response.status_code == 200
    # stream = 600 records; full windows of 200 at 200, 300, ..., 600 -> 5 snapshots
    # for the one numeric feature, the score and the one protected attribute
    assert response.json()["snapshots_written"] == 15
    targets = client.get(f"/api/v1/models/{loaded_model}/metrics/targets").json()
    assert [(t["metric"], t["target"], t["snapshots"]) for t in targets] == [
        ("dpd", "sex", 5), ("ks", "prediction_score", 5), ("psi", "income", 5)]


def test_series_is_oldest_first_and_shows_the_injected_shift(client, loaded_model):
    client.post(f"/api/v1/models/{loaded_model}/metrics/run", params=RUN)
    body = client.get(f"/api/v1/models/{loaded_model}/metrics",
                      params={"metric": "psi", "target": "income"}).json()
    points = body["points"]
    assert len(points) == 5
    ends = [p["window_end"] for p in points]
    assert ends == sorted(ends)
    assert all(p["window_size"] == 200 for p in points)
    assert points[-1]["value"] > 0.25  # last window is entirely after the shift
    assert points[0]["value"] < points[-1]["value"]
    limited = client.get(f"/api/v1/models/{loaded_model}/metrics",
                         params={"metric": "psi", "target": "income", "limit": 2}).json()
    assert [p["window_end"] for p in limited["points"]] == ends[-2:]


def test_ks_series_carries_a_p_value(client, loaded_model):
    client.post(f"/api/v1/models/{loaded_model}/metrics/run", params=RUN)
    points = client.get(f"/api/v1/models/{loaded_model}/metrics",
                        params={"metric": "ks", "target": "prediction_score"}
                        ).json()["points"]
    assert all(0 <= p["value"] <= 1 and 0 <= p["p_value"] <= 1 for p in points)


def test_running_twice_replaces_the_snapshots(client, loaded_model):
    for _ in range(2):
        assert client.post(f"/api/v1/models/{loaded_model}/metrics/run",
                           params=RUN).status_code == 200
    targets = client.get(f"/api/v1/models/{loaded_model}/metrics/targets").json()
    assert sum(t["snapshots"] for t in targets) == 15


def test_run_with_too_few_decisions_is_rejected(client, loaded_model):
    response = client.post(f"/api/v1/models/{loaded_model}/metrics/run",
                           params={"baseline": 800, "window": 500})
    assert response.status_code == 422
    assert "need at least" in response.json()["detail"]


def test_unknown_model_is_404_on_every_metrics_route(client, model_id):
    assert client.get(f"/api/v1/models/{model_id}/metrics/targets").status_code == 404
    assert client.get(f"/api/v1/models/{model_id}/metrics",
                      params={"metric": "psi", "target": "x"}).status_code == 404
    assert client.post(f"/api/v1/models/{model_id}/metrics/run").status_code == 404


def test_bad_query_values_are_rejected(client, loaded_model):
    url = f"/api/v1/models/{loaded_model}/metrics"
    assert client.get(url, params={"metric": "nope", "target": "x"}).status_code == 422
    assert client.get(url, params={"metric": "psi"}).status_code == 422
    assert client.get(url, params={"metric": "psi", "target": "x", "limit": 0}
                      ).status_code == 422


def test_unknown_target_gives_an_empty_series(client, loaded_model):
    body = client.get(f"/api/v1/models/{loaded_model}/metrics",
                      params={"metric": "psi", "target": "nothing"}).json()
    assert body["points"] == []