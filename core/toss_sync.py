"""Sync Toss closed orders into the trade journal (FIFO + idempotent).

Reuses the file-import machinery: buys open a trade, sells FIFO-close the
earliest open lot for that security. Each order id is recorded in
``imported_orders`` so re-running a sync never creates duplicates. Orders
whose id is missing fall back to a content-derived key so dedup still holds;
sells that find no open lot are NOT marked, so a later sync with a wider
date range can match them once the buy has been imported.
"""
from __future__ import annotations

from collections import Counter

from core import ingest_trades, trades
from core.brokers.toss import order_to_row
from core.db import repo

_SOURCE = "toss"


def _dedup_key(r: dict, seen: Counter) -> str:
    """Stable per-order dedup key: the broker order id, or (fallback) a
    content key with an occurrence counter so two identical fills in one
    batch stay distinct while a re-sync of the same batch is skipped."""
    if r.get("order_id"):
        return r["order_id"]
    base = f'{r["date"]}|{r["code"]}|{r["side"]}|{r["qty"]}|{r["price"]}'
    seen[base] += 1
    return f"{base}#{seen[base]}"


def import_toss_orders(orders, progress_cb=None) -> list[dict]:
    """Apply Toss order dicts to the journal. Returns a per-row status list."""
    rows = [r for r in (order_to_row(o) for o in orders) if r]
    # Oldest first so FIFO buy/sell matching is chronological.
    rows.sort(key=lambda r: (r["date"], r["order_id"]))
    seen: Counter = Counter()
    results: list[dict] = []
    total = len(rows)
    for i, r in enumerate(rows):
        status = ""
        key = _dedup_key(r, seen)
        try:
            if repo.is_order_imported(_SOURCE, key):
                status = "이미 반영됨 (건너뜀)"
            elif r["side"] == "buy":
                tid = trades.add_trade(
                    r["code"], None, entry_date=r["date"], entry_price=r["price"],
                    qty=r["qty"], thesis="[토스 연동]",
                )
                try:
                    repo.mark_order_imported(_SOURCE, key, tid)
                except Exception:
                    # Never leave an unmarked trade behind — the next sync
                    # would import it again. Roll the insert back instead.
                    repo.delete_trade(tid)
                    raise
                status = "매수 기록"
            else:  # sell → FIFO close the earliest open lot
                open_t = ingest_trades._earliest_open_for_code(r["code"])
                if open_t is None:
                    # Deliberately NOT marked: a wider date range later may
                    # import the matching buy, and this sell must retry then.
                    status = "매도 매칭 실패 (open 포지션 없음)"
                else:
                    realized = trades.recompute_realized(open_t["entry_price"], r["price"])
                    repo.close_trade(open_t["trade_id"], r["date"], r["price"], realized)
                    repo.mark_order_imported(_SOURCE, key, open_t["trade_id"])
                    status = f"매도 청산 ({realized:+.1f}%)" if realized is not None else "매도 청산"
        except Exception as e:  # noqa: BLE001 - record and continue
            status = f"error: {type(e).__name__}: {e}"
        results.append({"date": r["date"], "code": r["code"], "side": r["side"], "status": status})
        if progress_cb:
            progress_cb(i + 1, total, r["code"], status)
    return results
