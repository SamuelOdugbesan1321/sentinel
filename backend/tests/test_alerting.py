"""Tests for policy rules and alerts stored in the database (alerting.py)."""

import uuid
from datetime import datetime, timedelta, timezone

import psycopg
import pytest
from psycopg.rows import dict_row
from pydantic import ValidationError

from app import alerting, audit
from app.db import DATABASE_URL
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

VALUES = [0.05, 0.12, 0.13, 0.14, 0.05, 0.20, 0.30]
BASE = datetime(2025, 3, 1, tzinfo=timezone.utc)


@pytest.fixture
def conn():
    c = psycopg.connect(DATABASE_URL, row_factory=dict_row)
    yield c
    c.close()


@pytest.fixture
def model_id(conn):
    """A test model with 7 known PSI snapshots for the feature 'age'."""
    mid = "test_" + uuid.uuid4().hex[:8]
    conn.execute(
        "INSERT INTO model_registry (model_id, display_name, model_type) "
        "VALUES (%s, %s, 'credit')",
        (mid, "Test model"),
    )
    for i, v in enumerate(VALUES):
        end = BASE + timedelta(hours=i)
        conn.execute(
            "INSERT INTO metric_snapshots "
            "(model_id, metric, target, window_start, window_end, window_size, value) "
            "VALUES (%s, 'psi', 'age', %s, %s, 500, %s)",
            (mid, end - timedelta(hours=1), end, v),
        )
    conn.commit()
    yield mid
    conn.rollback()
    conn.execute("DELETE FROM alerts WHERE model_id = %s", (mid,))
    conn.execute("DELETE FROM policy_rules WHERE model_id = %s", (mid,))
    conn.execute("DELETE FROM metric_snapshots WHERE model_id = %s", (mid,))
    conn.execute("DELETE FROM model_registry WHERE model_id = %s", (mid,))
    conn.commit()


def make_rule(mid, **kw):
    fields = dict(
        name="Age drift warning", model_id=mid, metric="psi", target="age",
        comparator="gt", threshold=0.10, persistence=2, severity="warning",
        created_by="tester",
    )
    fields.update(kw)
    return PolicyRule(**fields)


def audit_payloads(conn, ref_id, entry_type):
    rows = conn.execute(
        "SELECT payload FROM audit_log WHERE ref_id = %s AND entry_type = %s ORDER BY entry_id",
        (ref_id, entry_type),
    ).fetchall()
    return [r["payload"] for r in rows]


def test_create_rule_stores_it_and_logs_it(conn, model_id):
    rule = alerting.create_rule(conn, make_rule(model_id))
    conn.commit()
    stored = alerting.list_rules(conn, model_id)
    assert len(stored) == 1
    assert stored[0]["name"] == "Age drift warning"
    assert stored[0]["persistence"] == 2
    entries = audit_payloads(conn, rule["rule_id"], "rule_change")
    assert len(entries) == 1
    assert entries[0]["action"] == "created"
    assert entries[0]["rule"]["threshold"] == 0.10


def test_create_rule_for_unknown_model(conn):
    with pytest.raises(LookupError):
        alerting.create_rule(conn, make_rule("no_such_model_xyz"))
    conn.rollback()


def test_update_rule_logs_before_and_after(conn, model_id):
    rule = alerting.create_rule(conn, make_rule(model_id))
    conn.commit()
    updated = alerting.update_rule(conn, rule["rule_id"], {"persistence": 3, "threshold": 0.2})
    conn.commit()
    assert updated["persistence"] == 3
    assert updated["threshold"] == 0.2
    entries = audit_payloads(conn, rule["rule_id"], "rule_change")
    assert [e["action"] for e in entries] == ["created", "updated"]
    assert entries[1]["changes"]["persistence"] == {"from": 2, "to": 3}
    assert entries[1]["changes"]["threshold"] == {"from": 0.1, "to": 0.2}
    # a no-op update writes nothing to the audit log
    alerting.update_rule(conn, rule["rule_id"], {"persistence": 3})
    conn.commit()
    assert len(audit_payloads(conn, rule["rule_id"], "rule_change")) == 2


