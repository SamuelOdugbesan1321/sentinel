"""Tamper-evidence tests for the audit log (Status Update 7).

Each test runs inside a transaction in which the append-only trigger is
disabled, changes the log the way an attacker with database access could, runs
verify_chain and rolls everything back. The last test checks the triggers are
still enabled. Two tests document what the chain cannot detect.
"""
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone

import psycopg
import pytest
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app import audit
from app.db import DATABASE_URL


def _database_reachable() -> bool:
    try:
        psycopg.connect(DATABASE_URL, connect_timeout=3).close()
        return True
    except psycopg.Error:
        return False


pytestmark = pytest.mark.skipif(
    not _database_reachable(), reason="TimescaleDB is not reachable"
)


def _connect():
    return psycopg.connect(DATABASE_URL, row_factory=dict_row)


@contextmanager
def tampering():
    """A connection whose transaction is always rolled back, with the
    append-only trigger disabled inside it."""
    conn = _connect()
    try:
        conn.execute("ALTER TABLE audit_log DISABLE TRIGGER audit_log_no_update_delete")
        yield conn
    finally:
        conn.rollback()
        conn.close()


@pytest.fixture
def chain():
    """Five fresh, committed entries at the end of the log; returns their ids in order."""
    mid = "test_tamper_" + uuid.uuid4().hex[:8]
    ids = []
    with _connect() as conn:
        for i in range(5):
            ids.append(audit.append_entry(conn, "metric", {"i": i}, model_id=mid)["entry_id"])
    return ids


def _last_hash(conn):
    return conn.execute(
        "SELECT entry_hash FROM audit_log ORDER BY entry_id DESC LIMIT 1"
    ).fetchone()["entry_hash"]


def test_a_modified_entry_is_detected(chain):
    target = chain[2]
    with tampering() as conn:
        assert audit.verify_chain(conn)["ok"] is True
        conn.execute("UPDATE audit_log SET payload = %s WHERE entry_id = %s",
                     (Jsonb({"i": 999}), target))
        result = audit.verify_chain(conn)
    assert result["ok"] is False
    assert result["first_bad_entry_id"] == target


def test_a_modified_entry_with_a_recomputed_hash_is_caught_at_the_next_entry(chain):
    target, following = chain[2], chain[3]
    with tampering() as conn:
        row = conn.execute("SELECT * FROM audit_log WHERE entry_id = %s", (target,)).fetchone()
        payload = {"i": 999}
        new_hash = audit.compute_entry_hash(
            row["prev_hash"], row["logged_at"], row["model_id"],
            row["entry_type"], row["ref_id"], payload)
        conn.execute("UPDATE audit_log SET payload = %s, entry_hash = %s WHERE entry_id = %s",
                     (Jsonb(payload), new_hash, target))
        result = audit.verify_chain(conn)
    assert result["ok"] is False
    assert result["first_bad_entry_id"] == following


def test_a_deleted_entry_in_the_middle_is_detected(chain):
    with tampering() as conn:
        conn.execute("DELETE FROM audit_log WHERE entry_id = %s", (chain[2],))
        result = audit.verify_chain(conn)
    assert result["ok"] is False
    assert result["first_bad_entry_id"] == chain[3]


def test_a_deleted_first_entry_is_detected():
    with tampering() as conn:
        first_two = conn.execute(
            "SELECT entry_id FROM audit_log ORDER BY entry_id LIMIT 2").fetchall()
        assert len(first_two) == 2
        conn.execute("DELETE FROM audit_log WHERE entry_id = %s", (first_two[0]["entry_id"],))
        result = audit.verify_chain(conn)
    assert result["ok"] is False
    assert result["first_bad_entry_id"] == first_two[1]["entry_id"]


def test_a_forged_entry_with_a_wrong_hash_is_detected(chain):
    with tampering() as conn:
        forged = conn.execute(
            "INSERT INTO audit_log (model_id, entry_type, payload, prev_hash, entry_hash) "
            "VALUES ('forged', 'metric', %s, %s, %s) RETURNING entry_id",
            (Jsonb({"x": 1}), _last_hash(conn), "f" * 64)).fetchone()["entry_id"]
        result = audit.verify_chain(conn)
    assert result["ok"] is False
    assert result["first_bad_entry_id"] == forged


def test_LIMIT_deleting_the_newest_entries_is_not_detected(chain):
    with tampering() as conn:
        before = audit.verify_chain(conn)["entries"]
        conn.execute("DELETE FROM audit_log WHERE entry_id IN (%s, %s)", (chain[3], chain[4]))
        after = audit.verify_chain(conn)
    # nothing later points back to the deleted entries, so the chain still verifies
    assert after["ok"] is True
    assert after["entries"] == before - 2


def test_LIMIT_a_valid_entry_appended_with_database_access_is_not_detected(chain):
    with tampering() as conn:
        prev = _last_hash(conn)
        logged_at = datetime.now(timezone.utc)
        payload = {"forged": True}
        entry_hash = audit.compute_entry_hash(prev, logged_at, "forged", "metric", None, payload)
        conn.execute(
            "INSERT INTO audit_log (logged_at, model_id, entry_type, payload, prev_hash, entry_hash) "
            "VALUES (%s, 'forged', 'metric', %s, %s, %s)",
            (logged_at, Jsonb(payload), prev, entry_hash))
        result = audit.verify_chain(conn)
    # the chain proves the history is unchanged, not who wrote an entry
    assert result["ok"] is True


def test_the_trigger_blocks_update_delete_and_truncate_without_tampering(chain):
    statements = [
        f"UPDATE audit_log SET payload = '{{}}'::jsonb WHERE entry_id = {chain[0]}",
        f"DELETE FROM audit_log WHERE entry_id = {chain[0]}",
        "TRUNCATE audit_log",
    ]
    for sql in statements:
        conn = _connect()
        try:
            with pytest.raises(psycopg.errors.RaiseException, match="append-only"):
                conn.execute(sql)
        finally:
            conn.rollback()
            conn.close()


def test_the_triggers_are_still_enabled_after_the_tamper_tests():
    with _connect() as conn:
        rows = conn.execute(
            "SELECT tgname, tgenabled FROM pg_trigger "
            "WHERE tgrelid = 'audit_log'::regclass AND NOT tgisinternal").fetchall()
    assert {r["tgname"]: r["tgenabled"] for r in rows} == {
        "audit_log_no_update_delete": "O", "audit_log_no_truncate": "O"}