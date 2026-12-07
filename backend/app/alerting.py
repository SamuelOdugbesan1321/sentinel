"""Database side of the policy engine (Status Update 6, recovery added in Update 7).

Rules, alert generation and alert status changes. Every change that matters
for accountability also appends an entry to the hash-chained audit log.
Functions here do not commit; the caller (API layer or test) does.
"""
from psycopg.rows import dict_row

from . import audit
from .evaluator import build_message, build_recovery_message, find_episodes
from .rules import PolicyRule

RULE_COLUMNS = (
    "rule_id, model_id, name, metric, target, comparator, threshold, persistence, "
    "severity, enabled, created_by, rationale, created_at, updated_at, deleted_at"
)
_RULE_FIELDS = (
    "name", "model_id", "metric", "target", "comparator", "threshold",
    "persistence", "severity", "enabled", "created_by", "rationale",
)
# metric, target and model_id are the identity of a rule and cannot be changed.
PATCHABLE = {"name", "comparator", "threshold", "persistence", "severity", "enabled",
             "rationale"}
TRANSITIONS = {
    "open": {"acknowledged", "resolved"},
    "acknowledged": {"resolved"},
    "resolved": set(),
}


def _plain(x):
    """Return the plain value of an Enum member (or the value itself if it is not an Enum)."""
    return getattr(x, "value", x)


def _rule_view(row) -> dict:
    """JSON-ready copy of a rule row for audit payloads."""
    view = {k: row[k] for k in _RULE_FIELDS}
    view["rule_id"] = str(row["rule_id"])
    return view


def _require_model(cur, model_id):
    """Raise LookupError if no model with this id is registered."""
    cur.execute("SELECT 1 FROM model_registry WHERE model_id = %s", (model_id,))
    if cur.fetchone() is None:
        raise LookupError(f"unknown model: {model_id}")


def _get_rule(cur, rule_id):
    """Fetch one non-deleted rule row and lock it (FOR UPDATE) until the transaction ends."""
    cur.execute(
        f"SELECT {RULE_COLUMNS} FROM policy_rules "
        "WHERE rule_id = %s AND deleted_at IS NULL FOR UPDATE",
        (rule_id,),
    )
    row = cur.fetchone()
    if row is None:
        raise LookupError(f"unknown rule: {rule_id}")
    return row


def create_rule(conn, rule: PolicyRule) -> dict:
    """Store a new policy rule for a registered model and return it as a dict."""
    with conn.cursor(row_factory=dict_row) as cur:
        _require_model(cur, rule.model_id)
        cur.execute(
            f"""
            INSERT INTO policy_rules
                (model_id, name, metric, target, comparator, threshold,
                 persistence, severity, enabled, created_by, rationale)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING {RULE_COLUMNS}
            """,
            (
                rule.model_id, rule.name, rule.metric.value, rule.target,
                rule.comparator.value, rule.threshold, rule.persistence,
                rule.severity.value, rule.enabled, rule.created_by, rule.rationale,
            ),
        )
        row = cur.fetchone()
    audit.append_entry(
        conn, "rule_change", {"action": "created", "rule": _rule_view(row)},
        model_id=row["model_id"], ref_id=row["rule_id"],
    )
    return row


def list_rules(conn, model_id: str, include_deleted: bool = False) -> list[dict]:
    """Return a model's rules, oldest first; deleted rules only when include_deleted is True."""
    sql = f"SELECT {RULE_COLUMNS} FROM policy_rules WHERE model_id = %s"
    if not include_deleted:
        sql += " AND deleted_at IS NULL"
    sql += " ORDER BY created_at, rule_id"
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, (model_id,))
        return cur.fetchall()


