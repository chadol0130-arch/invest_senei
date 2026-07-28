"""Offline tests for Toss order-history → journal sync (FIFO + dedup)."""
from core import toss_sync
from core.db import repo


def _order(oid, date, symbol, side, qty, price):
    return {
        "orderId": oid, "symbol": symbol, "side": side, "status": "FILLED",
        "orderedAt": f"{date}T10:00:00",
        "execution": {"filledQuantity": qty, "averageFilledPrice": price,
                      "commission": 10, "tax": 5, "filledAt": f"{date}T10:00:01"},
    }


def test_import_fifo_and_realized(fresh_db):
    orders = [
        _order("o1", "2026-01-05", "005930", "BUY", 10, 60000),
        _order("o2", "2026-01-06", "005930", "BUY", 5, 62000),
        _order("o3", "2026-02-05", "005930", "SELL", 10, 90000),
    ]
    toss_sync.import_toss_orders(orders)
    all_t = repo.list_trades()
    assert len(all_t) == 2
    closed = [t for t in all_t if t["status"] == "closed"]
    assert len(closed) == 1
    assert closed[0]["entry_price"] == 60000.0  # FIFO: earliest lot closed
    assert abs(closed[0]["realized_pct"] - 50.0) < 1e-6


def test_reimport_is_idempotent(fresh_db):
    orders = [
        _order("o1", "2026-01-05", "AAPL", "BUY", 5, 100),
        _order("o2", "2026-03-05", "AAPL", "SELL", 5, 125),
    ]
    toss_sync.import_toss_orders(orders)
    first = repo.list_trades()
    assert len(first) == 1 and first[0]["status"] == "closed"

    results = toss_sync.import_toss_orders(orders)  # run again
    assert len(repo.list_trades()) == 1  # no duplicates created
    assert all("건너뜀" in r["status"] for r in results)


def test_unfilled_orders_ignored(fresh_db):
    orders = [{"orderId": "x", "symbol": "AAPL", "side": "BUY", "status": "CANCELED",
               "execution": {"filledQuantity": 0}}]
    results = toss_sync.import_toss_orders(orders)
    assert results == []
    assert repo.list_trades() == []
