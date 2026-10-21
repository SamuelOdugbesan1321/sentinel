"""Read and run endpoints for the stored drift and fairness metrics.

These are the endpoints the dashboard uses: list the registered models, list which
metric/target series a model has, return one series as time-ordered points, and
(re)compute a model's snapshots with the rolling-window runner.
"""
from fastapi import APIRouter, Depends, HTTPException, Query

from . import runner
from .db import get_conn

router = APIRouter(prefix="/api/v1", tags=["metrics"])


def _require_model(conn, model_id):
    row = conn.execute(
        "SELECT model_id FROM model_registry WHERE model_id = %s", (model_id,)
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail=f"model '{model_id}' is not registered")


@router.get("/models")
def list_models(conn=Depends(get_conn)):
    """Registered models with their decision and metric-snapshot counts."""
    return conn.execute(
        "SELECT m.model_id, m.display_name, "
        "(SELECT count(*) FROM decision_records d WHERE d.model_id = m.model_id) "
        "AS decisions, "
        "(SELECT count(*) FROM metric_snapshots s WHERE s.model_id = m.model_id) "
        "AS snapshots "
        "FROM model_registry m ORDER BY m.model_id"
    ).fetchall()


@router.get("/models/{model_id}/metrics/targets")
def list_targets(model_id: str, conn=Depends(get_conn)):
    """One row per stored metric/target series: how many snapshots, the latest value
    and the highest value seen."""
    _require_model(conn, model_id)
    return conn.execute(
        "SELECT metric::text AS metric, target, count(*) AS snapshots, "
        "(array_agg(value ORDER BY window_end DESC))[1] AS latest, "
        "max(value) AS highest, max(window_end) AS latest_at "
        "FROM metric_snapshots WHERE model_id = %s "
        "GROUP BY metric, target ORDER BY metric, target",
        (model_id,),
    ).fetchall()


@router.get("/models/{model_id}/metrics")
def metric_series(
    model_id: str,
    metric: str = Query(pattern="^(psi|ks|dpd|eod)$"),
    target: str = Query(min_length=1),
    limit: int = Query(1000, ge=1, le=5000),
    conn=Depends(get_conn),
):
    """The most recent `limit` snapshots of one series, oldest first."""
    _require_model(conn, model_id)
    rows = conn.execute(
        "SELECT window_start, window_end, window_size, value, p_value "
        "FROM metric_snapshots "
        "WHERE model_id = %s AND metric = %s::metric_kind AND target = %s "
        "ORDER BY window_end DESC LIMIT %s",
        (model_id, metric, target, limit),
    ).fetchall()
    return {
        "model_id": model_id,
        "metric": metric,
        "target": target,
        "points": list(reversed(rows)),
    }


@router.post("/models/{model_id}/metrics/run")
def run_metrics(
    model_id: str,
    baseline: int = Query(runner.DEFAULT_BASELINE, ge=30),
    window: int = Query(runner.DEFAULT_WINDOW, ge=30),
    step: int = Query(runner.DEFAULT_STEP, ge=1),
    conn=Depends(get_conn),
):
    """Replay the model's stored decisions and replace its metric snapshots."""
    _require_model(conn, model_id)
    try:
        written = runner.run_for_model(conn, model_id, baseline, window, step)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    conn.commit()
    return {
        "model_id": model_id,
        "snapshots_written": written,
        "baseline": baseline,
        "window": window,
        "step": step,
    }