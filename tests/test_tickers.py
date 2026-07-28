"""Offline tests for ticker normalisation / market detection."""
from core.tickers import Market, detect_market, normalize


def test_detect_market_kr_six_digit():
    assert detect_market("005930") is Market.KR
    assert detect_market("035720") is Market.KR


def test_detect_market_kr_short_numeric():
    # spreadsheets often drop leading zeros (5930 -> should still be KR)
    assert detect_market("5930") is Market.KR


def test_detect_market_us_alpha():
    assert detect_market("AAPL") is Market.US
    assert detect_market("brk.b") is Market.US


def test_detect_market_kr_suffixed():
    assert detect_market("005930.KS") is Market.KR
    assert detect_market("035720.KQ") is Market.KR


def test_normalize_kr_zero_pads():
    t = normalize("5930")
    assert t.code == "005930"
    assert t.market is Market.KR
    assert t.fdr_symbol == "005930"
    assert t.yf_symbol == "005930.KS"


def test_normalize_kr_full_code():
    t = normalize("005930")
    assert t.code == "005930"
    assert t.yf_symbol == "005930.KS"


def test_normalize_kr_suffixed_preserves_segment():
    t = normalize("035720.KQ")
    assert t.code == "035720"
    assert t.market is Market.KR
    assert t.yf_symbol == "035720.KQ"


def test_normalize_us_uppercases():
    t = normalize(" aapl ")
    assert t.code == "AAPL"
    assert t.market is Market.US
    assert t.fdr_symbol == "AAPL"
    assert t.yf_symbol == "AAPL"


def test_normalize_us_dotted_symbol():
    t = normalize("BRK.B")
    assert t.market is Market.US
    assert t.code == "BRK.B"
    assert t.yf_symbol == "BRK-B"  # yfinance uses dash form


def test_kiwoom_a_prefix_is_kr():
    # Kiwoom exports Korean codes as A005930 (often with an Excel-guard quote)
    assert detect_market("A005930") is Market.KR
    assert detect_market("'A005930") is Market.KR
    t = normalize("'A005930")
    assert t.code == "005930"
    assert t.market is Market.KR
    assert t.yf_symbol == "005930.KS"


def test_kiwoom_full_code_prefixes():
    kp = normalize("KP005930")
    assert kp.market is Market.KR and kp.code == "005930" and kp.yf_symbol == "005930.KS"
    kq = normalize("KQ035720")
    assert kq.market is Market.KR and kq.code == "035720" and kq.yf_symbol == "035720.KQ"


def test_us_ticker_starting_with_a_not_kr():
    # Plain US tickers that merely start with A must stay US
    assert detect_market("AAPL") is Market.US
    assert detect_market("A") is Market.US  # Agilent
    t = normalize("AMAT")
    assert t.market is Market.US and t.code == "AMAT"
