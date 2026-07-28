"""Trade recording + realized P&L (expressed as % return)."""
from __future__ import annotations

from core.db import repo


def record_buy(
    security_id: int,
    entry_date: str,
    entry_price: float,
    qty: float | None = None,
    thesis: str = "",
    stop_price: float | None = None,
    target_price: float | None = None,
    session_id: int | None = None,
) -> int:
    return repo.insert_trade(
        security_id, entry_date, entry_price, qty, thesis,
        stop_price, target_price, session_id,
    )


def record_sell(trade_id: int, exit_date: str, exit_price: float) -> float | None:
    """Close a trade and store the realized % return. Returns that %."""
    t = repo.get_trade(trade_id)
    realized = None
    if t and t.get("entry_price"):
        realized = (exit_price / t["entry_price"] - 1) * 100
    repo.close_trade(trade_id, exit_date, exit_price, realized)
    return realized


def recompute_realized(entry_price: float | None, exit_price: float | None) -> float | None:
    """Realized % return from entry/exit prices, or None if either is missing."""
    if entry_price and exit_price:
        return (exit_price / entry_price - 1) * 100
    return None


def add_trade(
    code: str,
    name: str | None = None,
    *,
    entry_date: str,
    entry_price: float,
    qty: float | None = None,
    thesis: str = "",
    stop_price: float | None = None,
    target_price: float | None = None,
    exit_date: str | None = None,
    exit_price: float | None = None,
) -> int:
    """Create a trade for any ticker (upserting the security). If an exit price
    is given, the trade is opened and immediately closed with realized %."""
    from core.tickers import normalize

    t = normalize(code)
    sid = repo.upsert_security(t.code, name or None, t.market.value, t.yf_symbol)
    tid = repo.insert_trade(
        sid, entry_date, entry_price, qty, thesis, stop_price, target_price,
    )
    if exit_price:
        repo.close_trade(tid, exit_date, exit_price, recompute_realized(entry_price, exit_price))
    return tid


def update_trade(trade_id: int, **fields) -> None:
    """Update a trade's fields, re-deriving status + realized % from the merged
    entry/exit prices (setting a valid exit closes it; clearing it reopens)."""
    fields = dict(fields)
    # entry_date/entry_price are NOT NULL — a cleared/zero cell from the
    # journal editor must keep the stored value, never write NULL (crash).
    for k in ("entry_date", "entry_price"):
        if fields.get(k) in (None, ""):
            fields.pop(k, None)
    merged = {**(repo.get_trade(trade_id) or {}), **fields}
    entry_price, exit_price = merged.get("entry_price"), merged.get("exit_price")
    if exit_price:
        fields["status"] = "closed"
        fields["realized_pct"] = recompute_realized(entry_price, exit_price)
    else:
        fields.update(status="open", realized_pct=None, exit_date=None, exit_price=None)
    repo.update_trade(trade_id, **fields)


def delete_trade(trade_id: int) -> None:
    repo.delete_trade(trade_id)


def open_trades() -> list[dict]:
    return repo.list_trades(status="open")


def closed_trades() -> list[dict]:
    return repo.list_trades(status="closed")


def all_trades() -> list[dict]:
    return repo.list_trades()


def trades_for_security(security_id: int) -> list[dict]:
    return repo.trades_for_security(security_id)
