"""Tests for screening decision helpers."""
from core import screening
from core.db import repo


def _candidate(session_id, code, decision="undecided"):
    sid = repo.upsert_security(code, code, "US", code, "sector")
    cid = repo.add_candidate(session_id, sid)
    if decision != "undecided":
        repo.set_decision(cid, decision)
    return cid


def test_collect_unselected_as_watch_only_touches_undecided(fresh_db):
    session_id = repo.create_session("t", "2026-02-27", None)
    c_sel = _candidate(session_id, "AAA", "selected")
    c_pass = _candidate(session_id, "BBB", "passed")
    c_watch = _candidate(session_id, "CCC", "watch")
    c_undecided = _candidate(session_id, "DDD", "undecided")

    changed = screening.collect_unselected_as_watch(session_id)

    assert changed == 1  # only the undecided one moved
    assert repo.get_candidate(c_undecided)["decision"] == "watch"
    # explicit decisions are preserved — nothing else clobbered
    assert repo.get_candidate(c_sel)["decision"] == "selected"
    assert repo.get_candidate(c_pass)["decision"] == "passed"
    assert repo.get_candidate(c_watch)["decision"] == "watch"


def test_prior_candidate_codes(fresh_db):
    s1 = repo.create_session("s1", "2026-01-01", None)
    sid = repo.upsert_security("005930", "삼성", "KR", "005930.KS", "x")
    repo.add_candidate(s1, sid)
    codes = screening.prior_candidate_codes()
    assert "005930" in codes and "AAPL" not in codes


def test_collect_unselected_as_watch_noop_when_none_undecided(fresh_db):
    session_id = repo.create_session("t", "2026-02-27", None)
    _candidate(session_id, "AAA", "selected")
    _candidate(session_id, "BBB", "passed")
    assert screening.collect_unselected_as_watch(session_id) == 0
