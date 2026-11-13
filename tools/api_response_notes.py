"""Hand-written response shapes for endpoints without a response_model.

Field lists come from the return statements in backend/app (metrics_api.py,
governance_api.py, alerting.py, audit.py). Examples are real responses from the
running API, shortened. Update this file when a response changes.
"""

RULE_FIELDS = [
    ("rule_id", "uuid", "Rule identifier"),
    ("model_id", "string", "Model the rule belongs to"),
    ("name", "string", "Rule name"),
    ("metric", "string", "psi, ks, dpd or eod"),
    ("target", "string", "Feature or protected attribute the metric is computed on"),
    ("comparator", "string", "Comparison operator, for example gt"),
    ("threshold", "number", "Value the metric is compared with"),
    ("persistence", "integer", "Consecutive windows that must breach before an alert is raised"),
    ("severity", "string", "Severity label of the alert, for example info, warning, critical"),
    ("enabled", "boolean", "Disabled rules are not evaluated"),
    ("created_by", "string", "Who created the rule"),
    ("rationale", "string or null", "Why the threshold was chosen"),
    ("created_at", "datetime", "Creation time (UTC)"),
    ("updated_at", "datetime", "Last change (UTC)"),
    ("deleted_at", "datetime or null", "Set when the rule was soft-deleted"),
]

ALERT_FIELDS = [
    ("alert_id", "uuid", "Alert identifier"),
    ("rule_id", "uuid", "Rule that raised the alert"),
    ("snapshot_id", "uuid", "Metric snapshot that started the breach episode"),
    ("model_id", "string", "Model"),
    ("window_end", "datetime", "End of the window where the episode started"),
    ("recovered_window_end", "datetime or null", "End of the window where the metric recovered"),
    ("severity", "string", "Severity of the rule"),
    ("status", "string", "open, acknowledged or resolved"),
    ("message", "string", "Human-readable description of the breach"),
    ("raised_at", "datetime", "When the alert was raised"),
    ("rule_name", "string", "Name of the rule"),
    ("metric", "string", "Metric of the rule"),
    ("target", "string", "Target of the rule"),
    ("comparator", "string", "Comparator of the rule"),
    ("threshold", "number", "Threshold of the rule"),
    ("rationale", "string or null", "Rationale recorded on the rule"),
]

