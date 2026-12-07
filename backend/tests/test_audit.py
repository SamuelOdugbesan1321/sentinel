"""Tests for the hash-chained audit log (audit.py)."""

import threading
import uuid
from datetime import datetime, timezone

import psycopg
import pytest
from psycopg.rows import dict_row

from app import audit
from app.db import DATABASE_URL


def _database_reachable() -> bool:
    try:
        psycopg.connect(DATABASE_URL, connect_timeout=3).close()
        return True
    except psycopg.Error:
        return False


needs_db = pytest.mark.skipif(
    not _database_reachable(), reason="TimescaleDB is not reachable"
)

T0 = datetime(2026, 11, 2, 12, 0, tzinfo=timezone.utc)
ZERO = audit.GENESIS_HASH


def _connect():
    return psycopg.connect(DATABASE_URL, row_factory=dict_row)


# ---- pure tests (no database) ----

def test_hash_is_deterministic_and_ignores_key_order():
    a = audit.compute_entry_hash(ZERO, T0, "m", "alert", None, {"a": 1, "b": 2})
    b = audit.compute_entry_hash(ZERO, T0, "m", "alert", None, {"b": 2, "a": 1})
    assert a == b
    assert len(a) == 64


def test_hash_changes_when_any_field_changes():
    base = audit.compute_entry_hash(ZERO, T0, "m", "alert", None, {"a": 1})
    other_ref = str(uuid.uuid4())
    changed = [
        audit.compute_entry_hash("1" * 64, T0, "m", "alert", None, {"a": 1}),
        audit.compute_entry_hash(ZERO, T0.replace(minute=1), "m", "alert", None, {"a": 1}),
        audit.compute_entry_hash(ZERO, T0, "other", "alert", None, {"a": 1}),
        audit.compute_entry_hash(ZERO, T0, "m", "metric", None, {"a": 1}),
        audit.compute_entry_hash(ZERO, T0, "m", "alert", other_ref, {"a": 1}),
        audit.compute_entry_hash(ZERO, T0, "m", "alert", None, {"a": 2}),
    ]
    assert all(h != base for h in changed)
    assert len(set(changed)) == len(changed)


def test_unknown_entry_type_is_rejected():
    with pytest.raises(ValueError):
        audit.append_entry(None, "something_else", {})


# ---- database tests ----

@needs_db
def test_entries_link_to_the_previous_entry_and_chain_verifies():
    mid = "test_audit_" + uuid.uuid4().hex[:8]
    with _connect() as conn:
        a = audit.append_entry(conn, "rule_change", {"n": 1}, model_id=mid)
        b = audit.append_entry(conn, "alert", {"n": 2}, model_id=mid)
        c = audit.append_entry(conn, "metric", {"n": 3, "x": 0.1}, model_id=mid)
    assert b["prev_hash"] == a["entry_hash"]
    assert c["prev_hash"] == b["entry_hash"]
    assert a["entry_id"] < b["entry_id"] < c["entry_id"]
    with _connect() as conn:
        result = audit.verify_chain(conn)
    assert result["ok"] is True
    assert result["entries"] >= 3


@needs_db
def test_concurrent_appends_do_not_fork_the_chain():
    mid = "test_audit_" + uuid.uuid4().hex[:8]
    errors = []

    def worker():
        try:
            for i in range(10):
                with _connect() as conn:
                    audit.append_entry(conn, "metric", {"i": i}, model_id=mid)
        except Exception as exc:  # pragma: no cover - reported below
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []

    with _connect() as conn:
        row = conn.execute(
            "SELECT count(*) AS n, count(DISTINCT prev_hash) AS distinct_prev "
            "FROM audit_log WHERE model_id = %s",
            (mid,),
        ).fetchone()
        assert row["n"] == 80
        assert row["distinct_prev"] == 80  # a fork would reuse a prev_hash
        assert audit.verify_chain(conn)["ok"] is True