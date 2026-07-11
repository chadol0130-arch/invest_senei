"""Sync Toss closed orders into the trade journal (FIFO + idempotent).

Reuses the file-import machinery: buys open a trade, sells FIFO-close the
earliest open lot for that security. Each order id is recorded in
``imported_orders`` so re-running a sync never creates duplicates.
"""
from __future__ import annotations

from core import ingest_trades, trades
from core.brokers.toss import order_to_row
from core.db import repo

_SOURCE = "toss"


def import_toss_orders(orders, progress_cb=None) -> list[dict]:
    """Apply Toss order dicts to the journal. Returns a per-row status list."""
    rows = [r for r in (order_to_row(o) for o in orders) if r]
    # Oldest first so FIFO buy/sell matching is chronological.
    rows.sort(key=lambda r: (r["date"], r["order_id"]))
    results: list[dict] = []
    total = len(rows)
    for i, r in enumerate(rows):
        status = ""
        try:
            if r["order_id"] and repo.is_order_imported(_SOURCE, r["order_id"]):
                status = "이미 반영됨 (건너뜀)"
            elif r["side"] == "buy":
                tid = trades.add_trade(
                    r["code"], None, entry_date=r["date"], entry_price=r["price"],
                    qty=r["qty"], thesis="[토스 연동]",
                )
                repo.mark_order_imported(_SOURCE, r["order_id"], tid)
                status = "매수 기록"
            else:  # sell → FIFO close the earliest open lot
                open_t = ingest_trades._earliest_open_for_code(r["code"])
                if open_t is None:
                    repo.mark_order_imported(_SOURCE, r["order_id"], None)
                    status = "매도 매칭 실패 (open 포지션 없음)"
                else:
                    realized = trades.recompute_realized(open_t["entry_price"], r["price"])
                    repo.close_trade(open_t["trade_id"], r["date"], r["price"], realized)
                    repo.mark_order_imported(_SOURCE, r["order_id"], open_t["trade_id"])
                    status = f"매도 청산 ({realized:+.1f}%)" if realized is not None else "매도 청산"
        except Exception as e:  # noqa: BLE001 - record and continue
            status = f"error: {type(e).__name__}: {e}"
        results.append({"date": r["date"], "code": r["code"], "side": r["side"], "status": status})
        if progress_cb:
            progress_cb(i + 1, total, r["code"], status)
    return results
