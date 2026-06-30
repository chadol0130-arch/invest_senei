"""Shared pytest fixtures — isolated temp DB per test."""
import pytest

import config
from core.db import engine


@pytest.fixture
def fresh_db(tmp_path, monkeypatch):
    """Point the engine at a throwaway SQLite file and create the schema."""
    db_path = tmp_path / "test_journal.db"
    monkeypatch.setattr(config, "DB_PATH", db_path)
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    engine.reset_engine()
    engine.init_db()
    yield
    engine.reset_engine()
