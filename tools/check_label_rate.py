"""Print the share of true fraud labels in consecutive blocks of a model's decisions.

Used to check whether a jump in PSI coincides with a change in the class mix of the
stored sample (see docs/integration-notes.md). Usage:
    python tools/check_label_rate.py --model-id fraud_creditcard_v1 --block 500
"""
import argparse
import os

import psycopg
from psycopg.rows import dict_row

DEFAULT_URL = os.environ.get(
    "DATABASE_URL", "postgresql://sentinel:sentinel@localhost:5432/sentinel"
)

SQL = (
    "SELECT blk, count(*) AS n, sum(true_label) AS frauds, "
    "min(decided_at) AS first_at, max(decided_at) AS last_at FROM ("
    "SELECT decided_at, true_label, "
    "(row_number() OVER (ORDER BY decided_at, decision_id) - 1) / %s AS blk "
    "FROM decision_records WHERE model_id = %s) t GROUP BY blk ORDER BY blk"
)


def main():
    """Command-line entry point: parse the arguments and run the label-rate check."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--db", default=DEFAULT_URL)
    parser.add_argument("--model-id", required=True)
    parser.add_argument("--block", type=int, default=500)
    args = parser.parse_args()
    with psycopg.connect(args.db, row_factory=dict_row) as conn:
        rows = conn.execute(SQL, (args.block, args.model_id)).fetchall()
    print(f"{'block':>5}{'records':>9}{'frauds':>8}{'fraud %':>9}  first record at")
    for r in rows:
        frauds = r["frauds"] or 0
        print(f"{r['blk']:>5}{r['n']:>9}{frauds:>8}{100 * frauds / r['n']:>9.1f}  "
              f"{r['first_at']:%Y-%m-%d %H:%M}")


if __name__ == "__main__":
    main()