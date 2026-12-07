"""Read-only diagnostic: why do many fraud-model features show a high PSI?

Uses the same PSI code as the dashboard (app.drift.psi_numeric). It does not change
the database. Facts only: the script prints numbers, it does not decide the cause.
"""
import argparse
import datetime
import random
import statistics
import sys
from collections import Counter
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from app.db import get_conn  # noqa: E402
from app.drift import InsufficientData, psi_numeric  # noqa: E402
from app.runner import numeric_features  # noqa: E402

THRESHOLD = 0.25


def fetch(model_id):
    """Load decision time, features and true label of a model's stored decisions."""
    sql = ("SELECT decided_at, features, true_label FROM decision_records "
           "WHERE model_id = %s ORDER BY decided_at, decision_id")
    handle = contextmanager(get_conn)()
    if hasattr(handle, "execute"):
        return handle.execute(sql, (model_id,)).fetchall()
    with handle as conn:
        return conn.execute(sql, (model_id,)).fetchall()


def hour_utc(row):
    """Hour of day (UTC) of a row's decision time."""
    return row["decided_at"].astimezone(datetime.timezone.utc).hour


def psi_map(base, comp, features):
    """PSI of each feature between two sets of rows (None where there is too little data)."""
    out = {}
    for f in features:
        try:
            out[f] = psi_numeric([r["features"].get(f) for r in base],
                                 [r["features"].get(f) for r in comp]).psi
        except InsufficientData:
            out[f] = None
    return out


def count_high(psis):
    """Number of features whose PSI is at or above THRESHOLD."""
    vals = [v for v in psis.values() if v is not None]
    return sum(v >= THRESHOLD for v in vals) if vals else None


def summary(psis):
    """One-line summary of a set of PSI values."""
    vals = [v for v in psis.values() if v is not None]
    if not vals:
        return "n/a (too few rows)"
    high = sum(v >= THRESHOLD for v in vals)
    return f"{high} of {len(vals)} features >= {THRESHOLD}, median PSI {statistics.median(vals):.3f}"


def fmt(v):
    """Format a PSI value to three decimals ('n/a' if None)."""
    return "n/a" if v is None else f"{v:.3f}"


def table(headers, rows):
    """Markdown table lines from headers and rows."""
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    lines += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return lines


def main():
    """Command-line entry point: run the diagnostic and print the report."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="fraud_creditcard_v1")
    ap.add_argument("--baseline", type=int, default=2000)
    ap.add_argument("--window", type=int, default=500)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--md", help="write the results as Markdown to this path")
    a = ap.parse_args()

    rows = fetch(a.model)
    base, rest = rows[:a.baseline], rows[a.baseline:]
    features = numeric_features(base)
    base0 = [r for r in base if r["true_label"] == 0]
    out = []

    def say(s=""):
        """Print a line and keep it for the report."""
        print(s)
        out.append(s)

    say(f"# Fraud PSI diagnostic ({a.model})")
    say("")
    say(f"Run on {datetime.date.today().isoformat()} with tools/fraud_psi_diagnostic.py "
        f"(read-only, same PSI code as the dashboard). Baseline = first {a.baseline} rows "
        f"by time, windows = {a.window} rows, threshold {THRESHOLD}.")
    say("")
    say("## Setup")
    say(f"- rows: {len(rows)}, numeric features: {len(features)}")
    say(f"- baseline period: {base[0]['decided_at']:%Y-%m-%d %H:%M} to "
        f"{base[-1]['decided_at']:%Y-%m-%d %H:%M} UTC")
    say(f"- rest period: {rest[0]['decided_at']:%Y-%m-%d %H:%M} to "
        f"{rest[-1]['decided_at']:%Y-%m-%d %H:%M} UTC")
    hours_counts = Counter(hour_utc(r) for r in base)
    hours = {h for h, c in hours_counts.items() if c >= 0.01 * len(base)}
    say(f"- clock hours (UTC) that hold at least 1% of the baseline rows: {sorted(hours)}")
    say(f"- true labels in baseline: {dict(Counter(r['true_label'] for r in base))}; "
        f"in the rest: {dict(Counter(r['true_label'] for r in rest))}")
    say("")

    whole = psi_map(base, rest, features)
    say("## Baseline against everything after it")
    say(f"- {summary(whole)}")
    say("")

    say("## Window by window (as on the dashboard, non-overlapping)")
    win_rows = []
    for i in range(0, len(rest) - a.window + 1, a.window):
        comp = rest[i:i + a.window]
        share = sum(hour_utc(r) in hours for r in comp) / len(comp)
        c = count_high(psi_map(base, comp, features))
        c0 = count_high(psi_map(base0, [r for r in comp if r["true_label"] == 0], features))
        fr = sum(r["true_label"] == 1 for r in comp) / len(comp)
        win_rows.append((f"{comp[-1]['decided_at']:%m-%d %H:%M}", f"{share:.0%}", f"{fr:.1%}", c, c0))
    out.extend(table(["window end (UTC)", "rows in baseline hours", "fraud share", f"features >= {THRESHOLD}", "same, label 0 only"], win_rows))
    print("\n".join(out[-len(win_rows) - 2:]))
    say("")

    matched = [r for r in rest if hour_utc(r) in hours]
    other = [r for r in rest if hour_utc(r) not in hours]
    m_psi = psi_map(base, matched, features)
    o_psi = psi_map(base, other, features)
    say("## Clock-matched comparison")
    say(f"- rest rows in the baseline's clock hours ({len(matched)} rows): {summary(m_psi)}")
    say(f"- rest rows in other clock hours ({len(other)} rows): {summary(o_psi)}")
    say("")

    half = len(base) // 2
    say("## Controls")
    say(f"- inside the baseline, first half against second half: "
        f"{summary(psi_map(base[:half], base[half:], features))}")
    rng = random.Random(a.seed)
    idx = rng.sample(range(len(rows)), a.baseline + a.window)
    rb = [rows[i] for i in idx[:a.baseline]]
    rc = [rows[i] for i in idx[a.baseline:]]
    r_psi = psi_map(rb, rc, features)
    say(f"- random {a.baseline} rows against another random {a.window} rows from the whole "
        f"period (seed {a.seed}): {summary(r_psi)}")
    say("")

    say("## Per feature (PSI)")
    order = sorted(features, key=lambda f: -(whole[f] or 0))
    out.extend(table(["feature", "whole rest", "baseline hours", "other hours", "random control"],
                     [(f, fmt(whole[f]), fmt(m_psi[f]), fmt(o_psi[f]), fmt(r_psi[f])) for f in order]))
    say("")
    say("How to read this: if the random control is near zero while the whole-rest and "
        "other-hours numbers are high, the PSI follows the clock time of the baseline rows. "
        "It does not show that the model or the data pipeline is faulty.")

    if a.md:
        Path(a.md).write_text("\n".join(out) + "\n", encoding="utf-8")
        print(f"wrote {a.md}")


if __name__ == "__main__":
    main()