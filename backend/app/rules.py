"""Policy rule model: the metrics, comparators and severities a rule can use, and validation of its fields."""

from enum import Enum
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator


# Metrics a rule can watch.
class Metric(str, Enum):
    psi = "psi"
    ks = "ks"
    dpd = "dpd"
    eod = "eod"


# How a metric value is compared with the threshold: gt, gte, lt, lte.
class Comparator(str, Enum):
    gt = "gt"
    gte = "gte"
    lt = "lt"
    lte = "lte"


# How serious a breach of the rule is.
class Severity(str, Enum):
    info = "info"
    warning = "warning"
    critical = "critical"


# A policy rule: what to watch, the limit, how many windows in a row, and why.
class PolicyRule(BaseModel):
    model_config = ConfigDict(extra="forbid", protected_namespaces=())

    name: str = Field(min_length=1)
    model_id: str = Field(min_length=1)
    metric: Metric
    target: str = Field(min_length=1)
    comparator: Comparator
    threshold: float = Field(ge=0)
    persistence: int = Field(default=1, ge=1)
    severity: Severity
    enabled: bool = True
    created_by: str = Field(min_length=1)
    rationale: Optional[str] = Field(default=None, min_length=10)

    @model_validator(mode="after")
    def check_threshold_range(self):
        # ks, dpd and eod are bounded by 1; psi has no upper bound.
        if self.metric != Metric.psi and self.threshold > 1:
            raise ValueError("threshold must be <= 1 for ks, dpd and eod")
        return self
