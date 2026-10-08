from fastapi import Depends, FastAPI, HTTPException

from . import store
from .db import get_conn
from .schemas import DecisionRecord, IngestResult, ModelCreate, ModelOut

app = FastAPI(
    title="Sentinel API",
    version="0.1.0",
    description="Real-time AI governance and monitoring platform (capstone prototype).",
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/v1/models", response_model=ModelOut, status_code=201)
def register_model(model: ModelCreate, conn=Depends(get_conn)):
    try:
        return store.register_model(conn, model)
    except store.ModelExists:
        raise HTTPException(
            status_code=409, detail=f"model '{model.model_id}' is already registered"
        )


@app.post("/api/v1/decisions", response_model=IngestResult, status_code=202)
def ingest_decisions(records: list[DecisionRecord], conn=Depends(get_conn)):
    try:
        batch_id, accepted = store.store_decisions(conn, records)
    except store.InvalidBatch as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except store.ModelNotFound:
        raise HTTPException(
            status_code=404,
            detail="model is not registered; register it first with POST /api/v1/models",
        )
    return IngestResult(batch_id=batch_id, accepted=accepted)
