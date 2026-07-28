"""Tests for editable trade-journal CRUD + realized-% recomputation."""
from core import trades
from core.db import repo


def test_recompute_realized():
    assert trades.recompute_realized(100, 150) == 50.0
    assert trades.recompute_realized(100, None) is None
    assert trades.recompute_realized(None, 150) is None
    assert trades.recompute_realized(0, 150) is None


def test_add_update_delete_roundtrip(fresh_db):
    tid = trades.add_trade("005930", "삼성전자", entry_date="2026-01-05",
                           entry_price=60000, qty=10, thesis="t")
    t = repo.get_trade(tid)
    assert t["status"] == "open" and t["entry_price"] == 60000

    # Setting an exit closes it with realized % (+50%)
    trades.update_trade(tid, exit_date="2026-02-05", exit_price=90000)
    t = repo.get_trade(tid)
    assert t["status"] == "closed" and t["exit_price"] == 90000
    assert abs(t["realized_pct"] - 50.0) < 1e-6

    # Editing entry price re-derives realized against the stored exit (+80%)
    trades.update_trade(tid, entry_price=50000)
    assert abs(repo.get_trade(tid)["realized_pct"] - 80.0) < 1e-6

    # Clearing the exit reopens the trade
    trades.update_trade(tid, exit_price=None)
    t = repo.get_trade(tid)
    assert t["status"] == "open" and t["realized_pct"] is None

    trades.delete_trade(tid)
    assert repo.get_trade(tid) is None


def test_add_trade_normalizes_ticker(fresh_db):
    trades.add_trade("'005930", None, entry_date="2026-01-05", entry_price=100)
    row = repo.list_trades()[0]
    assert row["code"] == "005930" and row["market"] == "KR"


def test_add_trade_with_exit_closes_immediately(fresh_db):
    tid = trades.add_trade("AAPL", "Apple", entry_date="2026-01-05", entry_price=100,
                           exit_date="2026-03-05", exit_price=125)
    t = repo.get_trade(tid)
    assert t["status"] == "closed"
    assert abs(t["realized_pct"] - 25.0) < 1e-6
