"""OpenDART fundamentals provider — Korean revenue + operating profit.

Requires an OpenDART API key (free: https://opendart.fss.or.kr/). Annual figures
come straight from the annual report; quarterly figures are *de-cumulated* from
OpenDART's year-to-date cumulative reports (Q2 = H1 − Q1, etc.).

This provider can only be exercised live (key + network), so every step is
defensively wrapped — any failure yields an empty result and the UI degrades to
"fundamentals unavailable" rather than crashing.
"""
from __future__ import annotations

from datetime import date

import pandas as pd

from core.tickers import TickerInfo

from .base import FinancialsResult, FundamentalsProvider

_REVENUE_NAMES = ("매출액", "수익(매출액)", "영업수익", "매출")
_OP_NAMES = ("영업이익", "영업이익(손실)")

# reprt_code -> (quarter-end MM-DD, cumulative-through-quarter index)
_QUARTER_REPORTS = [
    ("11013", "03-31"),  # Q1
    ("11012", "06-30"),  # half-year (cumulative through Q2)
    ("11014", "09-30"),  # Q3 (cumulative through Q3)
    ("11011", "12-31"),  # annual (cumulative through Q4)
]


def _to_float(s) -> float | None:
    if s is None:
        return None
    txt = str(s).replace(",", "").strip()
    if txt in ("", "-"):
        return None
    try:
        return float(txt)
    except (TypeError, ValueError):
        return None


def _pick(fs: pd.DataFrame, names) -> float | None:
    """First ``thstrm_amount`` whose account name matches and is an IS/CIS line."""
    if fs is None or len(fs) == 0 or "account_nm" not in fs.columns:
        return None
    for _, row in fs.iterrows():
        acct = str(row.get("account_nm", "")).strip()
        sj = str(row.get("sj_div", "")).strip().upper()
        if acct in names and sj in ("IS", "CIS", ""):
            return _to_float(row.get("thstrm_amount"))
    # fallback: ignore statement division if exact account name matched nowhere
    for _, row in fs.iterrows():
        if str(row.get("account_nm", "")).strip() in names:
            return _to_float(row.get("thstrm_amount"))
    return None


class DartFundamentalsProvider(FundamentalsProvider):
    name = "dart"

    def __init__(self, api_key: str):
        self.api_key = api_key

    def fetch_financials(self, t: TickerInfo) -> FinancialsResult:
        import OpenDartReader

        dart = OpenDartReader(self.api_key)
        this_year = date.today().year
        years = list(range(this_year, this_year - 5, -1))

        rows: list[dict] = []
        for y in years:
            rows += self._annual(dart, t.code, y)
        for y in years[:2]:  # de-cumulated quarters for the two most recent years
            rows += self._quarterly(dart, t.code, y)

        df = pd.DataFrame(
            rows, columns=["period_end", "period_type", "revenue", "operating_profit"]
        )
        if not df.empty:
            df = df.drop_duplicates(subset=["period_end", "period_type"], keep="first")
        return FinancialsResult(df=df, source=self.name, available=not df.empty)

    def _annual(self, dart, code: str, year: int) -> list[dict]:
        try:
            fs = dart.finstate(code, year, reprt_code="11011")
        except Exception:
            return []
        rev, op = _pick(fs, _REVENUE_NAMES), _pick(fs, _OP_NAMES)
        if rev is None and op is None:
            return []
        return [{"period_end": f"{year}-12-31", "period_type": "annual",
                 "revenue": rev, "operating_profit": op}]

    def _quarterly(self, dart, code: str, year: int) -> list[dict]:
        cumulative: list[tuple[str, float | None, float | None]] = []
        for reprt_code, mmdd in _QUARTER_REPORTS:
            try:
                fs = dart.finstate(code, year, reprt_code=reprt_code)
            except Exception:
                fs = None
            rev = _pick(fs, _REVENUE_NAMES) if fs is not None else None
            op = _pick(fs, _OP_NAMES) if fs is not None else None
            cumulative.append((mmdd, rev, op))

        out: list[dict] = []
        prev_rev, prev_op = 0.0, 0.0
        for mmdd, cum_rev, cum_op in cumulative:
            if cum_rev is None and cum_op is None:
                # gap in cumulative chain — can't de-cumulate further reliably
                break
            q_rev = (cum_rev - prev_rev) if cum_rev is not None else None
            q_op = (cum_op - prev_op) if cum_op is not None else None
            out.append({"period_end": f"{year}-{mmdd}", "period_type": "quarter",
                        "revenue": q_rev, "operating_profit": q_op})
            prev_rev = cum_rev if cum_rev is not None else prev_rev
            prev_op = cum_op if cum_op is not None else prev_op
        return out
