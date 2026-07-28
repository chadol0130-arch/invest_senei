"""Stability-focused tests: DB backups, WAL pragmas, listing negative-cache."""
import sqlite3

import config
from core import tickers
from core.db import engine, repo
from core.db.backup import KEEP, _prune, backup_db_daily, backup_dir, list_backups


# --- daily backup -------------------------------------------------------------
def test_backup_created_once_per_day(fresh_db):
    repo.upsert_security("005930", "삼성전자", "KR", "005930.KS")  # ensure DB file exists

    first = backup_db_daily()
    assert first is not None and first.exists()
    # snapshot is a valid SQLite DB containing the data
    with sqlite3.connect(first) as conn:
        rows = conn.execute("SELECT code FROM securities").fetchall()
    assert rows == [("005930",)]

    # second call the same day is a no-op
    assert backup_db_daily() is None
    assert len(list_backups()) == 1


def test_backup_missing_db_is_noop(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "nope.db")
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    assert backup_db_daily() is None


def test_backup_prune_keeps_recent(fresh_db):
    d = backup_dir()
    d.mkdir(parents=True, exist_ok=True)
    for i in range(KEEP + 5):
        (d / f"journal-2026-01-{i + 1:02d}.db").write_bytes(b"x")
    _prune(d)
    remaining = list_backups()
    assert len(remaining) == KEEP
    # oldest were removed, newest kept
    assert remaining[0].name == f"journal-2026-01-{6:02d}.db"


# --- WAL / pragmas ------------------------------------------------------------
def test_engine_uses_wal(fresh_db):
    eng = engine.get_engine()
    with eng.connect() as conn:
        mode = conn.exec_driver_sql("PRAGMA journal_mode").scalar()
        timeout = conn.exec_driver_sql("PRAGMA busy_timeout").scalar()
    assert str(mode).lower() == "wal"
    assert int(timeout) >= 5000


# --- KRX listing negative cache ----------------------------------------------
def test_listing_failure_is_cached(monkeypatch):
    calls = {"n": 0}

    def failing_stock_listing(name):
        calls["n"] += 1
        raise ConnectionError("offline")

    import types
    fake_fdr = types.SimpleNamespace(StockListing=failing_stock_listing)
    monkeypatch.setitem(__import__("sys").modules, "FinanceDataReader", fake_fdr)
    monkeypatch.setattr(tickers, "_listing_cache", {})

    # 30 lookups while offline must hit the network only once (failure cached)
    for _ in range(30):
        assert tickers.lookup_kr_name("005930") is None
    assert calls["n"] == 1

    # after the TTL expires a retry is allowed again
    key, (value, ts) = next(iter(tickers._listing_cache.items()))
    tickers._listing_cache[key] = (value, ts - tickers._LISTING_TTL_FAIL - 1)
    assert tickers.lookup_kr_name("005930") is None
    assert calls["n"] == 2


def test_listing_success_is_cached(monkeypatch):
    import pandas as pd
    import types

    calls = {"n": 0}

    def ok_stock_listing(name):
        calls["n"] += 1
        return pd.DataFrame({"Code": ["005930"], "Name": ["삼성전자"], "Market": ["KOSPI"]})

    fake_fdr = types.SimpleNamespace(StockListing=ok_stock_listing)
    monkeypatch.setitem(__import__("sys").modules, "FinanceDataReader", fake_fdr)
    monkeypatch.setattr(tickers, "_listing_cache", {})

    assert tickers.lookup_kr_name("005930") == "삼성전자"
    assert tickers.lookup_kr_name("005930") == "삼성전자"
    assert calls["n"] == 1
