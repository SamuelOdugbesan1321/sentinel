"""FastAPI application entry point: health check, model registration and decision ingestion.

The metrics and governance routes are defined in metrics_api.py and governance_api.py.
"""

from fastapi import Depends, FastAPI, HTTPException, UploadFile

from . import governance_api, metrics_api, store
from .db import get_conn
from .schemas import DecisionRecord, IngestResult, ModelCreate, ModelOut, UploadResult
from .upload import MAX_UPLOAD_BYTES, UploadError, parse_csv, parse_json

app = FastAPI(
    title="Sentinel API",
    version="0.5.0",
    description="Real-time AI governance and monitoring platform (capstone prototype).",
)


app.include_router(metrics_api.router)
app.include_router(governance_api.router)


# Route: liveness check.
@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


# Route: register a model; 409 if the id already exists.
@app.post("/api/v1/models", response_model=ModelOut, status_code=201)
def register_model(model: ModelCreate, conn=Depends(get_conn)):
    try:
        return store.register_model(conn, model)
    except store.ModelExists:
        raise HTTPException(
            status_code=409, detail=f"model '{model.model_id}' is already registered"
        )


# Route: store a batch of decision records.
@app.post("/api/v1/decisions", response_model=IngestResult, status_code=202)
def ingest_decisions(records: list[DecisionRecord], conn=Depends(get_conn)):
    try:
        outcome = store.store_batch(conn, records)
    except store.InvalidBatch as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except store.ModelNotFound:
        raise HTTPException(
            status_code=404,
            detail="model is not registered; register it first with POST /api/v1/models",
        )
    except store.AllDuplicates as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    return IngestResult(
        batch_id=outcome.batch_id, accepted=outcome.stored, duplicates=outcome.duplicates
    )


@app.post("/api/v1/decisions/upload", response_model=UploadResult, status_code=202)
def upload_decisions(model_id: str, file: UploadFile, conn=Depends(get_conn)):
    """Upload a .csv or .json file of decisions for one registered model.

    Valid rows are stored in one batch; invalid rows are reported with their row
    number; rows that are already stored are skipped and counted as duplicates.
    If no row is valid, nothing is stored and the response is 422 (409 if every
    valid row was already stored)."""
    name = (file.filename or "").lower()
    if name.endswith(".csv"):
        kind, parser = "csv", parse_csv
    elif name.endswith(".json"):
        kind, parser = "json", parse_json
    else:
        raise HTTPException(status_code=415, detail="unsupported file type: upload a .csv or .json file")

    content = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="file is larger than the 50 MB limit")

    try:
        parsed = parser(content, model_id)
    except UploadError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    if not parsed.records:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "no valid records in the file",
                "rejected": parsed.rejected,
                "errors": parsed.errors,
            },
        )

    try:
        outcome = store.store_batch(conn, parsed.records, source=kind)
    except store.InvalidBatch as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except store.ModelNotFound:
        raise HTTPException(
            status_code=404,
            detail="model is not registered; register it first with POST /api/v1/models",
        )
    except store.AllDuplicates as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    return UploadResult(
        batch_id=outcome.batch_id,
        accepted=outcome.stored,
        rejected=parsed.rejected,
        duplicates=outcome.duplicates,
        errors=parsed.errors,
    )
