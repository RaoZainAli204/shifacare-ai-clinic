"""Postgres (Supabase) connection pool and schema bootstrap."""
from __future__ import annotations

import hashlib
import logging
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from .config import settings

log = logging.getLogger(__name__)

_pool: ConnectionPool | None = None
SCHEMA_LOCK_KEY = 7_202_612  # advisory lock id for schema/seed bootstrap


def _get_pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        if not settings.database_url:
            raise RuntimeError("DATABASE_URL is not set")
        _pool = ConnectionPool(
            settings.database_url,
            min_size=0,
            max_size=5,
            # prepare_threshold=None keeps us compatible with Supabase's transaction pooler
            # autocommit: every multi-statement change uses an explicit `with conn.transaction()`
            kwargs={"row_factory": dict_row, "prepare_threshold": None, "autocommit": True},
            open=True,
            timeout=15,
            max_idle=60,
            check=ConnectionPool.check_connection,
        )
    return _pool


@contextmanager
def get_conn() -> Iterator[psycopg.Connection]:
    """A pooled connection. Commits on success, rolls back on error."""
    with _get_pool().connection() as conn:
        yield conn


def close_pool() -> None:
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


_ready = False
_ready_lock = threading.Lock()


def ensure_db_ready() -> None:
    """Run init_db() once per process (serverless platforms may skip startup hooks)."""
    global _ready
    if _ready:
        return
    with _ready_lock:
        if not _ready:
            init_db()
            _ready = True


def init_db() -> None:
    """Create tables and make sure the demo users/doctors exist (and seed data on first run)."""
    from .seed import ensure_reference_data, seed_appointments_if_empty

    sql = (Path(__file__).parent / "schema.sql").read_text(encoding="utf-8")
    # The schema's fingerprint is stored as a comment on the doctors table. When it matches, the
    # DDL is skipped: ALTER TABLE needs exclusive locks, and running it on every start would make
    # a new instance queue behind (and in front of) live traffic on the shared database.
    tag = "shifacare-schema:" + hashlib.sha256(sql.encode("utf-8")).hexdigest()[:16]
    with get_conn() as conn:
        current = conn.execute(
            "SELECT obj_description(to_regclass('public.doctors'), 'pg_class') AS tag"
        ).fetchone()["tag"]
        with conn.transaction():
            # Never wait long for a lock: fail fast and let the next request retry instead.
            conn.execute("SET LOCAL lock_timeout = '10s'")
            conn.execute("SELECT pg_advisory_xact_lock(%s)", (SCHEMA_LOCK_KEY,))
            if current != tag:
                conn.execute(sql)
                conn.execute(f"COMMENT ON TABLE doctors IS '{tag}'")  # tag is hex only
                log.info("Database schema applied (%s)", tag)
            ensure_reference_data(conn)
            seed_appointments_if_empty(conn)
    log.info("Database ready")
