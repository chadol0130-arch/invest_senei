"""Tests for brokerage trade-history parsing + FIFO import."""
import io

from core import ingest_trades
from core.db import repo

# Korean 매매내역 export: date / code (apostrophe-guarded) / side / qty / price
_CSV = (
    "거래일자,종목코드,종목명,매매구분,수량,단가\n"
    "2026-01-05,'005930,삼성전자,매수,10,\"60,000\"\n"
    "2026-01-06,'005930,삼성전자,매수,5,\"62,000\"\n"
    "2026-02-05,'005930,삼성전자,매도,10,\"90,000\"\n"
)


def test_parse_trades_csv_cp949():
    rows = ingest_trades.parse_trades_file(io.BytesIO(_CSV.encode("cp949")), "x.csv")
    assert [r.side for r in rows] == ["buy", "buy", "sell"]
    assert rows[0].code == "005930"
    assert rows[0].name == "삼성전자"
    assert rows[0].qty == 10
    assert rows[0].price == 60000.0
    assert rows[0].date == "2026-01-05"


def test_parse_side_variants():
    csv = (
        "일자,종목코드,구분,단가\n"
        "20260105,AAPL,현금매수,100\n"
        "2026/02/05,AAPL,현금매도,150\n"
    )
    rows = ingest_trades.parse_trades_file(io.BytesIO(csv.encode("utf-8")), "x.csv")
    assert [r.side for r in rows] == ["buy", "sell"]
    assert rows[0].date == "2026-01-05" and rows[1].date == "2026-02-05"


def test_import_trades_fifo(fresh_db):
    rows = ingest_trades.parse_trades_file(io.BytesIO(_CSV.encode("utf-8")), "x.csv")
    results = ingest_trades.import_trades(rows)
    assert len(results) == 3

    all_t = repo.list_trades()
    assert len(all_t) == 2  # two buys inserted
    closed = [t for t in all_t if t["status"] == "closed"]
    assert len(closed) == 1
    # FIFO: the earliest buy (60,000) is the lot that got closed → +50%
    assert closed[0]["entry_price"] == 60000.0
    assert abs(closed[0]["realized_pct"] - 50.0) < 1e-6


def test_import_sell_without_open_warns(fresh_db):
    csv = "거래일자,종목코드,매매구분,수량,단가\n2026-02-05,AAPL,매도,1,100\n"
    rows = ingest_trades.parse_trades_file(io.BytesIO(csv.encode("utf-8")), "x.csv")
    results = ingest_trades.import_trades(rows)
    assert repo.list_trades() == []  # nothing to close, nothing created
    assert "매칭 실패" in results[0]["status"]


def test_non_trade_rows_skipped():
    # A dividend/deposit row (no buy/sell) and a blank line are ignored
    csv = (
        "거래일자,종목코드,매매구분,수량,단가\n"
        "2026-01-05,005930,배당금,0,0\n"
        "2026-01-06,005930,매수,10,60000\n"
    )
    rows = ingest_trades.parse_trades_file(io.BytesIO(csv.encode("utf-8")), "x.csv")
    assert [r.side for r in rows] == ["buy"]
