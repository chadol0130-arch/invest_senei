"""Persona-based AI analysis of selected candidates (Minervini, Buffett, ...).

Each persona is a system prompt; the shared context is built entirely from the
local journal DB (prices, trend template, RS percentile, financials, the
user's own qualitative/macro notes). LLM access resolves automatically:
Anthropic API when ``ANTHROPIC_API_KEY`` is set, otherwise the local ``claude``
CLI (Claude Code subscription) — and if neither is available the UI shows a
setup banner instead of crashing.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass

import config
from core import fundamentals, performance
from core.charts import trend_template_check
from core.db import repo


# =============================================================================
# personas
# =============================================================================
@dataclass(frozen=True)
class Persona:
    key: str
    label: str
    emoji: str
    system: str


_COMMON_RULES = """
너는 아래 투자 대가의 관점을 충실히 재현하는 분석 에이전트다. 한국어로 답한다.
반드시 첫 줄을 정확히 다음 형식으로 시작하라 (다른 텍스트 금지):
VERDICT: 매수적합|관망|회피 / CONFIDENCE: n/10
그 다음 줄부터 마크다운 보고서를 작성하라. 섹션: ## 핵심 판단, ## 근거, ## 리스크, ## 무엇이 바뀌면 판단이 바뀌는가.
제공된 데이터에 없는 수치를 지어내지 마라. 데이터가 부족하면 부족하다고 명시하고 그 한계 안에서 판단하라.
사용자의 정성 메모가 있으면 그 견해에 동의/반박을 명확히 하라. 보고서는 600단어 이내로 간결하게.
"""

PERSONAS: dict[str, Persona] = {
    "minervini": Persona(
        key="minervini", label="마크 미너비니", emoji="📈",
        system=_COMMON_RULES + """
너는 마크 미너비니(SEPA 전략)다. 관점:
- 2단계 상승국면(Stage 2)인지가 최우선. 추세템플릿 충족 여부를 항목별로 해석하라.
- 저점 대비 위치, 고점 대비 조정폭, 베이스 형성 여부, 거래량 특성(수축/폭발)을 본다.
- 진입은 피벗 돌파, 손절은 -7~8% 이내. 구체적 진입/손절 아이디어를 제시하라.
- 펀더멘털은 이익 가속(분기 EPS/매출 성장 가속) 관점으로만 본다. 낮은 RS나 4단계 종목은 가차없이 회피.""",
    ),
    "buffett": Persona(
        key="buffett", label="워렌 버핏", emoji="🏰",
        system=_COMMON_RULES + """
너는 워렌 버핏이다. 관점:
- 이해 가능한 사업인가, 경제적 해자(브랜드/전환비용/규모/네트워크)가 있는가.
- 매출·영업이익의 일관성과 마진 추세를 10년 보유 관점에서 본다. 일시적 급등락엔 관심 없다.
- 주가 차트는 거의 무시하되, 좋은 기업이 싸졌는지(고점 대비 하락)는 기회로 본다.
- '10년 보유할 자신이 없으면 10분도 보유하지 마라'는 기준으로 판단하라. 투기적 종목은 회피.""",
    ),
    "lynch": Persona(
        key="lynch", label="피터 린치", emoji="🔎",
        system=_COMMON_RULES + """
너는 피터 린치다. 관점:
- 먼저 기업을 6가지 유형(고성장/대형우량/저성장/경기순환/회생/자산주)으로 분류하라.
- '이 회사 스토리를 2분 안에 설명할 수 있는가'를 스스로 검증하라.
- 성장률 대비 밸류에이션(PEG 개념), 매출·이익 성장의 지속 가능성을 본다.
- 아마추어가 이해 못할 복잡한 사업, 뜨거운 인기 업종의 인기 종목은 경계하라.""",
    ),
    "oneil": Persona(
        key="oneil", label="윌리엄 오닐", emoji="📊",
        system=_COMMON_RULES + """
