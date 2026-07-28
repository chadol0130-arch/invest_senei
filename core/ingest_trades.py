"""Trade-history file import: brokerage 거래내역/매매내역 CSV·Excel → trades.

Reuses the robust decoding + Excel-guard cleaning + header detection from
``core.ingest``. Each row becomes a ``TradeRow`` (date, code, side, qty, price).
On import, buys open a trade and sells FIFO-match the earliest open trade for
that security and close it (realized % computed). Per-row status is reported;
nothing is fatal, so a partial/odd file still imports what it can.

Works best when the file has a 종목코드 column; a names-only export may misparse
Korean names into tickers — those rows are reported and can be fixed in the
editable journal table.
"""
from __future__ import annotations

import io
import re
from dataclasses import dataclass
from typing import Callable, Optional

import pandas as pd

from core import trades as trades_svc
from core.db import repo
from core.ingest import _clean_cell, _decode, _read_bytes
from core.tickers import normalize

_DATE_HEADERS = ("거래일자", "체결일", "체결일자", "매매일자", "거래일", "일자", "date")
_CODE_HEADERS = ("종목코드", "종목번호", "코드", "ticker", "symbol", "code")
_NAME_HEADERS = ("종목명", "회사명", "종목", "name")
_SIDE_HEADERS = ("매매구분", "거래구분", "매도매수구분", "매매유형", "구분", "side", "type")
_QTY_HEADERS = ("수량", "체결수량", "거래수량", "주문수량", "qty", "quantity")
_PRICE_HEADERS = ("단가", "체결가", "체결단가", "거래단가", "매매단가", "체결가격", "price")

_BUY_TOKENS = ("매수", "매입", "buy")
_SELL_TOKENS = ("매도", "매각", "sell")
_HEADER_SCAN_LINES = 10

ProgressCb = Optional[Callable[[int, int, str, str], None]]


@dataclass
class TradeRow:
    date: str              # ISO YYYY-MM-DD ("" if unparseable)
    code: str              # normalized canonical code
    name: Optional[str]
    side: str              # "buy" | "sell"
    qty: Optional[float]
    price: Optional[float]
    raw_side: str = ""


# --- cell coercion -----------------------------------------------------------
def _to_iso_date(value) -> str:
    s = _clean_cell(value)
    digits = re.sub(r"[^0-9]", "", s)
    if len(digits) == 8:
        return f"{digits[:4]}-{digits[4:6]}-{digits[6:]}"
    parts = re.split(r"[-/.]", s)
    if len(parts) == 3 and all(p.strip().isdigit() for p in parts):
        y, m, d = parts
        return f"{int(y):04d}-{int(m):02d}-{int(d):02d}"
    return s


def _to_side(value) -> str:
    v = _clean_cell(value).lower()
    if any(tok in v for tok in _SELL_TOKENS):
        return "sell"
    if any(tok in v for tok in _BUY_TOKENS):
        return "buy"
    return ""


def _to_float(value) -> Optional[float]:
    v = _clean_cell(value).replace(",", "")
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


# --- parsing -----------------------------------------------------------------
def _col(df: pd.DataFrame, headers) -> Optional[str]:
    lower = {str(c).strip().lower(): c for c in df.columns}
    for h in headers:
        if h.lower() in lower:
            return lower[h.lower()]
    return None


def _find_trade_header(lines: list[str]) -> Optional[int]:
    keys = {h.lower() for h in (*_DATE_HEADERS, *_SIDE_HEADERS, *_CODE_HEADERS)}
    for i, line in enumerate(lines[:_HEADER_SCAN_LINES]):
        cells = {_clean_cell(c).lower() for c in line.split(",")}
        if cells & keys:
            return i
    return None


def _rows_from_df(df: pd.DataFrame) -> list[TradeRow]:
    dcol = _col(df, _DATE_HEADERS)
    ccol = _col(df, _CODE_HEADERS)
    ncol = _col(df, _NAME_HEADERS)
    scol = _col(df, _SIDE_HEADERS)
    qcol = _col(df, _QTY_HEADERS)
    pcol = _col(df, _PRICE_HEADERS)

    out: list[TradeRow] = []
    for _, row in df.iterrows():
        ticker_src = ""
        if ccol is not None:
            ticker_src = _clean_cell(row[ccol])
        if not ticker_src and ncol is not None:
            ticker_src = _clean_cell(row[ncol])
        if not ticker_src or "=" in ticker_src:
            continue  # blank / preamble junk
        side = _to_side(row[scol]) if scol is not None else ""
        if not side:
            continue  # not a buy/sell row (e.g. dividend, deposit)
        t = normalize(ticker_src)
        name = _clean_cell(row[ncol]) if ncol is not None else ""
        out.append(TradeRow(
            date=_to_iso_date(row[dcol]) if dcol is not None else "",
            code=t.code, name=name or None, side=side,
            qty=_to_float(row[qcol]) if qcol is not None else None,
            price=_to_float(row[pcol]) if pcol is not None else None,
            raw_side=_clean_cell(row[scol]) if scol is not None else "",
        ))
    return out


