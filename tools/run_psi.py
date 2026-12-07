"""Run PSI on the decisions stored in the database (static historical data).

The stored decisions are split by time: the first --baseline-size decisions are the
baseline window, the rest are the comparison window. PSI is computed for the model
score and for every feature.

German Credit has no real drift over time, so the first table is expected to show
small PSI values (stable). To show that PSI does detect a change, a second table
repeats the comparison after multiplying credit_amount and duration_months in the
comparison window by --shift-factor (a simulated shift, clearly labelled).
"""
import argparse
import os
import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.drift import InsufficientData, interpret, psi_categorical, psi_numeric  # noqa: E402

DEFAULT_URL = os.environ.get(
    "DATABASE_URL", "postgresql://sentinel:sentinel@localhost:5432/sentinel"
)
SHIFTED_FEATURES = ("credit_amount", "duration_months")


def load_rows(url, model_id):
    """Load a model's stored decisions from the database."""
    import psycopg
    from psycopg.rows import dict_row

    with psycopg.connect(url, row_factory=dict_row) as conn:
        return conn.execute(
            "SELECT decided_at, features, prediction_score FROM decision_records "
            "WHERE model_id = %s ORDER BY decided_at",
            (model_id,),
        ).fetchall()


def column_values(rows, name):
    """Values of one feature (or the prediction score) from every row."""
    if name == "prediction_score":
        return [float(r["prediction_score"]) for r in rows]
    return [r["features"].get(name) for r in rows]


def _is_numeric(values):
    """True if every non-missing value is a number (booleans excluded)."""
    return all(
        isinstance(v, (int, float, Decimal)) and not isinstance(v, bool)
        for v in values if v is not None
    )


def analyse(baseline_rows, comparison_rows):
    """Return a list of (name, kind, PsiResult or None, note), biggest PSI first."""
    names = ["prediction_score"] + sorted(baseline_rows[0]["features"])
    results = []
    for name in names:
        base = column_values(baseline_rows, name)
        comp = column_values(comparison_rows, name)
        numeric = _is_numeric(base) and _is_numeric(comp)
        kind = "numeric" if numeric else "categorical"
        try:
            fn = psi_numeric if numeric else psi_categorical
            results.append((name, kind, fn(base, comp), ""))
        except InsufficientData as exc:
            results.append((name, kind, None, str(exc)))
    results.sort(key=lambda r: -1 if r[2] is None else -r[2].psi)
    return results


def shifted(rows, factor):
    """Copy of the rows with the features shifted by `factor`, to show PSI reacting to drift."""
    out = []
    for r in rows:
        features = dict(r["features"])
        for name in SHIFTED_FEATURES:
            if features.get(name) is not None:
                features[name] = features[name] * factor
        out.append({**r, "features": features})
    return out


def print_table(title, results):
    """Print the PSI results as a table."""
    print(f"\n{title}")
    print(f"{'feature':<26}{'type':<13}{'PSI':>8}  {'level':<12}{'bins':>5}{'missing':>9}  note")
    for name, kind, res, note in results:
        if res is None:
            print(f"{name:<26}{kind:<13}{'-':>8}  {'-':<12}{'-':>5}{'-':>9}  {note}")
            continue
        missing = max(res.missing_baseline, res.missing_comparison)
        flag = "" if res.status == "ok" else res.status
        print(f"{name:<26}{kind:<13}{res.psi:>8.4f}  {interpret(res.psi):<12}"
              f"{res.n_bins:>5}{missing:>8.1%}  {flag}")
    levels = [interpret(r[2].psi) for r in results if r[2] is not None]
    print(f"summary: {levels.count('stable')} stable, {levels.count('moderate')} moderate, "
          f"{levels.count('significant')} significant")


def main():
    """Command-line entry point: compute and print PSI for a model."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--db", default=DEFAULT_URL)
    parser.add_argument("--model-id", default="german_credit_v1")
    parser.add_argument("--baseline-size", type=int, default=500)
    parser.add_argument("--shift-factor", type=float, default=1.5)
    args = parser.parse_args()

    rows = load_rows(args.db, args.model_id)
    if len(rows) <= args.baseline_size:
        raise SystemExit(f"need more than {args.baseline_size} rows, found {len(rows)}")
    baseline, comparison = rows[:args.baseline_size], rows[args.baseline_size:]
    print(f"model {args.model_id}: {len(rows)} decisions, "
          f"{rows[0]['decided_at']:%Y-%m-%d} to {rows[-1]['decided_at']:%Y-%m-%d}")
    print(f"baseline window: first {len(baseline)}; comparison window: last {len(comparison)}")

    print_table("A) Real split of the stored data", analyse(baseline, comparison))
    print_table(
        f"B) Simulated shift: {', '.join(SHIFTED_FEATURES)} x {args.shift_factor} "
        "in the comparison window",
        analyse(baseline, shifted(comparison, args.shift_factor)),
    )


if __name__ == "__main__":
    main()
