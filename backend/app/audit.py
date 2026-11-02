"""Hash-chained audit log (Status Update 6).

Every entry stores the hash of the previous entry, so changing or removing
an old entry breaks every hash after it. Appends are serialised with a
PostgreSQL advisory lock so two requests cannot fork the chain.
"""
import hashlib
import json
import uuid
from datetime import datetime, timezone

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

GENESIS_HASH = "0" * 64
ENTRY_TYPES = {"decision", "metric", "alert", "rule_change"}
_LOCK_KEY = 726601  # arbitrary constant shared by every writer


def compute_entry_hash(prev_hash, logged_at, model_id, entry_type, ref_id, payload) -> str:
    """SHA-256 over a canonical text form of everything the entry contains."""
    body = {
        "prev_hash": prev_hash,
        "logged_at": logged_at.astimezone(timezone.utc).isoformat(),
        "model_id": model_id,
        "entry_type": str(entry_type),
        "ref_id": str(ref_id) if ref_id is not None else None,
        "payload": payload,
    }
    text = json.dumps(
        body, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False
    )
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def append_entry(conn, entry_type, payload, model_id=None, ref_id=None) -> dict:
    """Append one entry to the chain inside the caller's transaction.

    The advisory lock is held until the caller commits, so callers should
    commit soon after appending. The payload must already be JSON-ready.
    """
    if entry_type not in ENTRY_TYPES:
        raise ValueError(f"unknown audit entry type: {entry_type!r}")
    if isinstance(ref_id, str):
        ref_id = uuid.UUID(ref_id)

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT pg_advisory_xact_lock(%s)", (_LOCK_KEY,))
        cur.execute("SELECT entry_hash FROM audit_log ORDER BY entry_id DESC LIMIT 1")
        last = cur.fetchone()
        prev_hash = last["entry_hash"] if last else GENESIS_HASH

        logged_at = datetime.now(timezone.utc)  # taken after the lock: time follows chain order
        entry_hash = compute_entry_hash(
            prev_hash, logged_at, model_id, entry_type, ref_id, payload
        )
        cur.execute(
            """
            INSERT INTO audit_log
                (logged_at, model_id, entry_type, ref_id, payload, prev_hash, entry_hash)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            RETURNING entry_id
            """,
            (logged_at, model_id, entry_type, ref_id, Jsonb(payload), prev_hash, entry_hash),
        )
        entry_id = cur.fetchone()["entry_id"]

    return {
        "entry_id": entry_id,
        "logged_at": logged_at,
        "prev_hash": prev_hash,
        "entry_hash": entry_hash,
    }


def verify_chain(conn) -> dict:
    """Recompute every hash from the first entry. Reports the first bad entry.

    Detects a changed entry, a removed or inserted entry in the middle, and a
    removed first entry. It cannot detect removal of the newest entries
    (nothing later points back to them); that limit is stated in the paper.
    """
    prev = GENESIS_HASH
    count = 0
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT * FROM audit_log ORDER BY entry_id")
        for row in cur:
            expected = compute_entry_hash(
                prev, row["logged_at"], row["model_id"],
                row["entry_type"], row["ref_id"], row["payload"],
            )
            if row["prev_hash"] != prev or row["entry_hash"] != expected:
                return {"ok": False, "entries": count, "first_bad_entry_id": row["entry_id"]}
            prev = row["entry_hash"]
            count += 1
    return {"ok": True, "entries": count, "first_bad_entry_id": None}