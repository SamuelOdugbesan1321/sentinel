"""Repeated load tests for Sentinel (Status Update 7).

Each run uses a fresh synthetic model (clearly labelled: random numbers, not real
data) so duplicate skipping cannot distort the timing. Per run it measures:

  ingestion     POST /api/v1/decisions with --records records (NFR-01: 60 s for 10,000)
  metrics run   POST /models/{id}/metrics/run?evaluate=false on those records
  evaluation    POST /models/{id}/evaluate (first call, then a repeat call)
  audit append  --audit-entries entries, one commit each, straight to the database
  rolling PSI   full recomputation vs incremental window (like tools/bench_window.py)

After all runs it prints mean, sample standard deviation, min and max, and the
machine it ran on. The API must be running; the database must be reachable.

Example (from the repository root):
    python tools/load_test.py --runs 10
"""
import argparse
import os
import platform
import random
import statistics
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

import httpx  # noqa: E402
import psycopg  # noqa: E402
from psycopg.rows import dict_row  # noqa: E402

from app import audit  # noqa: E402
from app.drift import psi_numeric  # noqa: E402
from app.window import RollingPsi  # noqa: E402

DEFAULT_URL = os.environ.get(
    "DATABASE_URL", "postgresql://sentinel:sentinel@localhost:5432/sentinel"
)
START = datetime(2025, 1, 1, tzinfo=timezone.utc)
FEATURES = [f"x{i}" for i in range(1, 7)]
TARGET_SECONDS = 60


def make_records(model_id, n, rng):
    """Synthetic decisions: six normal features that drift after 60% of the stream."""
    shift_at = int(n * 0.6)
    records = []
    for i in range(n):
        shift = 1.0 if i >= shift_at else 0.0
        feats = {name: round(rng.gauss(shift if name == "x1" else 0.0, 1.0), 5) for name in FEATURES}
        score = min(max(0.5 + 0.15 * feats["x1"] + rng.gauss(0, 0.1), 0.0), 1.0)
        records.append({
            "model_id": model_id,
            "decided_at": (START + timedelta(minutes=i)).isoformat().replace("+00:00", "Z"),
            "features": feats,
            "prediction_score": round(score, 6),
            "decision_outcome": int(score >= 0.5),
            "true_label": int(rng.random() < 0.3),
            "protected_attrs": {"sex": "A" if rng.random() < 0.5 else "B"},
        })
    return records


def timed(fn):
    """Run fn and return (seconds taken, its result)."""
    start = time.perf_counter()
    out = fn()
    return time.perf_counter() - start, out


def must(r, ok=(200, 201, 202)):
    """Stop with an error message unless the response status is one of the accepted codes."""
    if r.status_code not in ok:
        raise SystemExit(f"request failed: {r.request.method} {r.request.url} -> "
                         f"{r.status_code} {r.text[:300]}")
    return r.json()


def one_run(client, db_url, args, seed):
    """One load-test run: register a temporary model, run and time the operations, return the timings."""
    rng = random.Random(seed)
    model_id = "load_" + uuid.uuid4().hex[:10]
    must(client.post("/api/v1/models", json={
        "model_id": model_id, "display_name": "Load test (synthetic)",
        "model_type": "credit", "version": "1"}))
    records = make_records(model_id, args.records, rng)

    res = {}
    res["ingest_s"], body = timed(lambda: must(client.post("/api/v1/decisions", json=records)))
    if body["accepted"] != args.records:
        raise SystemExit(f"expected {args.records} accepted, got {body}")
    res["metrics_s"], body = timed(lambda: must(client.post(
        f"/api/v1/models/{model_id}/metrics/run", params={"evaluate": "false"})))
    res["snapshots"] = body["snapshots_written"]

    must(client.post(f"/api/v1/models/{model_id}/rules", json={
        "name": "load test: x1 PSI above 0", "metric": "psi", "target": "x1",
        "comparator": "gt", "threshold": 0.0, "persistence": 1,
        "severity": "info", "created_by": "load_test",
        "rationale": "Load test rule: breaches in every window so evaluation is timed."}))
    res["eval_s"], body = timed(lambda: must(client.post(f"/api/v1/models/{model_id}/evaluate")))
    res["alerts"] = body["alerts_created"]
    res["eval_repeat_s"], body = timed(lambda: must(client.post(f"/api/v1/models/{model_id}/evaluate")))
    if body["alerts_created"] != 0:
        raise SystemExit("a repeated evaluation created alerts: not idempotent")

    with psycopg.connect(db_url, row_factory=dict_row) as conn:
        start = time.perf_counter()
        for i in range(args.audit_entries):
            audit.append_entry(conn, "metric", {"load_test": True, "i": i}, model_id=None)
            conn.commit()
        elapsed = time.perf_counter() - start
    res["audit_per_s"] = args.audit_entries / elapsed

    if not args.skip_bench:
        baseline = [rng.gauss(0, 1) for _ in range(2000)]
        half = args.bench_updates // 2
        live = [rng.gauss(0 if i < half else 1.5, 1) for i in range(args.bench_updates)]
        res["bench_full_s"], _ = timed(lambda: [psi_numeric(baseline, live[:i])
                                                for i in range(30, len(live) + 1)])
        rolling = RollingPsi(baseline, 500)

        def incremental():
            for i, v in enumerate(live, start=1):
                rolling.add(v)
                if i >= 30:
                    rolling.result()
        res["bench_inc_s"], _ = timed(incremental)
    return model_id, res


