"""Pydantic request and response models for model registration, ingestion and upload."""

import math
from datetime import datetime
from typing import Any, Literal, Optional
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, Field, field_validator


class DecisionRecord(BaseModel):
    """One model decision as sent by a monitored model."""

    model_id: str = Field(min_length=1)
    decided_at: AwareDatetime  # timezone is required so the stored instant is unambiguous
    features: dict[str, Any]
    prediction_score: float = Field(ge=0.0, le=1.0)
    decision_outcome: int = Field(ge=0, le=1)
    true_label: Optional[int] = Field(default=None, ge=0, le=1)
    protected_attrs: Optional[dict[str, Any]] = None

    @field_validator("features", "protected_attrs")
    @classmethod
    def reject_non_finite_numbers(cls, value):
        # NaN and Infinity are not valid JSON, so PostgreSQL JSONB would reject them.
        # Only top-level values are checked.
        if value is not None:
            for key, item in value.items():
                if isinstance(item, float) and not math.isfinite(item):
                    raise ValueError(f"'{key}' must be a finite number")
        return value


# Response of the ingestion endpoint.
class IngestResult(BaseModel):
    batch_id: UUID
    accepted: int
    duplicates: int = 0  # records skipped because the same record was already stored


class ModelCreate(BaseModel):
    """A model to monitor. It must be registered before its decisions are accepted."""

    model_id: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_.-]+$")
    display_name: str = Field(min_length=1)
    model_type: Literal["credit", "fraud"]
    version: str = Field(default="1", min_length=1)


# A registered model as returned by the API.
class ModelOut(ModelCreate):
    created_at: datetime


# One rejected row of an upload and the reason.
class RowError(BaseModel):
    row: int  # CSV: line number (the header is row 1); JSON: position in the list, from 1
    error: str


# Response of the upload endpoint.
class UploadResult(BaseModel):
    batch_id: UUID
    accepted: int
    rejected: int
    duplicates: int = 0
    errors: list[RowError] = []  # the first rejected rows only; `rejected` is the full count
