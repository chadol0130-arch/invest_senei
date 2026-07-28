"""SQLAlchemy engine bootstrap + schema initialisation."""
from __future__ import annotations

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine

import config

from .schema import metadata

_engine: Engine | None = None


def _set_sqlite_pragmas(dbapi_conn, _record) -> None:
    """Crash-safety pragmas on every connection.

    WAL keeps the DB consistent if the app dies mid-write and lets readers and
    writers coexist (Streamlit serves pages from multiple threads);
    busy_timeout waits out short lock contention instead of raising
    'database is locked'.
    """
    cur = dbapi_conn.cursor()
    cur.execute("PRAGMA journal_mode=WAL")
    cur.execute("PRAGMA synchronous=NORMAL")
    cur.execute("PRAGMA busy_timeout=5000")
    cur.close()


def get_engine() -> Engine:
    """Return the process-wide SQLite engine, creating the DB + schema lazily."""
    global _engine
    if _engine is None:
        config.DATA_DIR.mkdir(parents=True, exist_ok=True)
        # Daily safety snapshot of the user's journal before anything writes.
        from .backup import backup_db_daily

        backup_db_daily()
        _engine = create_engine(
            f"sqlite:///{config.DB_PATH}",
            future=True,
            # Streamlit serves pages across threads; SQLite needs this relaxed.
            connect_args={"check_same_thread": False},
        )
        event.listen(_engine, "connect", _set_sqlite_pragmas)
        metadata.create_all(_engine)
    return _engine


def init_db() -> Engine:
    """Explicitly create all tables (idempotent). Returns the engine."""
    engine = get_engine()
    metadata.create_all(engine)
    return engine


def reset_engine() -> None:
    """Drop the cached engine (used by tests that point at a temp DB)."""
    global _engine
    if _engine is not None:
        _engine.dispose()
    _engine = None
