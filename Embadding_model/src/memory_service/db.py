"""PostgreSQL access layer (psycopg3 pool)."""
import time

import psycopg
from psycopg_pool import ConnectionPool

import config

_pool = None
_db_down_until = 0.0  # cached failure window: fail fast while DB is unreachable


def get_pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        url = config.DB_URL
        # Short connect timeout so a missing/slow PostgreSQL degrades the
        # service instead of blocking request handlers.
        if "connect_timeout=" not in url:
            sep = "&" if "?" in url else "?"
            url = url + sep + "connect_timeout=3"
        _pool = ConnectionPool(url, min_size=1, max_size=8,
                               timeout=5, open=True)
    return _pool


def conn():
    """Context-managed connection from the pool."""
    return get_pool().connection()


def _note_failure():
    global _db_down_until
    _db_down_until = time.time() + 15.0


def _is_conn_error(exc) -> bool:
    """Only connection-class failures mark the DB down; SQL bugs (Programming
    Error, DataError, ...) must not poison the fast-fail cache for everyone."""
    import psycopg
    import psycopg_pool
    if isinstance(exc, (ConnectionError, TimeoutError, OSError)):
        return True
    if isinstance(exc, (psycopg.OperationalError, psycopg.InterfaceError,
                        psycopg_pool.PoolTimeout)):
        return True
    # psycopg.OperationalError wraps socket-level issues; anything else
    # (ProgrammingError, DataError, IntegrityError) is a query bug.
    return False


def query(sql, params=()):
    global _db_down_until
    if time.time() < _db_down_until:
        raise ConnectionError("database unreachable (cached)")
    try:
        with conn() as c:
            with c.cursor() as cur:
                cur.execute(sql, params)
                rows = cur.fetchall() if cur.description else []
                c.commit()  # also commits INSERT ... RETURNING paths
                return rows
    except Exception as exc:
        if _is_conn_error(exc):
            _note_failure()
        raise


def execute(sql, params=()):
    global _db_down_until
    if time.time() < _db_down_until:
        raise ConnectionError("database unreachable (cached)")
    try:
        with conn() as c:
            with c.cursor() as cur:
                cur.execute(sql, params)
                c.commit()
                return cur.rowcount
    except Exception as exc:
        if _is_conn_error(exc):
            _note_failure()
        raise


def executemany(sql, seq):
    with conn() as c:
        with c.cursor() as cur:
            cur.executemany(sql, seq)
            c.commit()