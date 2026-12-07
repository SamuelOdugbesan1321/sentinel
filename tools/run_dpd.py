"""Run demographic parity difference (DPD) on the decisions stored in the database.

For every protected attribute found in the stored decisions (German Credit has `sex`
and `age_group`), prints the rate of decision_outcome = 1 per group and the DPD
(highest group rate minus lowest). For the German Credit stand-in model outcome 1 is
an approval.

This is the first fairness metric only: no thresholds or alerts yet, and the decisions
come from a stand-in model, so the numbers show that the metric works on stored data,
not how fair a real credit model is.
"""
import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.drift import InsufficientData  # noqa: E402
from app.fairness import MIN_GROUP_SIZE, dpd_from_records  # noqa: E402

DEFAULT_URL = os.environ.get(
    "DATABASE_URL", "postgresql://sentinel:sentinel@localhost:5432/sentinel"
)


def load_rows(url, model_id):
    """Load a model's stored decisions from the database."""
    import psycopg
    from psycopg.rows import dict_row

    with psycopg.connect(url, row_factory=dict_row) as conn:
        return conn.execute(
            "SELECT decision_outcome, protected_attrs FROM decision_records "
            "WHERE model_id = %s",
            (model_id,),
        ).fetchall()


def attributes_in(rows):
    """Sorted names of the protected attributes present in the rows."""
    names = set()
    for row in rows:
        names.update(row["protected_attrs"] or {})
    return sorted(names)


def analyse(rows, min_group_size=MIN_GROUP_SIZE):
    """[(attribute, DpdResult or None, note)] for every stored protected attribute."""
    out = []
    for name in attributes_in(rows):
        try:
            out.append((name, dpd_from_records(rows, name, min_group_size), ""))
        except InsufficientData as exc:
            out.append((name, None, str(exc)))
    return out


def print_report(results):
    """Print the DPD result of each attribute."""
    for name, res, note in results:
        print(f"\nattribute: {name}")
        if res is None:
            print(f"  not computed: {note}")
            continue
        print(f"  {'group':<12}{'records':>8}{'rate of outcome 1':>20}")
        for group, size in res.sizes.items():
            rate = f"{res.rates[group]:.4f}" if group in res.rates else "(too few)"
            print(f"  {str(group):<12}{size:>8}{rate:>20}")
        print(f"  DPD = {res.rates[res.highest]:.4f} ({res.highest}) - "
              f"{res.rates[res.lowest]:.4f} ({res.lowest}) = {res.dpd:.4f}")
        if res.small_groups:
            print(f"  left out (fewer than the minimum group size): "
                  f"{', '.join(map(str, res.small_groups))}")
        if res.n_missing:
            print(f"  records without this attribute or outcome: {res.n_missing}")


def main():
    """Command-line entry point: compute and print DPD for a model."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--db", default=DEFAULT_URL)
    parser.add_argument("--model-id", default="german_credit_v1")
    parser.add_argument("--min-group-size", type=int, default=MIN_GROUP_SIZE)
    args = parser.parse_args()

    rows = load_rows(args.db, args.model_id)
    print(f"model {args.model_id}: {len(rows)} decisions")
    results = analyse(rows, args.min_group_size)
    if not results:
        print("no protected attributes are stored for this model, nothing to compare")
        return
    print_report(results)


if __name__ == "__main__":
    main()
