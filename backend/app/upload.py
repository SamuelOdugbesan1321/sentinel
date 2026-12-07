"""Turn an uploaded CSV or JSON file into DecisionRecord objects.

Rows that fail validation are collected with their row number instead of stopping
the whole upload, so one bad row does not throw away thousands of good ones.
Problems with the file as a whole (not valid JSON, missing required columns, no
rows at all) raise UploadError.

CSV layout: the first row is the header.
  decided_at, prediction_score, decision_outcome   required
  true_label                                       optional
  attr_<name>                                      stored in protected_attrs as <name>
  every other column                               stored in features
Empty cells become null. Cells that look like numbers become numbers.

JSON layout: a list of records in the same shape as POST /api/v1/decisions
(model_id may be left out), or an object {"records": [...]}.
"""
import csv
import io
import json
from dataclasses import dataclass, field

from pydantic import ValidationError

from .schemas import DecisionRecord

MAX_UPLOAD_BYTES = 50 * 1024 * 1024
MAX_ERRORS_REPORTED = 50
REQUIRED_COLUMNS = ("decided_at", "prediction_score", "decision_outcome")
PROTECTED_PREFIX = "attr_"


class UploadError(Exception):
    """The file as a whole cannot be used."""


@dataclass
class ParseResult:
    """Records accepted and rows rejected while parsing an upload, with the first few errors."""
    records: list = field(default_factory=list)
    rejected: int = 0
    errors: list = field(default_factory=list)  # [{"row": int, "error": str}], capped

    def reject(self, row, message):
        """Count a rejected row and keep its message until MAX_ERRORS_REPORTED is reached."""
        self.rejected += 1
        if len(self.errors) < MAX_ERRORS_REPORTED:
            self.errors.append({"row": row, "error": message})


def _describe(exc):
    """Join the messages of a Pydantic error into one line."""
    return "; ".join(
        f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()
    )


def _convert(cell):
    """CSV text -> None, int, float or str."""
    text = cell.strip()
    if text == "":
        return None
    if "_" in text:  # Python would read 1_000 as a number; keep it as text
        return text
    try:
        return int(text)
    except ValueError:
        pass
    try:
        return float(text)
    except ValueError:
        return text


def parse_csv(content, model_id):
    """Parse an uploaded CSV file into decision records; invalid rows are rejected and counted."""
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise UploadError("the file is not valid UTF-8 text")
    reader = csv.DictReader(io.StringIO(text, newline=""))
    header = [h.strip() for h in (reader.fieldnames or [])]
    if not header:
        raise UploadError("the file is empty")
    missing = [c for c in REQUIRED_COLUMNS if c not in header]
    if missing:
        raise UploadError("missing required column(s): " + ", ".join(missing))

    result = ParseResult()
    seen_rows = 0
    for row_number, row in enumerate(reader, start=2):
        seen_rows += 1
        if None in row:
            result.reject(row_number, "row has more cells than the header")
            continue
        if any(v is None for v in row.values()):
            result.reject(row_number, "row has fewer cells than the header")
            continue

        data = {"model_id": model_id}
        features, attrs = {}, {}
        problem = None
        for raw_key, cell in row.items():
            key = raw_key.strip()
            if not key:
                continue
            if key == "model_id":
                if cell.strip() != model_id:
                    problem = f"model_id '{cell.strip()}' does not match the upload model '{model_id}'"
            elif key == "decided_at":
                data["decided_at"] = cell.strip()
            elif key in ("prediction_score", "decision_outcome", "true_label"):
                data[key] = _convert(cell)
            elif key.startswith(PROTECTED_PREFIX) and len(key) > len(PROTECTED_PREFIX):
                attrs[key[len(PROTECTED_PREFIX):]] = _convert(cell)
            else:
                features[key] = _convert(cell)
        if problem:
            result.reject(row_number, problem)
            continue
        data["features"] = features
        if attrs:
            data["protected_attrs"] = attrs
        try:
            result.records.append(DecisionRecord.model_validate(data))
        except ValidationError as exc:
            result.reject(row_number, _describe(exc))

    if seen_rows == 0:
        raise UploadError("the file has a header but no data rows")
    return result


def parse_json(content, model_id):
    """Parse an uploaded JSON file into decision records; invalid rows are rejected and counted."""
    try:
        data = json.loads(content.decode("utf-8-sig"))
    except UnicodeDecodeError:
        raise UploadError("the file is not valid UTF-8 text")
    except json.JSONDecodeError as exc:
        raise UploadError(f"the file is not valid JSON: {exc}")
    if isinstance(data, dict) and isinstance(data.get("records"), list):
        data = data["records"]
    if not isinstance(data, list):
        raise UploadError('JSON must be a list of records or an object with a "records" list')
    if not data:
        raise UploadError("the file contains no records")

    result = ParseResult()
    for position, item in enumerate(data, start=1):
        if not isinstance(item, dict):
            result.reject(position, "record must be a JSON object")
            continue
        item = dict(item)
        given = item.setdefault("model_id", model_id)
        if given != model_id:
            result.reject(position, f"model_id '{given}' does not match the upload model '{model_id}'")
            continue
        try:
            result.records.append(DecisionRecord.model_validate(item))
        except ValidationError as exc:
            result.reject(position, _describe(exc))
    return result
