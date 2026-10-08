from uuid import UUID

from psycopg import Connection
from psycopg.types.json import Jsonb

from .hashing import compute_record_hash
from .schemas import DecisionRecord, ModelCreate


class ModelExists(Exception):
    pass


class ModelNotFound(Exception):
    pass


class InvalidBatch(Exception):
    pass


def register_model(conn: Connection, model: ModelCreate) -> dict:
    """Add a model to model_registry. Raises ModelExists if the id is taken."""
    row = conn.execute(
        """
        INSERT INTO model_registry (model_id, display_name, model_type, version)
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (model_id) DO NOTHING
        RETURNING model_id, display_name, model_type, version, created_at
        """,
        (model.model_id, model.display_name, model.model_type, model.version),
    ).fetchone()
    if row is None:
        conn.rollback()
        raise ModelExists(model.model_id)
    conn.commit()
    return row


def store_decisions(
    conn: Connection, records: list[DecisionRecord], source: str = "api"
) -> tuple[UUID, int]:
    """Store one batch of decisions: one ingest_batches row plus one
    decision_records row per record (each with its SHA-256 record_hash),
    all in a single transaction. Returns (batch_id, number stored)."""
    if not records:
        raise InvalidBatch("the request contains no records")
    if len({r.model_id for r in records}) != 1:
        raise InvalidBatch("all records in one request must use the same model_id")
    model_id = records[0].model_id

    found = conn.execute(
        "SELECT 1 AS found FROM model_registry WHERE model_id = %s", (model_id,)
    ).fetchone()
    if found is None:
        raise ModelNotFound(model_id)

    batch_id = conn.execute(
        """
        INSERT INTO ingest_batches (model_id, source_type, record_count)
        VALUES (%s, %s, %s)
        RETURNING batch_id
        """,
        (model_id, source, len(records)),
    ).fetchone()["batch_id"]

    rows = [
        (
            model_id,
            batch_id,
            r.decided_at,
            Jsonb(r.features),
            r.prediction_score,
            r.decision_outcome,
            r.true_label,
            None if r.protected_attrs is None else Jsonb(r.protected_attrs),
            compute_record_hash(r),
        )
        for r in records
    ]
    with conn.cursor() as cur:
        cur.executemany(
            """
            INSERT INTO decision_records
                (model_id, batch_id, decided_at, features, prediction_score,
                 decision_outcome, true_label, protected_attrs, record_hash)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            rows,
        )
    conn.commit()
    return batch_id, len(records)