def parse_trades_file(file, filename: str = "") -> list[TradeRow]:
    """Parse an uploaded brokerage trade-history CSV/Excel into TradeRows."""
    name = (filename or getattr(file, "name", "") or "").lower()
    data = _read_bytes(file)
    if name.endswith((".xlsx", ".xls")):
        df = pd.read_excel(io.BytesIO(data), dtype=str).fillna("")
    else:
        lines = _decode(data).splitlines()
        idx = _find_trade_header(lines)
        body = "\n".join(lines[idx:]) if idx is not None else "\n".join(
            ln for ln in lines if "," in ln
        )
        df = pd.read_csv(io.StringIO(body), dtype=str).fillna("")
    return _rows_from_df(df)


# --- import ------------------------------------------------------------------
_FILE_SOURCE = "file"


def _earliest_open_for_code(code: str) -> Optional[dict]:
    opens = [t for t in repo.list_trades(status="open") if t["code"] == code]
    if not opens:
        return None
    return min(opens, key=lambda t: (t["entry_date"] or "", t["trade_id"]))


def _row_key(r: TradeRow, seen) -> str:
    """Content-derived dedup key. Identical fills within one file get distinct
    occurrence suffixes (#1, #2…), while re-importing the same file — or a
    cumulative statement containing the same rows — is skipped."""
    base = f"{r.date}|{r.code}|{r.side}|{r.qty}|{r.price}"
    seen[base] += 1
    return f"{base}#{seen[base]}"


def import_trades(rows, progress_cb: ProgressCb = None) -> list[dict]:
    """Apply parsed rows: buys open trades, sells FIFO-close the earliest open.

    Quantity is not split — a sell closes the whole earliest open lot for that
    security (MVP). Idempotent: every applied row is recorded in
    ``imported_orders`` (source="file"), so re-importing the same file (or an
    overlapping cumulative export) never duplicates trades. Returns a per-row
    status list for the UI.
    """
    from collections import Counter

    rows = list(rows)
    seen: Counter = Counter()
    results: list[dict] = []
    total = len(rows)
    for i, r in enumerate(rows):
        status = ""
        try:
            if r.price is None or not r.date:
                status = "건너뜀 (날짜/단가 없음)"
            else:
                key = _row_key(r, seen)
                if repo.is_order_imported(_FILE_SOURCE, key):
                    status = "이미 반영됨 (건너뜀)"
                elif r.side == "buy":
                    tid = trades_svc.add_trade(
                        r.code, r.name, entry_date=r.date, entry_price=r.price,
                        qty=r.qty, thesis="[파일 가져오기]",
                    )
                    try:
                        repo.mark_order_imported(_FILE_SOURCE, key, tid)
                    except Exception:
                        repo.delete_trade(tid)  # never leave an unmarked insert
                        raise
                    status = "매수 기록"
                elif r.side == "sell":
                    open_t = _earliest_open_for_code(r.code)
                    if open_t is None:
                        # Not marked: once the matching buy is imported later,
                        # re-importing this file will apply the sell.
                        status = "매도 매칭 실패 (open 포지션 없음)"
                    else:
                        realized = trades_svc.recompute_realized(open_t["entry_price"], r.price)
                        repo.close_trade(open_t["trade_id"], r.date, r.price, realized)
                        repo.mark_order_imported(_FILE_SOURCE, key, open_t["trade_id"])
                        status = f"매도 청산 ({realized:+.1f}%)" if realized is not None else "매도 청산"
        except Exception as e:  # noqa: BLE001 - record and continue
            status = f"error: {type(e).__name__}: {e}"
        results.append({"date": r.date, "code": r.code, "side": r.side, "status": status})
        if progress_cb:
            progress_cb(i + 1, total, r.code, status)
    return results
