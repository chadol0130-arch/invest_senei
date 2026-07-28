"""Offline tests for whole-journal coaching (metrics, parsing, mocked LLM)."""
from core import coaching, trades
from core.db import repo


def _seed_trades():
    # 1 win (+30%, 59d), 1 small loss (-5%, 10d), 1 big loss (-20%, 4d)
    trades.add_trade("AAA", "Alpha", entry_date="2026-01-01", entry_price=100,
                     exit_date="2026-03-01", exit_price=130, thesis="돌파 매수")
    trades.add_trade("BBB", "Beta", entry_date="2026-01-01", entry_price=100,
                     exit_date="2026-01-11", exit_price=95)
    trades.add_trade("CCC", "Gamma", entry_date="2026-01-01", entry_price=100,
                     exit_date="2026-01-05", exit_price=80)


def test_compute_metrics(fresh_db):
    _seed_trades()
    m = coaching.compute_metrics(repo.list_trades())
    assert m["n_closed"] == 3
    assert abs(m["avg_gain"] - 30) < 1e-6
    assert abs(m["avg_loss"] - (-12.5)) < 1e-6      # avg(-5, -20)
    assert abs(m["win_loss_ratio"] - 2.4) < 1e-6    # 30 / 12.5
    assert m["n_big_losses"] == 1                    # only the -20% breaches -8%
    assert abs(m["largest_loss"] - (-20)) < 1e-6 and abs(m["largest_win"] - 30) < 1e-6
    assert m["avg_hold_win"] == 59
    assert m["avg_hold_loss"] == 7                    # avg(10, 4)
    assert m["thesis_rate"] is not None


def test_build_journal_context_mentions_breach(fresh_db):
    _seed_trades()
    ctx, n_closed = coaching.build_journal_context()
    assert n_closed == 3
    assert "-8% 초과 손실" in ctx
    assert "청산 매매 내역" in ctx
    assert "AAA" in ctx and "CCC" in ctx


def test_position_pct_in_context(fresh_db):
    # 10 shares @100 = 1,000 notional; on a 10,000 account → 10% entry weight
    trades.add_trade("AAA", "Alpha", entry_date="2026-01-01", entry_price=100, qty=10,
                     exit_date="2026-02-01", exit_price=120)
    ctx, _ = coaching.build_journal_context(account_kr=0, account_us=10_000)
    assert "포지션 사이징" in ctx
    assert "진입비중%" in ctx          # table column present
    assert "10.0" in ctx               # 10% entry weight computed
    # Without an account size, entry weight cannot be computed
    ctx2, _ = coaching.build_journal_context()
    assert "계좌 규모 미입력" in ctx2


def test_build_journal_context_empty(fresh_db):
    ctx, n_closed = coaching.build_journal_context()
    assert n_closed == 0
    assert "청산된 매매가 없습니다" in ctx


def test_extract_suggested_principles():
    report = (
        "## 개선 액션 플랜\n1. 손절을 지켜라\n\n"
        "## 제안 원칙\n"
        "- [risk] 손절은 -7~8%에서 예외 없이 실행한다\n"
        "- [entry] 피벗 5% 이내에서만 진입하고 10% 이상 추격하지 않는다\n"
        "- [잡음] 카테고리가 이상하면 psychology로 처리\n"
        "\n## 총평\n- 여기는 파싱되면 안 됨\n- [risk] 이 줄은 다른 섹션이라 무시\n"
    )
    got = coaching.extract_suggested_principles(report)
    assert ("risk", "손절은 -7~8%에서 예외 없이 실행한다") in got
    assert ("entry", "피벗 5% 이내에서만 진입하고 10% 이상 추격하지 않는다") in got
    assert ("psychology", "카테고리가 이상하면 psychology로 처리") in got
    assert len(got) == 3  # the line under ## 총평 is not captured


def test_run_coach_uses_llm(monkeypatch, fresh_db):
    captured = {}

    def fake_call(system, user, provider, max_tokens=2048, timeout_s=None):
        captured["max_tokens"] = max_tokens
        captured["timeout_s"] = timeout_s
        captured["system"] = system
        return "## 총평\n- 코칭 결과"

    monkeypatch.setattr(coaching.agents, "resolve_provider", lambda: "api")
    monkeypatch.setattr(coaching.agents, "_call_llm", fake_call)

    out = coaching.run_coach("minervini", "컨텍스트 본문")
    assert out == "## 총평\n- 코칭 결과"
    assert captured["max_tokens"] == coaching.COACH_MAX_TOKENS
    assert captured["timeout_s"] == coaching.COACH_TIMEOUT_S
    assert "미너비니" in captured["system"]


def test_run_coach_without_provider(monkeypatch):
    monkeypatch.setattr(coaching.agents, "resolve_provider", lambda: None)
    try:
        coaching.run_coach("ryan", "ctx")
        assert False, "expected RuntimeError"
    except RuntimeError as e:
        assert "LLM" in str(e)


def test_coaching_report_persistence(fresh_db):
    rid = repo.add_coaching_report("minervini", "claude-x", "## 총평\n- ok", 3)
    assert rid > 0
    rows = repo.list_coaching_reports()
    assert rows[0]["persona"] == "minervini" and rows[0]["n_trades"] == 3
