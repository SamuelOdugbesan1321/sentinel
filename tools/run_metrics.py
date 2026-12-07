"""Compute rolling PSI / KS / DPD for a model's stored decisions and save them.

Reads the decisions of one model from the database in time order, replays them through
the rolling-window monitors (see app/runner.py) and replaces that model's rows in
metric_snapshots. Prints a summary per metric and target afterwards.

Examples (from the repository root, with the database running):
    python tools/run_metrics.py --list
    python tools/run_metrics.py --model-id german_credit_v1 --baseline 300 --window 200 --step 50
    python tools/run_metrics.py --model-id <fraud model id> --baseline 2000 --window 500 --step 100

Small windows give noisier PSI (see docs/integration-notes.md), so use the defaults
(baseline 2000, window 500) whenever the model has enough decisions.
"""
import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.runner import (  # noqa: E402
    DEFAULT_BASELINE,
    DEFAULT_STEP,
    DEFAULT_WINDOW,
    run_for_model,
)

DEFAULT_URL = os.environ.get(
    "DATABASE_URL", "postgresql://sentinel:sentinel@localhost:5432/sentinel"
)

SUMMARY_SQL = (
    "SELECT metric::text AS metric, target, count(*) AS snapshots, "
    "round(min(value)::numeric, 4) AS lowest, round(max(value)::numeric, 4) AS highest "
    "FROM metric_snapshots WHERE model_id = %s "
    "GROUP BY metric, target ORDER BY metric, target"
)


def list_models(conn):
    """Models in the database with their number of stored decisions."""
    rows = conn.execute(
        "SELECT model_id, count(*) AS decisions FROM decision_records "
        "GROUP BY model_id ORDER BY model_id"
    ).fetchall()
    for row in rows:
        print(f"{row['model_id']:<28}{row['decisions']:>8} decisions")


def main():
    """Command-line entry point: compute and print the metrics for a model."""
    import psycopg
    from psycopg.rows import dict_row

    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--db", default=DEFAULT_URL)
    parser.add_argument("--model-id")
    parser.add_argument("--baseline", type=int, default=DEFAULT_BASELINE,
                        help="number of earliest decisions used as the reference period")
    parser.add_argument("--window", type=int, default=DEFAULT_WINDOW,
                        help="records in each rolling window")
    parser.add_argument("--step", type=int, default=DEFAULT_STEP,
                        help="write one snapshot every this many records")
    parser.add_argument("--list", action="store_true", help="list models and exit")
    args = parser.parse_args()

    with psycopg.connect(args.db, row_factory=dict_row) as conn:
        if args.list or not args.model_id:
            list_models(conn)
            return
        written = run_for_model(conn, args.model_id, args.baseline, args.window,
                                args.step)
        print(f"model {args.model_id}: baseline {args.baseline}, window {args.window}, "
              f"step {args.step} -> {written} snapshot rows written")
        print(f"\n{'metric':<8}{'target':<28}{'snapshots':>10}{'lowest':>10}{'highest':>10}")
        for r in conn.execute(SUMMARY_SQL, (args.model_id,)).fetchall():
            print(f"{r['metric']:<8}{r['target']:<28}{r['snapshots']:>10}"
                  f"{r['lowest']:>10}{r['highest']:>10}")


if __name__ == "__main__":
    main()