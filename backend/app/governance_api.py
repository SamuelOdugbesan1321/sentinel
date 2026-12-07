"""Policy-rule, alert and audit endpoints (Status Update 6).

Rules can be created, listed, changed and (soft) deleted; a model's stored
metric snapshots can be evaluated against its rules; alerts can be listed and
acknowledged or resolved; and the hash-chained audit log can be read and
verified. Every state change writes an audit entry (see alerting.py).
"""
import uuid
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from . import alerting, audit
from .db import get_conn
from .metrics_api import _require_model
from .rules import Comparator, Metric, PolicyRule, Severity

router = APIRouter(prefix="/api/v1", tags=["governance"])


class RuleIn(BaseModel):
    """Rule fields sent by the client; the model id comes from the URL."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1)
    metric: Metric
    target: str = Field(min_length=1)
    comparator: Comparator
    threshold: float = Field(ge=0)
    persistence: int = Field(default=1, ge=1)
    severity: Severity
    enabled: bool = True
    created_by: str = Field(min_length=1)
    rationale: str = Field(min_length=10)


class RulePatch(BaseModel):
    """Only these fields may change; metric, target and model are the rule's identity."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: Optional[str] = Field(default=None, min_length=1)
    comparator: Optional[Comparator] = None
    threshold: Optional[float] = Field(default=None, ge=0)
    persistence: Optional[int] = Field(default=None, ge=1)
    severity: Optional[Severity] = None
    enabled: Optional[bool] = None
    rationale: Optional[str] = Field(default=None, min_length=10)


# Request body to acknowledge or resolve an alert; `by` names the reviewer.
class AlertStatusIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["acknowledged", "resolved"]
    by: str = Field(min_length=1)


def _invalid(exc: ValidationError) -> HTTPException:
    """Turn a Pydantic ValidationError into an HTTP 422 error."""
    return HTTPException(
        status_code=422, detail=exc.errors(include_url=False, include_context=False)
    )


# Route: create a policy rule for a model.
@router.post("/models/{model_id}/rules", status_code=201)
def create_rule(model_id: str, body: RuleIn, conn=Depends(get_conn)):
    _require_model(conn, model_id)
    try:
        rule = PolicyRule(model_id=model_id, **body.model_dump())
    except ValidationError as exc:
        raise _invalid(exc)
    row = alerting.create_rule(conn, rule)
    conn.commit()
    return row


# Route: list a model's rules.
@router.get("/models/{model_id}/rules")
def list_rules(model_id: str, conn=Depends(get_conn)):
    _require_model(conn, model_id)
    return alerting.list_rules(conn, model_id)


# Route: change fields of a rule (at least one field is required).
@router.patch("/rules/{rule_id}")
def patch_rule(rule_id: uuid.UUID, body: RulePatch, conn=Depends(get_conn)):
    changes = body.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(status_code=422, detail="no changes given")
    try:
        row = alerting.update_rule(conn, rule_id, changes)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValidationError as exc:
        raise _invalid(exc)
    conn.commit()
    return row


# Route: delete a rule.
@router.delete("/rules/{rule_id}")
def delete_rule(rule_id: uuid.UUID, conn=Depends(get_conn)):
    try:
        alerting.delete_rule(conn, rule_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    conn.commit()
    return {"rule_id": str(rule_id), "deleted": True}


@router.post("/models/{model_id}/evaluate")
def evaluate(model_id: str, conn=Depends(get_conn)):
    """Check the model's enabled rules against its stored metric snapshots."""
    _require_model(conn, model_id)
    result = alerting.evaluate_model(conn, model_id)
    conn.commit()
    return result


# Route: list a model's alerts, optionally filtered by status.
@router.get("/models/{model_id}/alerts")
def list_alerts(
    model_id: str,
    status: Optional[Literal["open", "acknowledged", "resolved"]] = None,
    limit: int = Query(100, ge=1, le=1000),
    conn=Depends(get_conn),
):
    _require_model(conn, model_id)
    return alerting.list_alerts(conn, model_id, status, limit)


# Route: acknowledge or resolve an alert.
@router.patch("/alerts/{alert_id}")
def patch_alert(alert_id: uuid.UUID, body: AlertStatusIn, conn=Depends(get_conn)):
    try:
        result = alerting.set_alert_status(conn, alert_id, body.status, body.by)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    conn.commit()
    return result


@router.get("/models/{model_id}/audit")
def list_audit(
    model_id: str,
    entry_type: Optional[Literal["decision", "metric", "alert", "rule_change"]] = None,
    limit: int = Query(100, ge=1, le=1000),
    conn=Depends(get_conn),
):
    """Audit entries of one model, newest first. Audit rows outlive the model
    registry, so an unknown model id simply returns an empty list."""
    sql = (
        "SELECT entry_id, logged_at, model_id, entry_type::text AS entry_type, "
        "ref_id, payload, prev_hash, entry_hash FROM audit_log WHERE model_id = %s"
    )
    params = [model_id]
    if entry_type is not None:
        sql += " AND entry_type = %s::audit_entry_kind"
        params.append(entry_type)
    sql += " ORDER BY entry_id DESC LIMIT %s"
    params.append(limit)
    return conn.execute(sql, params).fetchall()


@router.get("/audit/verify")
def verify_audit(conn=Depends(get_conn)):
    """Recompute the whole hash chain and report whether it is intact."""
    return audit.verify_chain(conn)