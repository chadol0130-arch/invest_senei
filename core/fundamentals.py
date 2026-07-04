"""Cached fundamentals access + trend shaping for the UI.

Wraps the provider chain with a DB cache (TTL ``config.FUNDAMENTALS_TTL_DAYS``)
and returns tidy annual/quarterly frames with operating-margin and growth
columns ready to chart.
"""
from __future__ import annotations

from datetime import datetime, timedelta

import pandas as pd

import config
from core.db import repo
from core.providers.registry import fetch_financials
from core.tickers import normalize


def _is_fresh(security_id: int) -> bool:
    fetched = repo.financials_fetched_at(security_id)
    if not fetched:
        return False
    try:
        age = datetime.now() - datetime.fromisoformat(fetched)
    except ValueError:
        return False
    return age <= timedelta(days=config.FUNDAMENTALS_TTL_DAYS)


def _shape(df: pd.DataFrame, period_type: str) -> pd.DataFrame:
    sub = df[df["period_type"] == period_type].copy()
    if sub.empty:
        return sub
    sub = sub.sort_values("period_end")
    sub["operating_margin"] = sub.apply(
        lambda r: (r["operating_profit"] / r["revenue"] * 100)
        if r["revenue"] not in (None, 0) and pd.notna(r["revenue"]) and pd.notna(r["operating_profit"])
        else None,
        axis=1,
    )
    sub["revenue_growth"] = sub["revenue"].pct_change() * 100
    sub["profit_growth"] = sub["operating_profit"].pct_change() * 100
    return sub


def get_financials(
    security_id: int, code: str, force: bool = False
) -> dict:
    """Return ``{available, source, annual, quarter, raw}`` for a security.

    Hits the provider only when the cache is stale (or ``force``). Korean names
    without a DART key come back ``available=False`` (UI shows a banner).
    """
    source = None
    if force or not _is_fresh(security_id):
        ticker = normalize(code)
        res = fetch_financials(ticker)
        source = res.source
        if res.available and res.df is not None and not res.df.empty:
            repo.upsert_financials(security_id, res.df.to_dict("records"), res.source)

    raw = repo.get_financials(security_id)
    available = not raw.empty
    return {
        "available": available,
        "source": source,
        "raw": raw,
        "annual": _shape(raw, "annual") if available else raw,
        "quarter": _shape(raw, "quarter") if available else raw,
    }
