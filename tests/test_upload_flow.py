"""Tests for the shared upload pipeline (dedup + commit orchestration)."""
from core import upload_flow
from core.db import repo


def test_dedup_rows_drops_prior(fresh_db):
    s1 = repo.create_session("s1", "2026-07-01", None)
    sid = repo.upsert_security("005930", "삼성", "KR", "005930.KS", "x")
    repo.add_candidate(s1, sid)

    rows = [("005930", "삼성", "x"), ("AAPL", "애플", None), ("000660", "하이닉스", None)]
    new_rows, removed = upload_flow.dedup_rows(rows)
    assert removed == 1
    assert [r[0] for r in new_rows] == ["AAPL", "000660"]


def test_commit_upload_orchestrates(monkeypatch, fresh_db):
    seen = {}

    def fake_ingest(rows, label, date, source, cb):
        seen["rows"] = rows
        seen["date"] = date
        return 42, [{"status": "ok"}]

    monkeypatch.setattr(upload_flow.ingest, "ingest_universe", fake_ingest)
    monkeypatch.setattr(upload_flow.sectors, "fill_session_sectors", lambda sid, cb: (3, 5))

    sid, results, filled, attempted = upload_flow.commit_upload(
        [("AAPL", "애플", None)], "라벨", "2026-07-05", "f.csv"
    )
    assert sid == 42 and filled == 3 and attempted == 5
    assert seen["rows"] == [("AAPL", "애플", None)] and seen["date"] == "2026-07-05"
