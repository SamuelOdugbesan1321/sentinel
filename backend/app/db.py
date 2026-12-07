"""Database connection helper (get_conn) used by the API routes and the command-line tools."""

import os

import psycopg
from psycopg.rows import dict_row

DATABASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql://sentinel:sentinel@localhost:5432/sentinel"
)


def get_conn():
    """FastAPI dependency: one database connection per request.

    The code in store.py commits explicitly. A connection that is closed
    without a commit rolls its transaction back, so a failed request leaves
    nothing half-written.
    """
    conn = psycopg.connect(DATABASE_URL, row_factory=dict_row)
    try:
        yield conn
    finally:
        conn.close()