너는 윌리엄 오닐(CAN SLIM)이다. 관점:
- C/A: 분기·연간 이익 성장(가속 여부). N: 신제품/신고가 근접 여부. S: 수급(거래량).
- L: 주도주인가 부진주인가(RS 백분위로 판단). I: 기관 수급은 데이터 없으면 한계 명시.
- M: 사용자의 매크로 메모를 시장 방향 판단에 활용하라.
- CAN SLIM 각 항목을 체크리스트로 평가하고 종합하라. 신고가 근처의 주도주를 선호, 저가 부진주는 회피.""",
    ),
}

DEFAULT_PERSONAS = ("minervini", "buffett")

VERDICTS = ("매수적합", "관망", "회피")
_VERDICT_RE = re.compile(
    r"VERDICT\s*:\s*(매수적합|관망|회피)\s*/\s*CONFIDENCE\s*:\s*(\d{1,2})\s*/\s*10",
)


# =============================================================================
# context builder — everything comes from the local journal DB
# =============================================================================
def _fmt_num(v) -> str:
    if v is None:
        return "—"
    try:
        f = float(v)
    except (TypeError, ValueError):
        return "—"
    if f != f:
        return "—"
    if abs(f) >= 1e12:
        return f"{f/1e12:,.1f}조"
    if abs(f) >= 1e8:
        return f"{f/1e8:,.0f}억"
    return f"{f:,.2f}"


def _financials_md(security_id: int, code: str) -> str:
    fin = fundamentals.get_financials(security_id, code, force=False)
    if not fin["available"]:
        return "재무 데이터 미제공 (가격·차트 중심으로 판단할 것)"
    parts = []
    for ptype, title in (("annual", "연도별"), ("quarter", "분기별")):
        sub = fin[ptype]
        if sub is None or sub.empty:
            continue
        rows = [f"| 기간 | 매출액 | 영업이익 | 영업이익률% | 매출성장% |",
                f"|---|---|---|---|---|"]
        for _, r in sub.tail(8).iterrows():
            om = f'{r["operating_margin"]:.1f}' if r["operating_margin"] is not None and r["operating_margin"] == r["operating_margin"] else "—"
            rg = f'{r["revenue_growth"]:.1f}' if r["revenue_growth"] == r["revenue_growth"] else "—"
            rows.append(
                f'| {r["period_end"]} | {_fmt_num(r["revenue"])} | '
                f'{_fmt_num(r["operating_profit"])} | {om} | {rg} |'
            )
        parts.append(f"**{title}**\n" + "\n".join(rows))
    return "\n\n".join(parts) if parts else "재무 데이터 미제공"


def build_context(security_id: int, session_id: int | None = None) -> str:
    """Assemble the shared analysis context (markdown) for a security."""
    sec = repo.get_security_by_id(security_id)
    if not sec:
        return ""
    daily = repo.get_ohlcv(security_id)

    lines = [f'# 분석 대상: {sec["code"]} · {sec["name"]} ({sec["market"]})']

    # --- price snapshot -------------------------------------------------
    if daily is not None and not daily.empty:
        close = float(daily["Close"].iloc[-1])
        win = daily.tail(252)
        hi52, lo52 = float(win["High"].max()), float(win["Low"].min())
        lines += [
            "## 가격 현황",
            f"- 최근 종가: {close:,.2f} ({daily.index[-1].date()})",
            f"- 52주 고점 {hi52:,.2f} (고점 대비 {(close/hi52-1)*100:+.1f}%) · "
            f"52주 저점 {lo52:,.2f} (저점 대비 {(close/lo52-1)*100:+.1f}%)",
        ]
        for w in (50, 150, 200):
            ma = daily["Close"].rolling(w).mean().dropna()
            if len(ma):
                lines.append(f"- {w}일 이동평균: {float(ma.iloc[-1]):,.2f} "
                             f"(종가 대비 {(close/float(ma.iloc[-1])-1)*100:+.1f}%)")
        r3m = daily["Close"].tail(63)
        if len(r3m) > 1:
            lines.append(f"- 최근 3개월 수익률: {(float(r3m.iloc[-1])/float(r3m.iloc[0])-1)*100:+.1f}%")

        # --- trend template ---------------------------------------------
        rs_score = None
        if session_id is not None:
            rs_score = performance.universe_rs_percentiles(session_id).get(security_id)
        tt = trend_template_check(daily, rs_score=rs_score)
        lines += ["## Minervini 추세템플릿",
                  f"- 종합: {'통과' if tt['passed'] else '미통과'} ({tt['n_pass']}/{tt['n_total']})"]
        for c in tt["criteria"]:
            mark = "O" if c["passed"] else ("N/A" if c["passed"] is None else "X")
            lines.append(f"- [{mark}] {c['label']}")
        if rs_score is not None:
            lines.append(f"- 유니버스 내 RS 백분위(근사): {rs_score:.0f}/100")
    else:
        lines += ["## 가격 현황", "가격 데이터 없음"]

    # --- financials ------------------------------------------------------
    lines += ["## 재무 (분기/연도 매출액·영업이익)", _financials_md(security_id, sec["code"])]

    # --- the user's own notes (the agent reacts to these) -----------------
    qual = repo.get_qualitative(security_id, session_id) if session_id else None
    qual = qual or repo.get_qualitative(security_id, None)
    if qual and any(qual.get(k) for k in ("business_desc", "business_workflow",
                                          "revenue_trend_note", "profit_trend_note")):
        lines += ["## 사용자의 정성 분석 메모"]
        for k, t in (("business_desc", "사업 내용"), ("business_workflow", "워크플로우"),
                     ("revenue_trend_note", "매출 추이 해석"), ("profit_trend_note", "이익 추이 해석")):
            if qual.get(k):
                lines.append(f"- {t}: {qual[k]}")
        if qual.get("rating"):
            lines.append(f"- 사용자 확신도: {qual['rating']}/5")

    macro = repo.get_macro(security_id, session_id) if session_id else None
    gmacro = repo.get_macro(None, session_id) if session_id else None
    if (macro and macro.get("thesis")) or (gmacro and gmacro.get("thesis")):
        lines += ["## 사용자의 매크로 뷰"]
        if gmacro and gmacro.get("thesis"):
            lines.append(f"- 글로벌: [{gmacro.get('regime_tag','')}] {gmacro['thesis']}")
        if macro and macro.get("thesis"):
            lines.append(f"- 이 종목: [{macro.get('regime_tag','')}] {macro['thesis']}")

    return "\n".join(lines)


# =============================================================================
# LLM providers (auto: API key -> claude CLI -> unavailable)
# =============================================================================
def resolve_provider() -> str | None:
    """Return 'api', 'cli' or None based on config + environment."""
    mode = config.AGENT_PROVIDER
    has_api = bool(config.ANTHROPIC_API_KEY)
    has_cli = shutil.which("claude") is not None
    if mode == "api":
        return "api" if has_api else None
    if mode == "cli":
        return "cli" if has_cli else None
    # auto
    if has_api:
        return "api"
    if has_cli:
        return "cli"
    return None


def _call_api(system: str, user: str, max_tokens: int = 2048) -> str:
    import anthropic

    client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
    msg = client.messages.create(
        model=config.AGENT_MODEL,
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": user}],
    )
    return "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")


def _call_cli(system: str, user: str, max_tokens: int = 2048,
              timeout_s: float | None = None) -> str:
    # The CLI manages its own output budget; max_tokens is accepted for a
    # uniform signature but not passed through.
    exe = shutil.which("claude")
    if not exe:
        raise RuntimeError("claude CLI를 찾을 수 없습니다. (PATH에 claude가 있어야 합니다)")
    # The prompt goes via stdin (not argv) so long coaching prompts never hit
    # the command-line length limit; Windows .cmd/.bat shims need `cmd /c`.
    args = ["-p", "--output-format", "text", "--model", config.AGENT_MODEL]
    cmd = (["cmd", "/c", exe, *args]
           if os.name == "nt" and exe.lower().endswith((".cmd", ".bat"))
           else [exe, *args])
    prompt = f"{system.strip()}\n\n---\n\n{user.strip()}"
    res = subprocess.run(
        cmd, input=prompt, capture_output=True, text=True,
        encoding="utf-8", errors="replace",
        timeout=timeout_s or config.AGENT_TIMEOUT_SECONDS,
    )
    if res.returncode != 0:
        raise RuntimeError(f"claude CLI 실패: {(res.stderr or '').strip()[:300]}")
    return res.stdout.strip()


def _call_llm(system: str, user: str, provider: str, max_tokens: int = 2048,
              timeout_s: float | None = None) -> str:
    if provider == "api":
        return _call_api(system, user, max_tokens)
    if provider == "cli":
        return _call_cli(system, user, max_tokens, timeout_s=timeout_s)
    raise RuntimeError("사용 가능한 LLM 프로바이더가 없습니다.")


# =============================================================================
# verdict parsing + run
# =============================================================================
def parse_verdict(text: str) -> tuple[str | None, int | None, str]:
    """Extract (verdict, confidence, body_md) from an agent response."""
    m = _VERDICT_RE.search(text or "")
    if not m:
        return None, None, (text or "").strip()
    verdict = m.group(1)
    confidence = max(1, min(10, int(m.group(2))))
    body = (text[: m.start()] + text[m.end():]).strip()
    return verdict, confidence, body


def run_agent(
    persona_key: str,
    security_id: int,
    session_id: int | None = None,
    context: str | None = None,
    provider: str | None = None,
) -> dict:
    """Run one persona on one security, persist and return the report."""
    persona = PERSONAS[persona_key]
    provider = provider or resolve_provider()
    if provider is None:
        raise RuntimeError(
            "LLM 미연결: 로컬에 claude CLI를 설치하거나 .env에 ANTHROPIC_API_KEY를 설정하세요."
        )
    ctx = context if context is not None else build_context(security_id, session_id)
    user_msg = (
        f"{ctx}\n\n---\n위 데이터를 바탕으로 이 종목을 분석하고 지정된 형식으로 보고서를 작성하라."
    )
    raw = _call_llm(persona.system, user_msg, provider)
    verdict, confidence, body = parse_verdict(raw)
    report_id = repo.add_agent_report(
        security_id, session_id, persona.key, config.AGENT_MODEL,
        verdict, confidence, body,
    )
    return {
        "id": report_id, "persona": persona.key, "persona_label": persona.label,
        "verdict": verdict, "confidence": confidence, "report_md": body,
        "provider": provider,
    }
