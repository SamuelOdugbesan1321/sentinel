from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, Field


class DecisionRecord(BaseModel):
    """One model decision as sent by a monitored model."""

    model_id: str = Field(min_length=1)
    decided_at: datetime
    features: dict[str, Any]
    prediction_score: float = Field(ge=0.0, le=1.0)
    decision_outcome: int = Field(ge=0, le=1)
    true_label: Optional[int] = Field(default=None, ge=0, le=1)
    protected_attrs: Optional[dict[str, Any]] = None


class IngestResult(BaseModel):
    accepted: int
