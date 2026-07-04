"""Tests for the persona-agent layer — no live LLM calls."""
import numpy as np
import pandas as pd

import config
from core import agents
from core.db import repo


# --- verdict parsing ----------------------------------------------------------
def test_parse_verdict_standard():
    text = (
        "VERDICT: 매수적합 / CONFIDENCE: 8/10\n\n"
        "## 핵심 판단\n2단계 상승국면이다.\n"
    )
    verdict, conf, body = agents.parse_verdict(text)
    assert verdict == "매수적합"
    assert conf == 8
    assert body.startswith("## 핵심 판단")
    assert "VERDICT" not in body


def test_parse_verdict_with_leading_noise():
    text = "알겠습니다.\nVERDICT: 회피 / CONFIDENCE: 3/10\n본문"
    verdict, conf, body = agents.parse_verdict(text)
    assert verdict == "회피"
    assert conf == 3


def test_parse_verdict_missing_returns_body():
    verdict, conf, body = agents.parse_verdict("형식을 안 지킨 응답")
    assert verdict is None
    assert conf is None
    assert body == "형식을 안 지킨 응답"


def test_parse_verdict_confidence_clamped():
    verdict, conf, _ = agents.parse_verdict("VERDICT: 관망 / CONFIDENCE: 0/10\nx")
    assert conf == 1


# --- provider resolution --------------------------------------------------------
def test_resolve_provider_prefers_api(monkeypatch):
    monkeypatch.setattr(config, "AGENT_PROVIDER", "auto")
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "sk-test")
    monkeypatch.setattr(agents.shutil, "which", lambda _: "/usr/bin/claude")
    assert agents.resolve_provider() == "api"


def test_resolve_provider_falls_back_to_cli(monkeypatch):
    monkeypatch.setattr(config, "AGENT_PROVIDER", "auto")
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "")
    monkeypatch.setattr(agents.shutil, "which", lambda _: "/usr/bin/claude")
    assert agents.resolve_provider() == "cli"


def test_resolve_provider_none_when_nothing(monkeypatch):
    monkeypatch.setattr(config, "AGENT_PROVIDER", "auto")
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "")
    monkeypatch.setattr(agents.shutil, "which", lambda _: None)
    assert agents.resolve_provider() is None


def test_resolve_provider_forced_cli_without_binary(monkeypatch):
    monkeypatch.setattr(config, "AGENT_PROVIDER", "cli")
    monkeypatch.setattr(agents.shutil, "which", lambda _: None)
    assert agents.resolve_provider() is None


# --- context builder -------------------------------------------------------------
def _seed_security(code="AAPL", name="Apple", market="US"):
    sid = repo.upsert_security(code, name, market, code)
    idx = pd.bdate_range(end=pd.Timestamp("2026-06-26"), periods=300)
    base = np.linspace(100, 200, 300)
    df = pd.DataFrame(
        {"Open": base, "High": base * 1.02, "Low": base * 0.98,
         "Close": base, "Volume": np.full(300, 1e6)},
        index=idx,
    )
    repo.bulk_upsert_ohlcv(sid, df, "synthetic")
    return sid


def test_build_context_includes_key_sections(fresh_db):
    sid = _seed_security()
    ses = repo.create_session("s", "2026-03-02")
    repo.add_candidate(ses, sid)
    repo.upsert_financials(sid, [
        {"period_end": "2025-12-31", "period_type": "annual",
         "revenue": 400000, "operating_profit": 120000},
    ], "synthetic")
    repo.save_qualitative(sid, ses, business_desc="아이폰 제조사",
                          business_workflow="", revenue_trend_note="", profit_trend_note="")
    repo.save_macro(None, ses, thesis="연착륙", rationale="", regime_tag="risk-on")

    ctx = agents.build_context(sid, ses)
    assert "AAPL" in ctx
    assert "## 가격 현황" in ctx
    assert "52주 고점" in ctx
    assert "## Minervini 추세템플릿" in ctx
    assert "## 재무" in ctx and "2025-12-31" in ctx
    assert "아이폰 제조사" in ctx        # the user's own notes surface to the agent
    assert "연착륙" in ctx               # global macro view included


def test_build_context_no_prices_no_crash(fresh_db):
    sid = repo.upsert_security("EMPTY", "빈종목", "US", "EMPTY")
    ctx = agents.build_context(sid, None)
    assert "가격 데이터 없음" in ctx


def test_run_agent_persists_report(fresh_db, monkeypatch):
    sid = _seed_security()
    ses = repo.create_session("s", "2026-03-02")
    repo.add_candidate(ses, sid)
    monkeypatch.setattr(
        agents, "_call_llm",
        lambda system, user, provider: "VERDICT: 관망 / CONFIDENCE: 6/10\n\n## 핵심 판단\n테스트",
    )
    out = agents.run_agent("minervini", sid, ses, provider="cli")
    assert out["verdict"] == "관망"
    assert out["confidence"] == 6
    latest = repo.latest_agent_reports(sid, ses)
    assert "minervini" in latest
    assert latest["minervini"]["verdict"] == "관망"
