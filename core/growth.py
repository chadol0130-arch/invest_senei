"""Consecutive-growth (연속 상승) analysis for revenue & operating profit.

Pure functions over chronological value lists (oldest → newest), plus a
session-level helper that reads cached quarterly financials offline. Basis:
- QoQ (직전 분기 대비): compare each period to the previous one (lag 1).
- YoY (전년 동기 대비): compare each quarter to 4 quarters earlier (lag 4).
"""
from __future__ import annotations

import pandas as pd

from core.db import repo


def lag_for(period_type: str, basis: str) -> int:
    """Comparison lag: quarterly YoY uses 4, everything else 1."""
    return 4 if (period_type == "quarter" and basis == "YoY") else 1


def _up(values: list, i: int, lag: int) -> bool:
    j = i - lag
    if j < 0:
        return False
    a, b = values[i], values[j]
    return a is not None and b is not None and a > b


def running_streaks(values: list, lag: int) -> list[int]:
    """Per-position length of the consecutive-increase run ending there
    (resets to 0 on any non-increase). Last element = current trailing streak."""
    out = [0] * len(values)
    for i in range(len(values)):
        out[i] = (out[i - 1] + 1) if (i > 0 and _up(values, i, lag)) else (1 if _up(values, i, lag) else 0)
    return out


def _trailing(values: list, lag: int) -> int:
    rs = running_streaks(values, lag)
    return rs[-1] if rs else 0


def _trailing_both(rev: list, op: list, lag: int) -> int:
    n = len(rev)
    streak, i = 0, n - 1
    while i - lag >= 0:
        if _up(rev, i, lag) and _up(op, i, lag):
            streak += 1
            i -= 1
        else:
            break
    return streak


def streaks(rev: list, op: list, lag: int) -> dict:
    """Current trailing consecutive-up counts for revenue, op, and both-at-once."""
    return {"rev": _trailing(rev, lag), "op": _trailing(op, lag),
            "both": _trailing_both(rev, op, lag)}


def shade_css(streak: int) -> str:
    """Cell/row CSS by streak length: 2 → light green, 3+ → dark green."""
    if streak >= 3:
        return "background-color:#2e7d32; color:white"
    if streak >= 2:
        return "background-color:#a5d6a7"
    return ""


def _col_list(series) -> list:
    return [None if pd.isna(x) else x for x in series.tolist()]


def session_streaks(session_id: int, basis: str = "QoQ") -> list[dict]:
    """Per-candidate trailing quarterly streaks from CACHED financials (offline).
    Candidates without cached quarterly financials are skipped."""
    lag = lag_for("quarter", basis)
    out: list[dict] = []
    for c in repo.list_candidates(session_id):
        q = repo.get_financials(c["security_id"], "quarter")
        if q is None or q.empty:
            continue
        q = q.sort_values("period_end")
        s = streaks(_col_list(q["revenue"]), _col_list(q["operating_profit"]), lag)
        out.append({"security_id": c["security_id"], "code": c["code"],
                    "name": c["name"], "market": c["market"], **s})
    return out
