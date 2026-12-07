"""Trace an alert from a metric breach to its audit-log entries (Status Update 6).

Runs the whole governance pipeline on one stored model, directly against the database:
  1. recompute the rolling PSI / KS / DPD snapshots (and log the run),
  2. create two demonstration policy rules (one drift rule, one fairness rule),
  3. evaluate the rules against the stored snapshots and raise alerts,
  4. print, for the first alert, the metric snapshot that breached, the rule, the
     alert and the hash-chained audit entries that record it,
  5. verify the whole audit chain.

Example (from the repository root, database running, model already loaded):
    python tools/trace_alert.py --model-id german_credit_v1

Demonstration rules are created by the user "trace_demo". Running the script again
retires the previous demonstration rules (soft delete, logged) before creating new ones.
With small windows the metrics are noisy (see docs/integration-notes.md), so an alert
here shows that the pipeline works, not that a real model drifted or is unfair.
"""
import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

import psycopg  # noqa: E402
from psycopg.rows import dict_row  # noqa: E402

from app import alerting, audit  # noqa: E402
from app.metrics_api import _snapshot_digest  # noqa: E402
from app.rules import PolicyRule  # noqa: E402
from app.runner import run_for_model  # noqa: E402

DEFAULT_URL = os.environ.get(
    "DATABASE_URL", "postgresql://sentinel:sentinel@localhost:5432/sentinel"
)
DEMO_USER = "trace_demo"


def short(h):
    """First 16 characters of a hash followed by '...'."""
    return h[:16] + "..."


def main():
    """Command-line entry point: trace one alert back to its snapshot and audit entries."""
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--model-id", required=True)
    ap.add_argument("--baseline", type=int, default=300)
    ap.add_argument("--window", type=int, default=200)
    ap.add_argument("--step", type=int, default=50)
    ap.add_argument("--psi-target", default="age")
    ap.add_argument("--psi-threshold", type=float, default=0.10)
    ap.add_argument("--psi-persistence", type=int, default=2)
    ap.add_argument("--dpd-target", default="sex")
    ap.add_argument("--dpd-threshold", type=float, default=0.10)
    ap.add_argument("--dpd-persistence", type=int, default=3)
    ap.add_argument("--database-url", default=DEFAULT_URL)
    args = ap.parse_args()
    m = args.model_id

    with psycopg.connect(args.database_url, row_factory=dict_row) as conn:
        if conn.execute("SELECT 1 FROM model_registry WHERE model_id = %s", (m,)).fetchone() is None:
            sys.exit(f"model '{m}' is not registered")

        print(f"1. Metric snapshots for {m} (baseline {args.baseline}, window {args.window}, step {args.step})")
        written = run_for_model(conn, m, args.baseline, args.window, args.step)
        conn.commit()
        run_entry = audit.append_entry(
            conn, "metric",
            {"event": "run", "baseline": args.baseline, "window": args.window,
             "step": args.step, "snapshots_written": written,
             "digest": _snapshot_digest(conn, m)},
            model_id=m,
        )
        conn.commit()
        print(f"   {written} snapshots written; logged as audit entry #{run_entry['entry_id']}")

        print("2. Policy rules")
        for r in alerting.list_rules(conn, m):
            if r["created_by"] == DEMO_USER:
                alerting.delete_rule(conn, r["rule_id"])
        conn.commit()
        available = {
            (r["metric"], r["target"]): r["n"]
            for r in conn.execute(
                "SELECT metric::text AS metric, target, count(*) AS n "
                "FROM metric_snapshots WHERE model_id = %s GROUP BY 1, 2", (m,)
            ).fetchall()
        }
        specs = [
            ("Demo drift rule", "psi", args.psi_target, args.psi_threshold, args.psi_persistence, "warning"),
            ("Demo parity rule", "dpd", args.dpd_target, args.dpd_threshold, args.dpd_persistence, "critical"),
        ]
        for name, metric, target, thr, pers, sev in specs:
            if (metric, target) not in available:
                print(f"   skipped: no {metric}/{target} snapshots. Available: "
                      + ", ".join(f"{a}/{b}" for a, b in sorted(available)))
                continue
            rule = alerting.create_rule(conn, PolicyRule(
                name=name, model_id=m, metric=metric, target=target, comparator="gt",
                threshold=thr, persistence=pers, severity=sev, created_by=DEMO_USER,
                rationale=f"Demo rule for the trace: {name} (thresholds not calibrated)."))
            print(f"   created: {name}: {metric.upper()} of '{target}' > {thr:g} "
                  f"for {pers} window(s), {sev}  (rule {rule['rule_id']})")
        conn.commit()

        result = alerting.evaluate_model(conn, m)
        conn.commit()
        print(f"3. Evaluation: {result['rules_evaluated']} rule(s) checked, "
              f"{result['alerts_created']} alert(s) raised")
        for a in result["alerts"]:
            print(f"   [{a['severity']}] {a['message']}")

        if result["alerts"]:
            a = result["alerts"][0]
            alert = conn.execute(
                "SELECT alert_id, rule_id, snapshot_id, status, severity FROM alerts WHERE alert_id = %s",
                (a["alert_id"],)).fetchone()
            snap = conn.execute(
                "SELECT metric::text AS metric, target, window_start, window_end, window_size, value "
                "FROM metric_snapshots WHERE snapshot_id = %s", (alert["snapshot_id"],)).fetchone()
            print("4. Trace of the first alert")
            print(f"   metric snapshot : {snap['metric']}/{snap['target']} = {snap['value']:.4f} "
                  f"(window of {snap['window_size']}, ending {snap['window_end'].isoformat()})")
            print(f"   rule            : {a['rule_name']}  ({alert['rule_id']})")
            print(f"   alert           : {alert['alert_id']}  status {alert['status']}, severity {alert['severity']}")
            entries = conn.execute(
                "SELECT entry_id, entry_type::text AS entry_type, payload, prev_hash, entry_hash "
                "FROM audit_log WHERE ref_id IN (%s, %s) OR entry_id = %s ORDER BY entry_id",
                (alert["alert_id"], alert["rule_id"], run_entry["entry_id"])).fetchall()
            print("   audit entries   :")
            for e in entries:
                p = e["payload"]
                what = p.get("event") or p.get("action")
                print(f"     #{e['entry_id']:<5} {e['entry_type']:<12} {what:<9} "
                      f"hash {short(e['entry_hash'])}  prev {short(e['prev_hash'])}")
        else:
            print("4. No alert was raised, so there is nothing to trace "
                  "(try a lower --psi-threshold or --dpd-threshold).")

        check = audit.verify_chain(conn)
        print(f"5. Audit chain: {'intact' if check['ok'] else 'BROKEN at entry ' + str(check['first_bad_entry_id'])}"
              f" ({check['entries']} entries verified)")


if __name__ == "__main__":
    main()