def cleanup(db_url, model_ids):
    """Delete the temporary test models and their rows from the database."""
    with psycopg.connect(db_url) as conn:
        for table in ("alerts", "policy_rules", "metric_snapshots", "decision_records",
                      "ingest_batches", "model_registry"):
            conn.execute(f"DELETE FROM {table} WHERE model_id = ANY(%s)", (model_ids,))
        conn.commit()


def summary(label, values, unit="s", note=""):
    """Print the mean, standard deviation, minimum and maximum of the timings."""
    sd = statistics.stdev(values) if len(values) > 1 else 0.0
    print(f"{label:<34} mean {statistics.mean(values):9.3f} ± {sd:7.3f} {unit}   "
          f"min {min(values):9.3f}   max {max(values):9.3f}   {note}")


def main():
    """Command-line entry point: repeat the load test and print the summary."""
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--api", default="http://localhost:8000")
    ap.add_argument("--database-url", default=DEFAULT_URL)
    ap.add_argument("--runs", type=int, default=10)
    ap.add_argument("--records", type=int, default=10000)
    ap.add_argument("--audit-entries", type=int, default=100)
    ap.add_argument("--bench-updates", type=int, default=5000)
    ap.add_argument("--skip-bench", action="store_true")
    ap.add_argument("--keep", action="store_true", help="keep the load_* test models")
    ap.add_argument("--seed", type=int, default=2026)
    args = ap.parse_args()

    print(f"machine: {platform.platform()}, {platform.processor() or 'unknown CPU'}, "
          f"{os.cpu_count()} logical CPUs, Python {platform.python_version()}")
    print(f"{args.runs} runs, {args.records} records per run, seed {args.seed}\n")

    results, models = [], []
    with httpx.Client(base_url=args.api, timeout=600) as client:
        health = must(client.get("/health"))
        print(f"API health: {health}")
        for run in range(1, args.runs + 1):
            model_id, res = one_run(client, args.database_url, args, args.seed + run)
            models.append(model_id)
            results.append(res)
            print(f"run {run:2d}: ingest {res['ingest_s']:6.2f} s, metrics {res['metrics_s']:6.2f} s, "
                  f"evaluate {res['eval_s']:6.3f} s, audit {res['audit_per_s']:6.1f}/s")

    print("\n=== Summary (mean ± sample standard deviation) ===")
    ing = [r["ingest_s"] for r in results]
    summary(f"Ingest {args.records} records", ing, note=f"NFR-01 target {TARGET_SECONDS} s: "
            + ("PASS in every run" if max(ing) <= TARGET_SECONDS else "FAIL in at least one run"))
    summary("Ingest rate", [args.records / s for s in ing], "rec/s")
    summary("Metrics run", [r["metrics_s"] for r in results],
            note=f"{results[0]['snapshots']} snapshots written")
    summary("Rule evaluation (first)", [r["eval_s"] for r in results],
            note=f"{results[0]['alerts']} alert(s) created")
    summary("Rule evaluation (repeat)", [r["eval_repeat_s"] for r in results], note="no new alerts")
    summary(f"Audit append, 1 commit each", [r["audit_per_s"] for r in results], "entries/s")
    if not args.skip_bench:
        full = [r["bench_full_s"] for r in results]
        inc = [r["bench_inc_s"] for r in results]
        summary(f"PSI full ({args.bench_updates} updates)", full)
        summary(f"PSI incremental ({args.bench_updates} updates)", inc)
        summary("PSI speed-up", [f / i for f, i in zip(full, inc)], "x")

    if args.keep:
        print(f"\nkept {len(models)} test models (load_*)")
    else:
        cleanup(args.database_url, models)
        print(f"\nremoved {len(models)} test models and their records "
              f"(audit entries stay: the log is append-only)")


if __name__ == "__main__":
    main()