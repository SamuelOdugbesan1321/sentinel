"""Tamper-evidence demonstration for the audit log (Status Update 7).

Appends five fresh audit entries, then, for each case, disables the append-only
trigger inside a transaction, changes the log the way an attacker with database
access could, runs verify_chain and rolls the change back. Prints what the
verification reported. Nothing is changed permanently except the five new entries.

Example (from the repository root, database running):
    python tools/tamper_demo.py
"""
import argparse
import os
import sys
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

import psycopg  # noqa: E402
from psycopg.rows import dict_row  # noqa: E402
from psycopg.types.json import Jsonb  # noqa: E402

from app import audit  # noqa: E402

DEFAULT_URL = os.environ.get(
    "DATABASE_URL", "postgresql://sentinel:sentinel@localhost:5432/sentinel"
)


@contextmanager
def tampering(url):
    """Open a connection with the audit log's append-only trigger switched off for the demo."""
    conn = psycopg.connect(url, row_factory=dict_row)
    try:
        conn.execute("ALTER TABLE audit_log DISABLE TRIGGER audit_log_no_update_delete")
        yield conn
    finally:
        conn.rollback()
        conn.close()


def last_hash(conn):
    """Hash of the newest audit log entry."""
    return conn.execute(
        "SELECT entry_hash FROM audit_log ORDER BY entry_id DESC LIMIT 1").fetchone()["entry_hash"]


def main():
    """Command-line entry point: try each kind of tampering and show whether the chain check detects it."""
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--database-url", default=DEFAULT_URL)
    url = ap.parse_args().database_url

    mid = "demo_tamper_" + uuid.uuid4().hex[:8]
    with psycopg.connect(url, row_factory=dict_row) as conn:
        ids = [audit.append_entry(conn, "metric", {"i": i}, model_id=mid)["entry_id"]
               for i in range(5)]
        baseline = audit.verify_chain(conn)
    print(f"Baseline: chain {'intact' if baseline['ok'] else 'BROKEN'} "
          f"({baseline['entries']} entries); new entries #{ids[0]}..#{ids[-1]}\n")

    def modify(conn):
        """Change an entry's payload without recomputing its hash."""
        conn.execute("UPDATE audit_log SET payload = %s WHERE entry_id = %s",
                     (Jsonb({"i": 999}), ids[2]))
        return ids[2]

    def modify_and_rehash(conn):
        """Change an entry's payload and recompute that entry's own hash."""
        row = conn.execute("SELECT * FROM audit_log WHERE entry_id = %s", (ids[2],)).fetchone()
        payload = {"i": 999}
        new_hash = audit.compute_entry_hash(row["prev_hash"], row["logged_at"], row["model_id"],
                                            row["entry_type"], row["ref_id"], payload)
        conn.execute("UPDATE audit_log SET payload = %s, entry_hash = %s WHERE entry_id = %s",
                     (Jsonb(payload), new_hash, ids[2]))
        return ids[3]

    def delete_middle(conn):
        """Delete one entry from the middle of the chain."""
        conn.execute("DELETE FROM audit_log WHERE entry_id = %s", (ids[2],))
        return ids[3]

    def delete_first(conn):
        """Delete the oldest entry."""
        two = conn.execute("SELECT entry_id FROM audit_log ORDER BY entry_id LIMIT 2").fetchall()
        conn.execute("DELETE FROM audit_log WHERE entry_id = %s", (two[0]["entry_id"],))
        return two[1]["entry_id"]

    def forge_wrong_hash(conn):
        """Insert an entry whose hash does not match its content."""
        return conn.execute(
            "INSERT INTO audit_log (model_id, entry_type, payload, prev_hash, entry_hash) "
            "VALUES ('forged', 'metric', %s, %s, %s) RETURNING entry_id",
            (Jsonb({"x": 1}), last_hash(conn), "f" * 64)).fetchone()["entry_id"]

    def delete_newest(conn):
        """Delete the newest entries, which the chain alone cannot detect."""
        conn.execute("DELETE FROM audit_log WHERE entry_id IN (%s, %s)", (ids[3], ids[4]))
        return None

    def append_valid(conn):
        """Append an entry with a correctly computed hash."""
        prev = last_hash(conn)
        logged_at = datetime.now(timezone.utc)
        payload = {"forged": True}
        h = audit.compute_entry_hash(prev, logged_at, "forged", "metric", None, payload)
        conn.execute(
            "INSERT INTO audit_log (logged_at, model_id, entry_type, payload, prev_hash, entry_hash) "
            "VALUES (%s, 'forged', 'metric', %s, %s, %s)", (logged_at, Jsonb(payload), prev, h))
        return None

    cases = [
        ("Payload of one entry changed", modify),
        ("Payload changed and the entry's own hash recomputed", modify_and_rehash),
        ("Entry in the middle deleted", delete_middle),
        ("First entry of the whole log deleted", delete_first),
        ("Forged entry appended with a wrong hash", forge_wrong_hash),
        ("Newest two entries deleted", delete_newest),
        ("Valid-looking entry appended by someone with database access", append_valid),
    ]
    print(f"{'Tampering':<62} {'First bad entry':<16} Result")
    print("-" * 100)
    for name, action in cases:
        with tampering(url) as conn:
            expected = action(conn)
            res = audit.verify_chain(conn)
        bad = res["first_bad_entry_id"]
        if expected is not None:
            verdict = "DETECTED" if (not res["ok"] and bad == expected) else "UNEXPECTED"
        else:
            verdict = "not detected (known limit)" if res["ok"] else "UNEXPECTED"
        print(f"{name:<62} {('#' + str(bad)) if bad else '-':<16} {verdict}")

    with psycopg.connect(url, row_factory=dict_row) as conn:
        final = audit.verify_chain(conn)
        triggers = conn.execute(
            "SELECT tgname, tgenabled FROM pg_trigger "
            "WHERE tgrelid = 'audit_log'::regclass AND NOT tgisinternal ORDER BY tgname").fetchall()
    print("\nAfter the demonstration (all tampering rolled back):")
    print(f"  chain {'intact' if final['ok'] else 'BROKEN'} ({final['entries']} entries)")
    print("  triggers: " + ", ".join(f"{t['tgname']}={t['tgenabled']}" for t in triggers)
          + "  (O = enabled)")


if __name__ == "__main__":
    main()