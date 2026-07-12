"""Tests for universe-CSV parsing, including Korean brokerage HTS exports."""
import io

import pandas as pd

from core.ingest import parse_universe_csv, parse_universe_file
from core.tickers import Market, normalize

# Mirrors the real HTS export: Version preamble, CP949 encoding, apostrophe
# tickers, Korean names, quoted numerics and an empty header cell.
_HTS_TEXT = (
    "Version=1.0\n"
    "풀 코드,종목코드,종목명,현재가,전일대비,,등락율,거래량,시가,고가,저가,업종\n"
    "NABDL,'BDL,플래니건스,\"43.7000\",▼,\"-0.3300\",\"-0.75%\",\"11,197\","
    "\"46.8000\",\"46.8000\",\"43.7000\",레스토랑\n"
    "NDACMR,'ACMR,ACM 리서치,\"97.7700\",▼,\"-19.3900\",\"-16.55%\",\"2,944,320\","
    "\"116.6500\",\"116.6500\",\"94.7200\",반도체\n"
    "NYTSM,'TSM,TSMC(ADR),\"434.1600\",▼,\"-10.0700\",\"-2.27%\",\"18,424,815\","
    "\"450.5400\",\"461.4700\",\"429.5000\",반도체\n"
)


def test_hts_export_cp949():
    rows = parse_universe_csv(io.BytesIO(_HTS_TEXT.encode("cp949")))
    assert rows == [
        ("BDL", "플래니건스", "레스토랑"),
        ("ACMR", "ACM 리서치", "반도체"),
        ("TSM", "TSMC(ADR)", "반도체"),
    ]


def test_hts_export_utf8_variant():
    rows = parse_universe_csv(io.BytesIO(_HTS_TEXT.encode("utf-8")))
    assert [r[0] for r in rows] == ["BDL", "ACMR", "TSM"]


def test_plain_ticker_name_csv():
    data = "ticker,name\n005930,삼성전자\nAAPL,Apple\n".encode("utf-8")
    rows = parse_universe_csv(io.BytesIO(data))
    assert rows == [("005930", "삼성전자", None), ("AAPL", "Apple", None)]


def test_headerless_csv():
    data = "005930,삼성전자\nAAPL,Apple\n".encode("utf-8")
    rows = parse_universe_csv(io.BytesIO(data))
    assert rows == [("005930", "삼성전자", None), ("AAPL", "Apple", None)]


def test_headerless_with_preamble():
    data = "Version=1.0\n005930,삼성전자\nAAPL,Apple\n".encode("cp949")
    rows = parse_universe_csv(io.BytesIO(data))
    assert rows == [("005930", "삼성전자", None), ("AAPL", "Apple", None)]


def test_parse_excel_file(tmp_path):
    df = pd.DataFrame({"종목코드": ["005930", "AAPL"], "종목명": ["삼성전자", "애플"],
                       "업종": ["반도체", "IT"]})
    path = tmp_path / "universe.xlsx"
    df.to_excel(path, index=False)
    rows = parse_universe_file(path, "universe.xlsx")
    assert rows == [("005930", "삼성전자", "반도체"), ("AAPL", "애플", "IT")]


def test_parse_excel_with_title_row(tmp_path):
    # A title/preamble row above the real header (common in broker Excel exports)
    frame = pd.DataFrame([
        ["조건검색 결과", "", ""],
        ["종목코드", "종목명", "업종"],
        ["005930", "삼성전자", "반도체"],
        ["AAPL", "애플", "IT"],
    ])
    path = tmp_path / "kiwoom.xlsx"
    frame.to_excel(path, index=False, header=False)
    rows = parse_universe_file(path, "kiwoom.xlsx")
    assert rows == [("005930", "삼성전자", "반도체"), ("AAPL", "애플", "IT")]


def test_parse_file_csv_fallback():
    data = io.BytesIO("ticker,name\n005930,삼성전자\n".encode("utf-8"))
    assert parse_universe_file(data, "x.csv") == [("005930", "삼성전자", None)]


def test_sector_column_captured():
    data = "종목코드,종목명,업종\n005930,삼성전자,반도체\nAAPL,애플,IT\n".encode("utf-8")
    rows = parse_universe_csv(io.BytesIO(data))
    assert rows == [("005930", "삼성전자", "반도체"), ("AAPL", "애플", "IT")]


def test_hts_kr_ticker_apostrophe():
    data = (
        "Version=1.0\n"
        "풀 코드,종목코드,종목명,현재가\n"
        "KP005930,'005930,삼성전자,\"61,000\"\n"
    ).encode("cp949")
    rows = parse_universe_csv(io.BytesIO(data))
    assert rows == [("005930", "삼성전자", None)]
    t = normalize(rows[0][0])
    assert t.market is Market.KR
    assert t.code == "005930"


def test_normalize_strips_apostrophe():
    t = normalize("'BDL")
    assert t.code == "BDL"
    assert t.market is Market.US
    t2 = normalize("'005930")
    assert t2.code == "005930"
    assert t2.market is Market.KR
