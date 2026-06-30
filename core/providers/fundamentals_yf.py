"""yfinance fundamentals provider — US income statement (revenue + op income).

Reads annual (``income_stmt``) and quarterly (``quarterly_income_stmt``) frames,
which yfinance returns with line items as the index and period-end Timestamps as
columns. Both frames are fragile (labels shift, occasional empty results), so
everything is guarded and missing values map to None.
"""
from __future__ import annotations

import pandas as pd

from core.tickers import TickerInfo

from .base import FinancialsResult, FundamentalsProvider

_REVENUE_LABELS = ("Total Revenue", "TotalRevenue", "Operating Revenue", "Revenue")
_OP_LABELS = (
    "Operating Income",
    "OperatingIncome",
    "Total Operating Income As Reported",
    "Operating Income Or Loss",
)


def _row_for(stmt: pd.DataFrame, labels) -> pd.Series | None:
    idx_lower = {str(i).strip().lower(): i for i in stmt.index}
    for lab in labels:
        key = lab.strip().lower()
        if key in idx_lower:
            return stmt.loc[idx_lower[key]]
    return None


def _val(row: pd.Series | None, col) -> float | None:
    if row is None:
        return None
    try:
        v = row[col]
    except Exception:
        return None
    if v is None or (isinstance(v, float) and v != v):  # NaN
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


class YfFundamentalsProvider(FundamentalsProvider):
    name = "yfinance"

    def fetch_financials(self, t: TickerInfo) -> FinancialsResult:
        import yfinance as yf

        ticker = yf.Ticker(t.yf_symbol)
        rows: list[dict] = []
        rows += self._extract(ticker, "annual")
        rows += self._extract(ticker, "quarter")
        df = pd.DataFrame(
            rows, columns=["period_end", "period_type", "revenue", "operating_profit"]
        )
        return FinancialsResult(df=df, source=self.name, available=not df.empty)

    def _extract(self, ticker, period_type: str) -> list[dict]:
        try:
            stmt = ticker.income_stmt if period_type == "annual" else ticker.quarterly_income_stmt
        except Exception:
            return []
        if stmt is None or getattr(stmt, "empty", True):
            return []
        revenue = _row_for(stmt, _REVENUE_LABELS)
        op = _row_for(stmt, _OP_LABELS)
        out = []
        for col in stmt.columns:
            try:
                period_end = pd.Timestamp(col).date().isoformat()
            except Exception:
                continue
            rev_v, op_v = _val(revenue, col), _val(op, col)
            if rev_v is None and op_v is None:
                continue
            out.append(
                {"period_end": period_end, "period_type": period_type,
                 "revenue": rev_v, "operating_profit": op_v}
            )
        return out
