"""Tests for recovering an alert when the metric is back within its limit."""

from datetime import datetime, timedelta

import pytest

from app import alerting, audit

from .test_alerting import BASE, _database_reachable, audit_payloads, conn, make_rule, model_id  # noqa: F401

pytestmark = pytest.mark.skipif(
    not _database_reachable(), reason="TimescaleDB is not reachable"
)


def two_alerts(result):
    return sorted(result["alerts"], key=lambda a: a["window_end"])


def test_recovery_is_recorded_and_the_later_breach_is_a_new_alert(conn, model_id):
    alerting.create_rule(conn, make_rule(model_id))
    conn.commit()
    result = alerting.evaluate_model(conn, model_id)
    conn.commit()
    assert result["alerts_created"] == 2
    assert result["alerts_recovered"] == 1
    first, second = two_alerts(result)
    assert first["alert_id"] != second["alert_id"]
    # the second breach started after the first one ended (window 4 = BASE + 4 h)
    assert second["window_end"] > BASE + timedelta(hours=4)

    rows = {str(a["alert_id"]): a for a in alerting.list_alerts(conn, model_id)}
    assert rows[first["alert_id"]]["recovered_window_end"] == BASE + timedelta(hours=4)
    assert rows[second["alert_id"]]["recovered_window_end"] is None
    # recovery is an observation: the alert stays open for a person to decide
    assert rows[first["alert_id"]]["status"] == "open"

    events = audit_payloads(conn, first["alert_id"], "alert")
    assert [e["event"] for e in events] == ["raised", "breach_ended"]
    assert datetime.fromisoformat(events[1]["window_end"]) == BASE + timedelta(hours=4)
    assert events[1]["value"] == 0.05
    assert [e["event"] for e in audit_payloads(conn, second["alert_id"], "alert")] == ["raised"]
    assert audit.verify_chain(conn)["ok"] is True


def test_evaluating_again_does_not_repeat_the_recovery(conn, model_id):
    alerting.create_rule(conn, make_rule(model_id))
    conn.commit()
    alerting.evaluate_model(conn, model_id)
    conn.commit()
    again = alerting.evaluate_model(conn, model_id)
    conn.commit()
    assert again["alerts_created"] == 0
    assert again["alerts_recovered"] == 0
    n = conn.execute(
        "SELECT count(*) AS n FROM audit_log WHERE model_id = %s "
        "AND entry_type = 'alert' AND payload->>'event' = 'breach_ended'",
        (model_id,),
    ).fetchone()["n"]
    assert n == 1


def test_recovery_is_found_when_a_later_snapshot_arrives(conn, model_id):
    alerting.create_rule(conn, make_rule(model_id))
    conn.commit()
    alerting.evaluate_model(conn, model_id)
    conn.commit()
    end = BASE + timedelta(hours=7)
    conn.execute(
        "INSERT INTO metric_snapshots "
        "(model_id, metric, target, window_start, window_end, window_size, value) "
        "VALUES (%s, 'psi', 'age', %s, %s, 500, %s)",
        (model_id, end - timedelta(hours=1), end, 0.05),
    )
    conn.commit()
    again = alerting.evaluate_model(conn, model_id)
    conn.commit()
    assert again["alerts_created"] == 0
    assert again["alerts_recovered"] == 1
    latest = max(alerting.list_alerts(conn, model_id), key=lambda a: a["window_end"])
    assert latest["recovered_window_end"] == end
    assert [e["event"] for e in audit_payloads(conn, latest["alert_id"], "alert")] == [
        "raised", "breach_ended"]