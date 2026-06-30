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


def open_trades() -> list[dict]:
    return repo.list_trades(status="open")


def closed_trades() -> list[dict]:
    return repo.list_trades(status="closed")


def all_trades() -> list[dict]:
    return repo.list_trades()


def trades_for_security(security_id: int) -> list[dict]:
    return repo.trades_for_security(security_id)
