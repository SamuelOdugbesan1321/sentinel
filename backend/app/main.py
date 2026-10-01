from fastapi import FastAPI

from .schemas import DecisionRecord, IngestResult

app = FastAPI(
    title="Sentinel API",
    version="0.0.1",
    description="Real-time AI governance and monitoring platform (capstone prototype).",
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/v1/decisions", response_model=IngestResult, status_code=202)
def ingest_decisions(records: list[DecisionRecord]) -> IngestResult:
    # Skeleton only: records are validated but not yet stored.
    # Storage is added in Project Status Update 3.
    return IngestResult(accepted=len(records))
