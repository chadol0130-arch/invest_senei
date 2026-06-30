"""SQLAlchemy engine bootstrap + schema initialisation."""
from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine

import config

from .schema import metadata

_engine: Engine | None = None


def get_engine() -> Engine:
    """Return the process-wide SQLite engine, creating the DB + schema lazily."""
    global _engine
    if _engine is None:
        config.DATA_DIR.mkdir(parents=True, exist_ok=True)
        _engine = create_engine(
            f"sqlite:///{config.DB_PATH}",
            future=True,
            # Streamlit serves pages across threads; SQLite needs this relaxed.
            connect_args={"check_same_thread": False},
        )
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
