"""Tests for the rule and alert endpoints (governance_api.py)."""

import uuid

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.db import DATABASE_URL
from app.main import app

from .test_metrics_api import RUN, make_decisions


def _database_reachable() -> bool:
    try:
        psycopg.connect(DATABASE_URL, connect_timeout=3).close()
        return True
    except psycopg.Error:
        return False


pytestmark = pytest.mark.skipif(
    not _database_reachable(), reason="TimescaleDB is not reachable"
)

# In the test data the income feature shifts by +25 from decision 700, so the last
# two of the five PSI windows are far above 0.25 and the first three are below it.
RULE = {
    "name": "Income drift critical", "metric": "psi", "target": "income",
    "comparator": "gt", "threshold": 0.25, "persistence": 2,
    "severity": "critical", "created_by": "compliance_officer",
    "rationale": "Income drift above 0.25 for two windows needs human review.",
}


def url(model_id, tail):
    return f"/api/v1/models/{model_id}/{tail}"


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def loaded_model(client):
    """A registered model with 900 stored decisions; income shifts at decision 700."""
    mid = "test_" + uuid.uuid4().hex[:8]
    response = client.post("/api/v1/models", json={
        "model_id": mid, "display_name": "Test model", "model_type": "credit"})
    assert response.status_code == 201
    response = client.post("/api/v1/decisions", json=make_decisions(mid, 900, 700))
    assert response.status_code == 202
    yield mid
    with psycopg.connect(DATABASE_URL) as conn:
        for table in ("alerts", "policy_rules", "metric_snapshots",
                      "decision_records", "ingest_batches"):
            conn.execute(f"DELETE FROM {table} WHERE model_id = %s", (mid,))
        conn.execute("DELETE FROM model_registry WHERE model_id = %s", (mid,))


def test_metric_breach_to_alert_to_audit_entry(client, loaded_model):
    mid = loaded_model
    created = client.post(url(mid, "rules"), json=RULE)
    assert created.status_code == 201
    rule_id = created.json()["rule_id"]

    run = client.post(url(mid, "metrics/run"), params=RUN).json()
    assert run["snapshots_written"] == 15
    assert run["evaluation"]["rules_evaluated"] == 1
    assert run["evaluation"]["alerts_created"] == 1

    points = client.get(url(mid, "metrics"),
                        params={"metric": "psi", "target": "income"}).json()["points"]
    assert points[-1]["value"] > 0.25 and points[-2]["value"] > 0.25
    assert points[-3]["value"] <= 0.25

    alerts = client.get(url(mid, "alerts")).json()
    assert len(alerts) == 1
    alert = alerts[0]
    assert alert["status"] == "open"
    assert alert["severity"] == "critical"
    assert alert["rule_id"] == rule_id
    # persistence 2: the alert is raised at the second breaching window = the last one
    assert alert["window_end"] == points[-1]["window_end"]

    entries = client.get(url(mid, "audit")).json()
    by_type = {}
    for e in entries:
        by_type.setdefault(e["entry_type"], []).append(e)
    raised = [e for e in by_type["alert"] if e["ref_id"] == alert["alert_id"]]
    assert len(raised) == 1
    assert raised[0]["payload"]["event"] == "raised"
    assert raised[0]["payload"]["rule_id"] == rule_id
    assert raised[0]["payload"]["value"] == points[-1]["value"]
    assert any(e["ref_id"] == rule_id and e["payload"]["action"] == "created"
               for e in by_type["rule_change"])
    assert len(by_type["metric"]) == 1
    assert by_type["metric"][0]["payload"]["snapshots_written"] == 15
    assert len(by_type["metric"][0]["payload"]["digest"]) == 64

    assert client.get("/api/v1/audit/verify").json()["ok"] is True

    again = client.post(url(mid, "evaluate")).json()
    assert again["alerts_created"] == 0
    assert again["alerts_existing"] == 1


def test_rule_validation_and_unknown_ids(client, loaded_model):
    mid = loaded_model
    assert client.post(url(mid, "rules"), json=dict(RULE, threshold=-1)).status_code == 422
    # ks, dpd and eod are bounded by 1
    assert client.post(url(mid, "rules"),
                       json=dict(RULE, metric="ks", threshold=2)).status_code == 422
    assert client.post(url(mid, "rules"), json=dict(RULE, extra_field=1)).status_code == 422
    assert client.post(url("no_such_model_xyz", "rules"), json=RULE).status_code == 404
    assert client.get(url("no_such_model_xyz", "rules")).status_code == 404

    ghost = str(uuid.uuid4())
    assert client.patch(f"/api/v1/rules/{ghost}", json={"threshold": 0.3}).status_code == 404
    assert client.delete(f"/api/v1/rules/{ghost}").status_code == 404
    assert client.patch(f"/api/v1/alerts/{ghost}",
                        json={"status": "resolved", "by": "x"}).status_code == 404

    rule_id = client.post(url(mid, "rules"), json=RULE).json()["rule_id"]
    assert client.patch(f"/api/v1/rules/{rule_id}", json={"metric": "ks"}).status_code == 422
    assert client.patch(f"/api/v1/rules/{rule_id}", json={}).status_code == 422
    assert client.patch(f"/api/v1/rules/{rule_id}", json={"threshold": -5}).status_code == 422


def test_patch_and_delete_a_rule(client, loaded_model):
    mid = loaded_model
    rule_id = client.post(url(mid, "rules"), json=RULE).json()["rule_id"]
    patched = client.patch(f"/api/v1/rules/{rule_id}",
                           json={"threshold": 0.5, "severity": "warning"})
    assert patched.status_code == 200
    assert patched.json()["threshold"] == 0.5
    assert patched.json()["severity"] == "warning"
    assert client.get(url(mid, "rules")).json()[0]["threshold"] == 0.5
    assert client.delete(f"/api/v1/rules/{rule_id}").status_code == 200
    assert client.get(url(mid, "rules")).json() == []
    assert client.patch(f"/api/v1/rules/{rule_id}", json={"threshold": 0.6}).status_code == 404


def test_alert_status_flow_over_http(client, loaded_model):
    mid = loaded_model
    client.post(url(mid, "rules"), json=RULE)
    client.post(url(mid, "metrics/run"), params=RUN)
    alert_id = client.get(url(mid, "alerts")).json()[0]["alert_id"]
    path = f"/api/v1/alerts/{alert_id}"

    assert client.patch(path, json={"status": "open", "by": "officer"}).status_code == 422
    ack = client.patch(path, json={"status": "acknowledged", "by": "officer"})
    assert ack.status_code == 200 and ack.json()["status"] == "acknowledged"
    assert len(client.get(url(mid, "alerts"), params={"status": "acknowledged"}).json()) == 1
    assert client.get(url(mid, "alerts"), params={"status": "open"}).json() == []
    assert client.patch(path, json={"status": "resolved", "by": "officer"}).status_code == 200
    assert client.patch(path, json={"status": "acknowledged", "by": "officer"}).status_code == 409


def test_run_can_skip_evaluation(client, loaded_model):
    mid = loaded_model
    client.post(url(mid, "rules"), json=RULE)
    run = client.post(url(mid, "metrics/run"), params=dict(RUN, evaluate="false")).json()
    assert run["evaluation"] is None
    assert client.get(url(mid, "alerts")).json() == []
    evaluated = client.post(url(mid, "evaluate")).json()
    assert evaluated["alerts_created"] == 1