def update_rule(conn, rule_id, changes: dict) -> dict:
    """Change name, comparator, threshold, persistence, severity or enabled.

    The merged rule is validated with the same PolicyRule model used on
    creation (pydantic ValidationError if invalid). Changing nothing writes
    nothing to the audit log.
    """
    unknown = set(changes) - PATCHABLE
    if unknown:
        raise ValueError(f"cannot change: {sorted(unknown)}")
    if not changes:
        raise ValueError("no changes given")
    changes = {k: _plain(v) for k, v in changes.items()}

    with conn.cursor(row_factory=dict_row) as cur:
        row = _get_rule(cur, rule_id)
        merged = {k: row[k] for k in _RULE_FIELDS}
        merged.update(changes)
        PolicyRule(**merged)  # validation only
        diff = {
            k: {"from": row[k], "to": v} for k, v in changes.items() if row[k] != v
        }
        if not diff:
            return row
        assignments = ", ".join(f"{k} = %s" for k in diff)  # keys are whitelisted
        cur.execute(
            f"UPDATE policy_rules SET {assignments}, updated_at = now() "
            f"WHERE rule_id = %s RETURNING {RULE_COLUMNS}",
            [d["to"] for d in diff.values()] + [row["rule_id"]],
        )
        new_row = cur.fetchone()
    audit.append_entry(
        conn, "rule_change",
        {"action": "updated", "rule_id": str(row["rule_id"]), "changes": diff},
        model_id=row["model_id"], ref_id=row["rule_id"],
    )
    return new_row


def delete_rule(conn, rule_id) -> dict:
    """Soft delete: the row stays so old alerts keep a valid rule reference."""
    with conn.cursor(row_factory=dict_row) as cur:
        row = _get_rule(cur, rule_id)
        cur.execute(
            f"UPDATE policy_rules SET deleted_at = now(), updated_at = now() "
            f"WHERE rule_id = %s RETURNING {RULE_COLUMNS}",
            (row["rule_id"],),
        )
        new_row = cur.fetchone()
    audit.append_entry(
        conn, "rule_change", {"action": "deleted", "rule": _rule_view(row)},
        model_id=row["model_id"], ref_id=row["rule_id"],
    )
    return new_row


def evaluate_model(conn, model_id: str) -> dict:
    """Check every enabled rule of the model against its stored snapshots.

    New alerts are inserted (one per rule and window; repeats are skipped) and
    each new alert gets an audit entry holding the evidence: rule values,
    metric value, window and message. When an alerting breach has ended (the
    first window after it that does not breach), the alert gets
    `recovered_window_end` and a `breach_ended` audit entry, once. The alert
    status is not changed: recovery is an observation, status is a decision.
    """
    created = []
    recovered = []
    existing = 0
    with conn.cursor(row_factory=dict_row) as cur:
        _require_model(cur, model_id)
        cur.execute(
            f"SELECT {RULE_COLUMNS} FROM policy_rules "
            "WHERE model_id = %s AND enabled AND deleted_at IS NULL "
            "ORDER BY created_at, rule_id",
            (model_id,),
        )
        rules = cur.fetchall()
        for rule in rules:
            cur.execute(
                "SELECT snapshot_id, window_end, value FROM metric_snapshots "
                "WHERE model_id = %s AND metric = %s AND target = %s "
                "ORDER BY window_end",
                (model_id, rule["metric"], rule["target"]),
            )
            points = cur.fetchall()
            for episode in find_episodes(
                points, rule["comparator"], rule["threshold"], rule["persistence"]
            ):
                cand = episode.alert
                message = build_message(rule, cand)
                cur.execute(
                    """
                    INSERT INTO alerts (rule_id, snapshot_id, model_id, window_end, severity, message)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    ON CONFLICT (rule_id, window_end) DO NOTHING
                    RETURNING alert_id
                    """,
                    (rule["rule_id"], cand.snapshot_id, model_id, cand.window_end,
                     rule["severity"], message),
                )
                row = cur.fetchone()
                if row is not None:
                    alert_id = row["alert_id"]
                    already_recovered = False
                    created.append({
                        "alert_id": str(alert_id),
                        "rule_id": str(rule["rule_id"]),
                        "rule_name": rule["name"],
                        "severity": rule["severity"],
                        "window_end": cand.window_end,
                        "value": cand.value,
                        "message": message,
                    })
                    audit.append_entry(
                        conn, "alert",
                        {
                            "event": "raised",
                            "alert_id": str(alert_id),
                            "rule_id": str(rule["rule_id"]),
                            "rule_name": rule["name"],
                            "metric": rule["metric"],
                            "target": rule["target"],
                            "comparator": rule["comparator"],
                            "threshold": rule["threshold"],
                            "persistence": rule["persistence"],
                            "severity": rule["severity"],
                            "value": cand.value,
                            "snapshot_id": str(cand.snapshot_id),
                            "window_end": cand.window_end.isoformat(),
                            "message": message,
                        },
                        model_id=model_id, ref_id=alert_id,
                    )
                else:
                    existing += 1
                    cur.execute(
                        "SELECT alert_id, recovered_window_end FROM alerts "
                        "WHERE rule_id = %s AND window_end = %s",
                        (rule["rule_id"], cand.window_end),
                    )
                    old = cur.fetchone()
                    alert_id = old["alert_id"]
                    already_recovered = old["recovered_window_end"] is not None

                rec = episode.recovery
                if rec is not None and not already_recovered:
                    cur.execute(
                        "UPDATE alerts SET recovered_window_end = %s WHERE alert_id = %s",
                        (rec["window_end"], alert_id),
                    )
                    rec_message = build_recovery_message(rule, rec)
                    recovered.append({
                        "alert_id": str(alert_id),
                        "rule_id": str(rule["rule_id"]),
                        "rule_name": rule["name"],
                        "window_end": rec["window_end"],
                        "value": rec["value"],
                        "message": rec_message,
                    })
                    audit.append_entry(
                        conn, "alert",
                        {
                            "event": "breach_ended",
                            "alert_id": str(alert_id),
                            "rule_id": str(rule["rule_id"]),
                            "rule_name": rule["name"],
                            "metric": rule["metric"],
                            "target": rule["target"],
                            "comparator": rule["comparator"],
                            "threshold": rule["threshold"],
                            "value": rec["value"],
                            "snapshot_id": str(rec["snapshot_id"]),
                            "window_end": rec["window_end"].isoformat(),
                            "breach_window_end": cand.window_end.isoformat(),
                            "message": rec_message,
                        },
                        model_id=model_id, ref_id=alert_id,
                    )
    return {
        "model_id": model_id,
        "rules_evaluated": len(rules),
        "alerts_created": len(created),
        "alerts_existing": existing,
        "alerts_recovered": len(recovered),
        "alerts": created,
        "recoveries": recovered,
    }


