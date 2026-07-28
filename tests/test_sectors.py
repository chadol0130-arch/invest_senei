"""Tests for sector strength, cross-session duplicates, and the timeline."""
import numpy as np
import pandas as pd

from core import sectors
from core.db import repo


def _sec(code, sector, market="KR", start=100, end=120,
         s="2026-01-01", e="2026-04-01"):
    yf = code + (".KS" if code.isdigit() else "")
    sid = repo.upsert_security(code, code, market, yf, sector)
    idx = pd.bdate_range(start=s, end=e)
    base = np.linspace(start, end, len(idx))
    df = pd.DataFrame(
        {"Open": base, "High": base * 1.01, "Low": base * 0.99,
         "Close": base, "Volume": np.full(len(idx), 1e6)},
        index=idx,
    )
    repo.bulk_upsert_ohlcv(sid, df, "syn")
    return sid


def test_recent_return_positive_for_rising(fresh_db):
    sid = _sec("005930", "반도체", start=100, end=200)  # steadily rising
    r = sectors.recent_return(sid, 30)
    assert r is not None and r > 0


def test_sector_strength_sorts_strong_first(fresh_db):
    s1 = repo.create_session("s1", "2026-04-01", None)
    strong = _sec("111111", "AI", start=100, end=220)     # rising hard
    weak = _sec("222222", "조선", start=220, end=100)      # falling
    repo.add_candidate(s1, strong)
    repo.add_candidate(s1, weak)
    rows = sectors.sector_strength(s1, 30)
    assert rows[0]["sector"] == "AI"                       # strongest first
    assert rows[0]["avg_return"] > rows[-1]["avg_return"]
    assert rows[0]["top"] == ["111111"]


def test_missing_sector_becomes_unclassified(fresh_db):
    s1 = repo.create_session("s1", "2026-04-01", None)
    sid = repo.upsert_security("AAPL", "Apple", "US", "AAPL", None)  # no sector
    repo.add_candidate(s1, sid)
    rows = sectors.sector_strength(s1, 30)
    assert rows[0]["sector"] == "미분류"


def test_duplicates_across_sessions(fresh_db):
    a, b, c = _sec("111111", "AI"), _sec("222222", "조선"), _sec("333333", "IT")
    s1 = repo.create_session("s1", "2026-01-01", None)
    repo.add_candidate(s1, a)
    repo.add_candidate(s1, b)
    s2 = repo.create_session("s2", "2026-01-02", None)
    repo.add_candidate(s2, b)   # b repeats from s1 → duplicate
    repo.add_candidate(s2, c)
    assert sectors.duplicate_security_ids(s2) == {b}
    assert sectors.duplicate_info(s2)[b]["session_label"] == "s1"
    assert sectors.duplicate_security_ids(s1) == set()  # earliest session: none


def test_backfill_sectors_fills_missing(monkeypatch, fresh_db):
    # Two securities without a sector, one already classified
    repo.upsert_security("005930", "삼성전자", "KR", "005930.KS", None)
    repo.upsert_security("AAPL", "Apple", "US", "AAPL", None)
    repo.upsert_security("000660", "SK하이닉스", "KR", "000660.KS", "반도체")

    monkeypatch.setattr(sectors, "resolve_sector",
                        lambda code, market, yf=None: {"005930": "전기전자",
                                                       "AAPL": "Technology"}.get(code))
    filled, attempted = sectors.backfill_sectors(only_missing=True)
    assert filled == 2 and attempted == 2  # the pre-classified one is skipped
    by_code = {s["code"]: s for s in repo.list_securities()}
    assert by_code["005930"]["sector"] == "전기전자"
    assert by_code["AAPL"]["sector"] == "Technology"
    assert by_code["000660"]["sector"] == "반도체"  # untouched


def test_fill_session_sectors(monkeypatch, fresh_db):
    s1 = repo.create_session("s1", "2026-01-01", None)
    a = repo.upsert_security("005930", "삼성", "KR", "005930.KS", None)     # missing
    b = repo.upsert_security("000660", "하이닉스", "KR", "000660.KS", "반도체")  # already set
    repo.add_candidate(s1, a)
    repo.add_candidate(s1, b)
    monkeypatch.setattr(sectors, "resolve_sector",
                        lambda code, market, yf=None: "전기전자" if code == "005930" else "X")
    filled, attempted = sectors.fill_session_sectors(s1)
    assert filled == 1 and attempted == 1                 # only the missing one attempted
    assert repo.get_security_by_id(a)["sector"] == "전기전자"
    assert repo.get_security_by_id(b)["sector"] == "반도체"   # untouched


def test_sector_timeline_added_removed_and_buckets(fresh_db):
    a, b, c = _sec("111111", "AI"), _sec("222222", "조선"), _sec("333333", "IT")
    s1 = repo.create_session("s1", "2026-01-01", None)
    repo.add_candidate(s1, a)
    repo.add_candidate(s1, b)
    s2 = repo.create_session("s2", "2026-01-02", None)
    repo.add_candidate(s2, b)
    repo.add_candidate(s2, c)

    tl = sectors.sector_timeline("day")
    assert [r["bucket"] for r in tl] == ["2026-01-01", "2026-01-02"]
    assert tl[1]["added"] == ["333333"] and tl[1]["removed"] == ["111111"]

    # month bucket merges both days into one
    tlm = sectors.sector_timeline("month")
    assert [r["bucket"] for r in tlm] == ["2026-01"]
    assert tlm[0]["n_codes"] == 3