RESPONSES = {
    ("get", "/health"): {
        "fields": [("status", "string", "ok when the service is running")],
        "example": '{"status": "ok"}',
    },
    ("get", "/api/v1/models"): {
        "fields": [
            ("model_id", "string", "Model identifier"),
            ("display_name", "string", "Display name"),
            ("model_type", "string", "credit or fraud"),
            ("decisions", "integer", "Stored decision records"),
            ("snapshots", "integer", "Stored metric snapshots"),
        ],
        "example": '[{"model_id": "german_credit_v1", "display_name": "German Credit stand-in model", "model_type": "credit", "decisions": 1000, "snapshots": 106}]',
    },
    ("get", "/api/v1/models/{model_id}/metrics/targets"): {
        "fields": [
            ("metric", "string", "psi, ks, dpd or eod"),
            ("target", "string", "Feature, score or protected attribute"),
            ("snapshots", "integer", "Number of snapshots in the series"),
            ("latest", "number", "Most recent value"),
            ("highest", "number", "Highest value in the series"),
            ("latest_at", "datetime", "Window end of the latest value"),
        ],
        "example": '[{"metric": "psi", "target": "Amount", "snapshots": 93, "latest": 0.14591672332274416, "highest": 0.3101124908576133, "latest_at": "2025-01-02T23:59:28+00:00"}]',
    },
    ("get", "/api/v1/models/{model_id}/metrics"): {
        "fields": [
            ("model_id", "string", "Model"),
            ("metric", "string", "Requested metric"),
            ("target", "string", "Requested target"),
            ("points", "array", "Snapshots, oldest first: window_start, window_end, window_size, value, p_value (null unless the metric has one)"),
        ],
        "example": '{"model_id": "german_credit_v1", "metric": "psi", "target": "age", "points": [{"window_start": "2025-02-01T06:00:00+00:00", "window_end": "2025-02-09T13:00:00+00:00", "window_size": 200, "value": 0.052435581778164486, "p_value": null}]}',
    },
    ("post", "/api/v1/models/{model_id}/metrics/run"): {
        "fields": [
            ("model_id", "string", "Model"),
            ("snapshots_written", "integer", "Snapshots written by this run (previous snapshots are replaced)"),
            ("baseline", "integer", "Baseline size used"),
            ("window", "integer", "Window size used"),
            ("step", "integer", "Step between windows"),
            ("evaluation", "object or null", "rules_evaluated, alerts_created, alerts_existing, alerts_recovered; null when evaluate=false"),
        ],
    },
    ("get", "/api/v1/models/{model_id}/rules"): {
        "fields": RULE_FIELDS,
        "example": '[{"rule_id": "be4f46e2-2449-4a1a-91e6-66bbf4108a7d", "model_id": "german_credit_v1", "name": "Demo drift rule", "metric": "psi", "target": "age", "comparator": "gt", "threshold": 0.1, "persistence": 2, "severity": "warning", "enabled": true, "created_by": "trace_demo", "rationale": null, "created_at": "2026-11-02T06:12:26.776110+00:00", "updated_at": "2026-11-02T06:12:26.776110+00:00", "deleted_at": null}]',
    },
    ("post", "/api/v1/models/{model_id}/rules"): {
        "fields": RULE_FIELDS,
    },
    ("patch", "/api/v1/rules/{rule_id}"): {
        "fields": RULE_FIELDS,
    },
    ("delete", "/api/v1/rules/{rule_id}"): {
        "fields": [
            ("rule_id", "string", "The deleted rule"),
            ("deleted", "boolean", "Always true on success"),
        ],
    },
    ("post", "/api/v1/models/{model_id}/evaluate"): {
        "fields": [
            ("model_id", "string", "Model"),
            ("rules_evaluated", "integer", "Enabled rules checked"),
            ("alerts_created", "integer", "New alerts raised"),
            ("alerts_existing", "integer", "Breach episodes that already had an alert"),
            ("alerts_recovered", "integer", "Alerts whose metric recovered"),
            ("alerts", "array", "The alerts created by this call"),
            ("recoveries", "array", "The recoveries recorded by this call"),
        ],
    },
    ("get", "/api/v1/models/{model_id}/alerts"): {
        "fields": ALERT_FIELDS,
        "example": '[{"alert_id": "02e3ca0e-2384-4b8c-a1bc-1ecfb7fbf550", "rule_id": "ac7c8c2a-d417-4595-bd27-7497f822c9aa", "snapshot_id": "515edae0-c8f0-41bf-977e-8376a88bdd87", "model_id": "german_credit_v1", "window_end": "2025-01-25T23:00:00+00:00", "recovered_window_end": "2025-01-30T03:00:00+00:00", "severity": "info", "status": "acknowledged", "message": "Age drift test: PSI of \'age\' was 0.0689, which is > 0.05 for 1 consecutive window(s) ending 2025-01-25T23:00:00+00:00.", "raised_at": "2026-11-07T09:29:56.681192+00:00", "rule_name": "Age drift test", "metric": "psi", "target": "age", "comparator": "gt", "threshold": 0.05, "rationale": "Test rule for Update 7 evidence: any PSI above 0.05 on age should raise an alert."}]',
    },
    ("patch", "/api/v1/alerts/{alert_id}"): {
        "fields": [
            ("alert_id", "string", "The alert"),
            ("status", "string", "The new status"),
        ],
    },
    ("get", "/api/v1/models/{model_id}/audit"): {
        "fields": [
            ("entry_id", "integer", "Position in the hash chain"),
            ("logged_at", "datetime", "When the entry was written"),
            ("model_id", "string or null", "Model the entry belongs to"),
            ("entry_type", "string", "decision, metric, alert or rule_change"),
            ("ref_id", "string or null", "Related object, for example an alert id"),
            ("payload", "object", "Event details"),
            ("prev_hash", "string", "SHA-256 of the previous entry"),
            ("entry_hash", "string", "SHA-256 of this entry"),
        ],
        "example": '[{"entry_id": 2977, "logged_at": "2026-11-07T23:14:37.671374+00:00", "model_id": "fraud_creditcard_v1", "entry_type": "metric", "ref_id": null, "payload": {"step": 100, "event": "run", "window": 500, "baseline": 300, "snapshots_written": 2790}, "prev_hash": "5dc4d8214f28810d362a6ba264f4e16fdbdab406676ad225fd990172059338c1", "entry_hash": "2559ff11c70eff46080115a42e71acd09898d5688754892162b615ae5438b9c0"}]',
    },
    ("get", "/api/v1/audit/verify"): {
        "fields": [
            ("ok", "boolean", "True when the whole chain recomputes correctly"),
            ("entries", "integer", "Entries checked"),
            ("first_bad_entry_id", "integer or null", "First entry that fails verification"),
        ],
        "example": '{"ok": true, "entries": 3321, "first_bad_entry_id": null}',
    },
}
