"""Metrics runner: replays a model's stored decisions and records rolling metrics.

The decisions of one model are read in time order. The first `baseline_size` of them
are the reference period. The rest are replayed one by one through the rolling
monitors (PSI per numeric feature, KS on the prediction score) and through a
demographic parity check (DPD) per protected attribute. Every `step` records, once
the window is full, the current values become rows for the `metric_snapshots` table.

`compute_snapshots` is pure (no database), so it can be tested on its own;
`run_for_model` adds the database reading and writing around it.
"""
from collections import deque

from .drift import InsufficientData
from .fairness import dpd_from_records
from .window import RollingFeatureMonitor
from .window_ks import RollingKs

DEFAULT_BASELINE = 2000
DEFAULT_WINDOW = 500
DEFAULT_STEP = 100


def numeric_features(rows):
    """Names of features whose values are numbers (missing values ignored)."""
    seen, other = set(), set()
    for row in rows:
        for name, value in (row["features"] or {}).items():
            if value is None:
                continue
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                seen.add(name)
            else:
                other.add(name)
    return sorted(seen - other)


def attribute_names(rows):
    """Sorted names of all protected attributes found in the rows."""
    names = set()
    for row in rows:
        names.update(row["protected_attrs"] or {})
    return sorted(names)


def compute_snapshots(rows, baseline_size=DEFAULT_BASELINE, window_size=DEFAULT_WINDOW,
                      step=DEFAULT_STEP):
    """Replay `rows` (ordered by decided_at) and return a list of snapshot dicts with
    the keys metric, target, window_start, window_end, window_size, value, p_value.

    Only full windows are reported, because small windows inflate PSI (see
    docs/integration-notes.md).
    """
    if step < 1:
        raise ValueError("step must be at least 1")
    if len(rows) < baseline_size + window_size:
        raise ValueError(
            f"need at least baseline_size + window_size = "
            f"{baseline_size + window_size} decisions, found {len(rows)}"
        )
    baseline, stream = rows[:baseline_size], rows[baseline_size:]
    features = numeric_features(baseline)
    attributes = attribute_names(rows)

    psi = RollingFeatureMonitor([r["features"] for r in baseline], features, window_size)
    ks = RollingKs([r["prediction_score"] for r in baseline], window_size)
    window = deque(maxlen=window_size)  # the same last-N records, for fairness

    snapshots = []
    for count, row in enumerate(stream, start=1):
        psi.add_record(row["features"] or {})
        ks.add(row["prediction_score"])
        window.append(row)
        if count < window_size or count % step != 0:
            continue
        common = {
            "window_start": window[0]["decided_at"],
            "window_end": window[-1]["decided_at"],
            "window_size": len(window),
        }
        for name, result in psi.results().items():
            if result is not None:
                snapshots.append({**common, "metric": "psi", "target": name,
                                  "value": result.psi, "p_value": None})
        try:
            result = ks.result()
            snapshots.append({**common, "metric": "ks", "target": "prediction_score",
                              "value": result.statistic, "p_value": result.p_value})
        except InsufficientData:
            pass
        for name in attributes:
            try:
                result = dpd_from_records(list(window), name)
            except InsufficientData:
                continue
            snapshots.append({**common, "metric": "dpd", "target": name,
                              "value": result.dpd, "p_value": None})
    return snapshots


def load_rows(conn, model_id):
    """Load a model's stored decisions, oldest first."""
    return conn.execute(
        "SELECT decided_at, features, prediction_score, decision_outcome, "
        "protected_attrs FROM decision_records WHERE model_id = %s "
        "ORDER BY decided_at, decision_id",
        (model_id,),
    ).fetchall()


def run_for_model(conn, model_id, baseline_size=DEFAULT_BASELINE,
                  window_size=DEFAULT_WINDOW, step=DEFAULT_STEP):
    """Recompute a model's snapshots and replace the stored ones. Returns the number
    of rows written. `conn` must use dict_row (as app.db.get_conn does)."""
    rows = load_rows(conn, model_id)
    snapshots = compute_snapshots(rows, baseline_size, window_size, step)
    with conn.transaction():
        conn.execute("DELETE FROM metric_snapshots WHERE model_id = %s", (model_id,))
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO metric_snapshots (model_id, metric, target, window_start, "
                "window_end, window_size, value, p_value) "
                "VALUES (%s, %s::metric_kind, %s, %s, %s, %s, %s, %s)",
                [(model_id, s["metric"], s["target"], s["window_start"],
                  s["window_end"], s["window_size"], s["value"], s["p_value"])
                 for s in snapshots],
            )
    return len(snapshots)