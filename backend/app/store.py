"""Database writes for registering models and storing batches of decision records."""

from dataclasses import dataclass
from uuid import UUID

from psycopg import Connection
from psycopg.types.json import Jsonb

from .hashing import compute_record_hash
from .schemas import DecisionRecord, ModelCreate


class ModelExists(Exception):
    """Raised when registering a model id that already exists."""
    pass


class ModelNotFound(Exception):
    """Raised when decisions refer to a model that is not registered."""
    pass


class InvalidBatch(Exception):
    """Raised when a batch cannot be accepted as a whole."""
    pass


class AllDuplicates(Exception):
    """Every record in the request is already stored (or repeated in the request)."""

    def __init__(self, duplicates: int):
        """Remember how many records were duplicates."""
        super().__init__(f"all {duplicates} records are duplicates of stored records")
        self.duplicates = duplicates


@dataclass
class BatchOutcome:
    """Result of storing a batch: its id, the records stored and the duplicates skipped."""
    batch_id: UUID
    stored: int
    duplicates: int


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


def store_batch(
    conn: Connection, records: list[DecisionRecord], source: str = "api"
) -> BatchOutcome:
    """Store one batch of decisions: one ingest_batches row plus one
    decision_records row per NEW record (each with its SHA-256 record_hash),
    all in a single transaction.

    A record is a duplicate when the same model already has a stored record with the
    same record_hash, or when the same record appears earlier in this request.
    Duplicates are skipped and counted. If nothing is new, AllDuplicates is raised
    and nothing is stored."""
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

    unique, seen = [], set()
    for record in records:
        record_hash = compute_record_hash(record)
        if record_hash not in seen:  # a repeat inside the request: keep the first
            seen.add(record_hash)
            unique.append((record, record_hash))

    stored_hashes = {
        row["record_hash"]
        for row in conn.execute(
            "SELECT record_hash FROM decision_records "
            "WHERE model_id = %s AND record_hash = ANY(%s)",
            (model_id, [h for _, h in unique]),
        ).fetchall()
    }
    fresh = [(r, h) for r, h in unique if h not in stored_hashes]
    duplicates = len(records) - len(fresh)
    if not fresh:
        conn.rollback()
        raise AllDuplicates(duplicates)

    batch_id = conn.execute(
        """
        INSERT INTO ingest_batches (model_id, source_type, record_count)
        VALUES (%s, %s, %s)
        RETURNING batch_id
        """,
        (model_id, source, len(fresh)),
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
            record_hash,
        )
        for r, record_hash in fresh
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
    return BatchOutcome(batch_id=batch_id, stored=len(fresh), duplicates=duplicates)


def store_decisions(
    conn: Connection, records: list[DecisionRecord], source: str = "api"
) -> tuple[UUID, int]:
    """Same as store_batch, returning (batch_id, number stored)."""
    outcome = store_batch(conn, records, source)
    return outcome.batch_id, outcome.stored