def list_alerts(conn, model_id: str, status: str | None = None, limit: int = 100) -> list[dict]:
    """Return a model's alerts with the details of the rule that raised each one.

    Optionally filtered by status and limited to `limit` rows.
    """
    sql = (
        "SELECT a.alert_id, a.rule_id, a.snapshot_id, a.model_id, a.window_end, "
        "a.recovered_window_end, a.severity, a.status, a.message, a.raised_at, "
        "r.name AS rule_name, r.metric, r.target, r.comparator, r.threshold, r.rationale "
        "FROM alerts a JOIN policy_rules r ON r.rule_id = a.rule_id "
        "WHERE a.model_id = %s"
    )
    params = [model_id]
    if status is not None:
        sql += " AND a.status = %s"
        params.append(status)
    sql += " ORDER BY a.raised_at DESC, a.alert_id LIMIT %s"
    params.append(limit)
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, params)
        return cur.fetchall()


def set_alert_status(conn, alert_id, new_status: str, by: str) -> dict:
    """open -> acknowledged or resolved; acknowledged -> resolved."""
    if new_status not in ("acknowledged", "resolved"):
        raise ValueError("status must be 'acknowledged' or 'resolved'")
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT alert_id, model_id, status FROM alerts WHERE alert_id = %s FOR UPDATE",
            (alert_id,),
        )
        row = cur.fetchone()
        if row is None:
            raise LookupError(f"unknown alert: {alert_id}")
        if new_status not in TRANSITIONS[row["status"]]:
            raise ValueError(f"cannot change alert from {row['status']} to {new_status}")
        cur.execute("UPDATE alerts SET status = %s WHERE alert_id = %s", (new_status, row["alert_id"]))
    audit.append_entry(
        conn, "alert",
        {"event": "status_changed", "alert_id": str(row["alert_id"]),
         "from": row["status"], "to": new_status, "by": by},
        model_id=row["model_id"], ref_id=row["alert_id"],
    )
    return {"alert_id": str(row["alert_id"]), "status": new_status}