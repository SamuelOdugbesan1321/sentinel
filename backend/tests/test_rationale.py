"""The rationale field of policy rules (Status Update 7).

New rules must say why they exist. Rules created before the field existed have no
rationale and must stay usable. Changes to the rationale are audited.
"""
import uuid

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.rows import dict_row

from app import alerting
from app.db import DATABASE_URL
from app.main import app
from app.rules import PolicyRule


def _database_reachable() -> bool:
    try:
        psycopg.connect(DATABASE_URL, connect_timeout=3).close()
        return True
    except psycopg.Error:
        return False


pytestmark = pytest.mark.skipif(
    not _database_reachable(), reason="TimescaleDB is not reachable"
)

REASON = "PSI above 0.25 on age for two windows signals a population shift."


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def model_id(client):
    mid = "test_" + uuid.uuid4().hex[:8]
    r = client.post("/api/v1/models", json={
        "model_id": mid, "display_name": "Rationale test", "model_type": "credit"})
    assert r.status_code == 201
    yield mid
    with psycopg.connect(DATABASE_URL) as conn:
        conn.execute("DELETE FROM policy_rules WHERE model_id = %s", (mid,))
        conn.execute("DELETE FROM model_registry WHERE model_id = %s", (mid,))


def body(**over):
    rule = {"name": "PSI age", "metric": "psi", "target": "age", "comparator": "gt",
            "threshold": 0.25, "persistence": 2, "severity": "warning",
            "created_by": "tester", "rationale": REASON}
    rule.update(over)
    return rule


def audit_payloads(ref_id):
    with psycopg.connect(DATABASE_URL, row_factory=dict_row) as conn:
        rows = conn.execute(
            "SELECT payload FROM audit_log WHERE ref_id = %s AND entry_type = 'rule_change' "
            "ORDER BY entry_id", (ref_id,)).fetchall()
    return [r["payload"] for r in rows]


def test_a_new_rule_without_a_rationale_is_rejected(client, model_id):
    rule = body()
    del rule["rationale"]
    assert client.post(f"/api/v1/models/{model_id}/rules", json=rule).status_code == 422


@pytest.mark.parametrize("text", ["", "too short", "          padded          "])
def test_a_missing_or_too_short_rationale_is_rejected(client, model_id, text):
    r = client.post(f"/api/v1/models/{model_id}/rules", json=body(rationale=text))
    assert r.status_code == 422


def test_the_rationale_is_stored_listed_and_audited(client, model_id):
    created = client.post(f"/api/v1/models/{model_id}/rules", json=body())
    assert created.status_code == 201
    rule_id = created.json()["rule_id"]
    assert created.json()["rationale"] == REASON

    listed = client.get(f"/api/v1/models/{model_id}/rules").json()
    assert [r["rationale"] for r in listed] == [REASON]

    entries = audit_payloads(rule_id)
    assert entries[0]["action"] == "created"
    assert entries[0]["rule"]["rationale"] == REASON


def test_changing_the_rationale_is_audited_with_old_and_new_text(client, model_id):
    rule_id = client.post(f"/api/v1/models/{model_id}/rules", json=body()).json()["rule_id"]
    new_reason = "Reviewed after the Q4 incident: threshold kept, reason updated."
    r = client.patch(f"/api/v1/rules/{rule_id}", json={"rationale": new_reason})
    assert r.status_code == 200
    assert r.json()["rationale"] == new_reason

    entries = audit_payloads(rule_id)
    assert entries[-1]["action"] == "updated"
    assert entries[-1]["changes"]["rationale"] == {"from": REASON, "to": new_reason}


def test_a_too_short_rationale_cannot_be_patched_in(client, model_id):
    rule_id = client.post(f"/api/v1/models/{model_id}/rules", json=body()).json()["rule_id"]
    r = client.patch(f"/api/v1/rules/{rule_id}", json={"rationale": "short"})
    assert r.status_code == 422


def test_a_rule_without_a_rationale_from_before_the_field_can_still_be_changed(client, model_id):
    legacy = PolicyRule(model_id=model_id, name="Legacy", metric="psi", target="age",
                        comparator="gt", threshold=0.2, severity="info", created_by="old")
    with psycopg.connect(DATABASE_URL, row_factory=dict_row) as conn:
        rule_id = str(alerting.create_rule(conn, legacy)["rule_id"])
    r = client.patch(f"/api/v1/rules/{rule_id}", json={"enabled": False})
    assert r.status_code == 200
    assert r.json()["rationale"] is None
    assert r.json()["enabled"] is False