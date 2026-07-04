"""Performance & opportunity-cost tracking.

Returns are expressed as percentages (currency-agnostic) so KR and US names sit
in one table. Two flavours:
  * counterfactual_pct — for every screened candidate (selected AND passed):
    return from the screening-date price to the latest cached close.
  * position_pct — for open trades: mark-to-market return from entry price.
"""
from __future__ import annotations

from datetime import date

import pandas as pd

from core import prices
from core.charts import relative_strength_score
from core.db import repo
from core.tickers import normalize


def _refresh_security_price(security_id: int, code: str, fetch: bool) -> None:
    if not fetch:
        return
    try:
        prices.get_or_fetch(security_id, normalize(code))
    except Exception:  # best-effort; cached data still serves the read
        pass


# --- counterfactuals (candidates) -------------------------------------------
def compute_counterfactuals(session_id: int) -> list[dict]:
    session = repo.get_session(session_id)
    if not session:
        return []
    screening_date = session["screening_date"]
    rows: list[dict] = []
    for c in repo.list_candidates(session_id):
        at = c.get("price_at_screening")
        actual_date = c.get("price_date_actual")
        if at is None:
            anchor = repo.close_on_or_before(c["security_id"], screening_date)
            if anchor:
                at, actual_date = anchor[1], anchor[0]
                repo.set_candidate_price(c["candidate_id"], anchor[1], anchor[0])

        latest = repo.latest_close(c["security_id"])
        latest_price = latest[1] if latest else None
        snap_date = latest[0] if latest else date.today().isoformat()
        cf = None
        if at and latest_price:
            cf = (latest_price / at - 1) * 100

        repo.upsert_counterfactual(c["candidate_id"], snap_date, latest_price, cf)
        rows.append(
            {
                **c,
                "price_at_screening": at,
                "price_date_actual": actual_date,
                "latest_price": latest_price,
                "snapshot_date": snap_date,
                "counterfactual_pct": cf,
            }
        )
    return rows


# --- positions (open trades) -------------------------------------------------
def refresh_positions(fetch: bool = True) -> list[dict]:
    rows: list[dict] = []
    for t in repo.list_trades(status="open"):
        _refresh_security_price(t["security_id"], t["code"], fetch)
        latest = repo.latest_close(t["security_id"])
        latest_price = latest[1] if latest else None
        snap_date = latest[0] if latest else date.today().isoformat()
        pct = None
        if latest_price and t.get("entry_price"):
            pct = (latest_price / t["entry_price"] - 1) * 100
        repo.upsert_position_snapshot(t["trade_id"], snap_date, latest_price, pct)
        rows.append({**t, "latest_price": latest_price, "position_pct": pct})
    return rows


def refresh_all(session_id: int, fetch: bool = True) -> tuple[list[dict], list[dict]]:
    """Refresh prices, recompute counterfactuals and position marks."""
    for c in repo.list_candidates(session_id):
        _refresh_security_price(c["security_id"], c["code"], fetch)
    counterfactuals = compute_counterfactuals(session_id)
    positions = refresh_positions(fetch=fetch)
    return counterfactuals, positions


# --- relative strength (approx, cross-sectional within the universe) ---------
def universe_rs_percentiles(session_id: int) -> dict[int, float]:
    """Rank candidates by 12-month return into 0-100 percentiles (approx RS)."""
    returns: dict[int, float] = {}
    for c in repo.list_candidates(session_id):
        df = repo.get_ohlcv(c["security_id"])
        if df is None or df.empty:
            continue
        r = relative_strength_score(df["Close"])
        if r is not None:
            returns[c["security_id"]] = r
    if not returns:
        return {}
    s = pd.Series(returns)
    pct = s.rank(pct=True) * 100
    return {int(k): float(v) for k, v in pct.items()}


# --- headline screening value ------------------------------------------------
def screening_value(session_id: int) -> dict:
    """Average counterfactual of passed vs selected — 'did screening add value?'."""
    rows = compute_counterfactuals(session_id)
    sel = [r["counterfactual_pct"] for r in rows
           if r["decision"] == "selected" and r["counterfactual_pct"] is not None]
    pas = [r["counterfactual_pct"] for r in rows
           if r["decision"] == "passed" and r["counterfactual_pct"] is not None]
    return {
        "rows": rows,
        "selected_avg": sum(sel) / len(sel) if sel else None,
        "passed_avg": sum(pas) / len(pas) if pas else None,
        "n_selected": len(sel),
        "n_passed": len(pas),
    }


def closed_trades() -> list[dict]:
    return repo.list_trades(status="closed")