def test_update_rejects_invalid_values_and_identity_fields(conn, model_id):
    rule = alerting.create_rule(conn, make_rule(model_id))
    conn.commit()
    with pytest.raises(ValidationError):
        alerting.update_rule(conn, rule["rule_id"], {"threshold": -1})
    conn.rollback()
    with pytest.raises(ValueError):
        alerting.update_rule(conn, rule["rule_id"], {"metric": "ks"})
    with pytest.raises(ValueError):
        alerting.update_rule(conn, rule["rule_id"], {})


def test_delete_is_soft_and_logged(conn, model_id):
    rule = alerting.create_rule(conn, make_rule(model_id))
    conn.commit()
    alerting.delete_rule(conn, rule["rule_id"])
    conn.commit()
    assert alerting.list_rules(conn, model_id) == []
    kept = alerting.list_rules(conn, model_id, include_deleted=True)
    assert len(kept) == 1 and kept[0]["deleted_at"] is not None
    entries = audit_payloads(conn, rule["rule_id"], "rule_change")
    assert [e["action"] for e in entries] == ["created", "deleted"]
    with pytest.raises(LookupError):
        alerting.delete_rule(conn, rule["rule_id"])
    conn.rollback()


def test_evaluate_raises_expected_alerts_and_logs_each(conn, model_id):
    alerting.create_rule(conn, make_rule(model_id))
    conn.commit()
    result = alerting.evaluate_model(conn, model_id)
    conn.commit()
    assert result["rules_evaluated"] == 1
    assert result["alerts_created"] == 2
    assert result["alerts_existing"] == 0
    ends = sorted(a["window_end"] for a in result["alerts"])
    # persistence 2 on [.05,.12,.13,.14,.05,.20,.30]: alerts at the 3rd and 7th window
    assert ends == [BASE + timedelta(hours=2), BASE + timedelta(hours=6)]
    for a in result["alerts"]:
        entries = [e for e in audit_payloads(conn, a["alert_id"], "alert") if e["event"] == "raised"]
        assert len(entries) == 1
        assert entries[0]["event"] == "raised"
        assert entries[0]["message"] == a["message"]
        assert entries[0]["value"] == a["value"]
    assert audit.verify_chain(conn)["ok"] is True


def test_evaluate_twice_does_not_duplicate_alerts(conn, model_id):
    alerting.create_rule(conn, make_rule(model_id))
    conn.commit()
    first = alerting.evaluate_model(conn, model_id)
    conn.commit()
    second = alerting.evaluate_model(conn, model_id)
    conn.commit()
    assert first["alerts_created"] == 2
    assert second["alerts_created"] == 0
    assert second["alerts_existing"] == 2
    assert len(alerting.list_alerts(conn, model_id)) == 2
    n = conn.execute(
        "SELECT count(*) AS n FROM audit_log WHERE model_id = %s AND entry_type = 'alert'",
        (model_id,),
    ).fetchone()["n"]
    assert n == 3  # 2 raised + 1 breach_ended


def test_disabled_rules_are_not_evaluated(conn, model_id):
    rule = alerting.create_rule(conn, make_rule(model_id))
    alerting.update_rule(conn, rule["rule_id"], {"enabled": False})
    conn.commit()
    result = alerting.evaluate_model(conn, model_id)
    conn.commit()
    assert result["rules_evaluated"] == 0
    assert result["alerts_created"] == 0


def test_alert_status_transitions_are_enforced_and_logged(conn, model_id):
    alerting.create_rule(conn, make_rule(model_id))
    conn.commit()
    alert_id = alerting.evaluate_model(conn, model_id)["alerts"][0]["alert_id"]
    conn.commit()
    assert alerting.set_alert_status(conn, alert_id, "acknowledged", "officer")["status"] == "acknowledged"
    conn.commit()
    assert alerting.set_alert_status(conn, alert_id, "resolved", "officer")["status"] == "resolved"
    conn.commit()
    with pytest.raises(ValueError):
        alerting.set_alert_status(conn, alert_id, "acknowledged", "officer")
    conn.rollback()
    with pytest.raises(ValueError):
        alerting.set_alert_status(conn, alert_id, "open", "officer")
    events = [e["event"] for e in audit_payloads(conn, alert_id, "alert")]
    assert events == ["raised", "breach_ended", "status_changed", "status_changed"]