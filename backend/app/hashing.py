"""Canonical JSON serialisation and SHA-256 hashing of decision records."""

import hashlib
import json
from datetime import timezone

from .schemas import DecisionRecord


def canonical_json(record: DecisionRecord) -> str:
    """Stable text form of a record: the same content always gives the same text."""
    data = record.model_dump(mode="json")
    data["decided_at"] = record.decided_at.astimezone(timezone.utc).isoformat()
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def compute_record_hash(record: DecisionRecord) -> str:
    """SHA-256 of the canonical text, as 64 lowercase hex characters."""
    return hashlib.sha256(canonical_json(record).encode("utf-8")).hexdigest()
