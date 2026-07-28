"""Whole-journal trading coaching in the voice of Mark Minervini & David Ryan.

Analyzes the user's entire trade history (metrics + per-trade table) and asks an
LLM persona — grounded on a distilled corpus of each legend's published rules —
to diagnose problems, praise what worked, and propose concrete principles.
The full sourced corpus lives in ``docs/coaching_minervini_ryan.md``.

Reuses the LLM plumbing in ``core/agents.py`` (provider resolution + _call_llm).
Coaching output is a long free-form Korean report (no verdict parsing).
"""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass

import config
from core import agents, learning
from core.db import repo

COACH_MAX_TOKENS = 8000  # coaching reports are long; API path needs a big budget
COACH_TIMEOUT_S = 600    # CLI path can take minutes for a long journal — don't
                         # cut it off at the default agent timeout (180 s)


# =============================================================================
# Distilled principle corpora (grounding). Full sourced version: docs/*.md
# =============================================================================
MINERVINI_PRINCIPLES = """\
[마크 미너비니 — SEPA / 추세추종 성장주]
- 스테이지 분석: 오직 Stage 2(상승추세)에서만 매매. Stage 1/3/4는 관망·현금.
- 추세템플릿 8조건(모두 충족): 가격 > 50/150/200일선, 50>150>200 정배열, 200일선 1개월+ 상승,
  52주 저점 대비 +30% 이상, 52주 고점 25% 이내, RS 백분위 70+(이상적 80~90+).
- VCP(변동성 수축): 2~6번의 점점 얕아지는 눌림 + 거래량 고갈 → 피벗 돌파 시 거래량 40~50%+ 확대 시 진입.
- 진입: 피벗 5% 이내에서만. 베이스 위로 10% 이상 추격 금지(손익비 붕괴).
- 손절: 진입 전 손절가 확정, 평균 -7~8%(최대 -10%), 예외 없이 즉시 실행. 진입 후 손절폭 넓히기 절대 금지.
- 손익비: 평균수익/평균손실 ≥ 2:1, 목표 3:1+. 배팅애버리지 35~45%여도 손익비가 크면 양(+)의 기대값.
- 포지션: 계좌의 1.25~2.5% 리스크/거래. 파일럿(25%)으로 시작해 확인되면 피라미딩. 손실 종목엔 절대 물타기 금지.
- 단계적 노출(progressive exposure): 잘될 때 크게, 안될 때 작게. 집중(4~8종목), 과분산 회피.
- 매도: 수익을 지켜라(좋은 이익을 손실로 만들지 말라). 강할 때 분할 익절, 10일선/스윙로우 트레일링, 구조 붕괴 시 청산.
- 심리: 과정 중심(빌더) vs 결과·자존심 중심(레킹볼). 손실은 데이터. 과매매·복수매매 금지. "현금도 포지션",
  셋업 없으면 '필요한 만큼' 기다린다. 내 숫자(기대값·배팅애버리지·손익비)를 알라.
- 흔한 실수: 추격매수, 손절 미루기/넓히기, 물타기, 이익을 손실로, 과매매, 약세장서 매매, 스타일 드리프트.
"""

RYAN_PRINCIPLES = """\
[데이비드 라이언 — CANSLIM / 3회 US 투자챔피언, 오닐의 제자]
- CANSLIM: C 최근분기 EPS +25%↑, A 연간 EPS 3~5년 +25%↑, N 신제품·신고가 돌파, S 적은 유통주식·거래량,
  L 시장주도주(RS 80+, 90+ 선호, RS라인 신고가), I 기관 매집(과도하면 매물), M 시장 방향(대세 추종).
- "신고가가 너무 높아 보이면 그게 포인트" — 싼 PER이 아니라 강한 주식이 더 간다.
- 진입: 제대로 된 베이스(컵앤핸들·평평한 베이스·이중바닥)에서 신고가 돌파. 베이스 윗선이 매수점(최고가 아님).
  돌파 거래량 40~50%+ 확대 필수(거래량 없는 돌파는 실패 1순위). 베이스에서 몇 % 이내에서만, 15~20% 확장 종목 추격 금지.
- 첫날 수익 원칙: "산 첫날 바로 수익이면 성공 확률이 가장 높다."
- 손절: 최대 -7%에서 무조건. "손절당하면 생각 안 하고 그냥 나온다." -50%는 2배 올라야 본전 → 초기에 끊어라.
- 피라미딩: 수익 나는 포지션에만 추가. 5% 진입 → 확인되면 10%로. 다단계 돌파마다 추가. 손실엔 절대 추가 안 함.
- 집중: 보통 10~12종목 이내, 최고 아이디어 4~5개에 집중(제대로 감시 가능). 승자는 15~20%까지 키움. 신용/마진 회피.
- 매도: 목표가 대신 트레일링. 돌파 후 베이스로 되돌리면 최소 50% 축소. RS라인 꺾임=기관이탈 조기신호. 상승가속(클라이맥스)+대량거래 시 강할 때 분할 매도.
- 심리: "매일 자존심을 쓰레기통에 버려라." 규칙 준수·인내, 손실서 배우기가 유일한 성공 경로. 큰 손실은 선택.
- 저널링: 왜 샀는지·차트 캡처를 전부 기록하고 몇 달 뒤 복기해 반복 실수를 패턴으로 인식. 4~5개 최고 종목 집중 관찰.
- "일 년에 큰 승자 몇 개면 충분", "승률 50%면 좋고 60%면 환상적" — 소수 대박 + 작은 손실.
- 흔한 실수: 손실 방치, 확장 종목 매수, 싼 PER 함정, 물타기, 시장상황 무시, 과분산, 꼭지 예측(자존심).
"""

_REPORT_RULES = """\
반드시 아래 형식의 한국어 마크다운 보고서를 작성하라. 최대한 자세히, 그러나 **일반론은 금지**.

**절대 규칙(어기면 실패한 코칭이다):**
- 누구에게나 할 수 있는 일반적인 말 금지. 모든 지적·칭찬은 **사용자의 실제 숫자 또는 특정 거래
  (종목코드+청산일+실현%)를 직접 인용**해 근거를 대라.
- 모든 처방은 **구체적 수치**로. "리스크 관리를 잘해라" 같은 말 금지 →
  "첫 진입은 자산의 X%, 손절 −Y%, 종목당 최대 Z%, 거래당 리스크 W%" 처럼 숫자로.
- 데이터에 없는 값은 지어내지 말고 "데이터 없음(수량/계좌 미기록)"이라 명시하라.

## 총평
- 청산 건수·승률(배팅애버리지)·평균수익·평균손실·손익비·기대값을 **당신 본인 기준 수치와 한 줄씩 직접 비교**
  (예: "당신의 손익비 1.2 vs 내 최소 기준 2:1 — 미달"). 표본이 적으면 한계를 분명히.

## 잘하고 있는 점
- 데이터 근거를 들어 2~4가지(특정 거래·지표 인용).

## 치명적인 문제
- **특정 거래를 지목**해 3~6가지. 예: "CCC 2026-01-05 −20% 청산은 −7~8% 손절 원칙 위반이며, 진입비중도
  자산의 35%로 과도." 왜 위험한지·수치까지.

## 포지션 사이징 처방 (반드시 구체 수치)
- 첫 진입(파일럿) 자산의 몇 %인지, 추가매수(피라미딩)를 언제·얼마씩, 거래당 리스크 %, 종목당 최대 비중 %,
  손절 %, 목표 손익비, 적정 동시보유 종목 수를 **숫자로** 제시. 사용자의 실제 진입비중 데이터가 있으면
  그 수치와 비교해 교정하라(예: "지금 평균 진입비중 22% → 내 기준 5% 파일럿으로 낮춰라").

## 개선 액션 플랜
- 즉시 실행 가능한 구체 행동을 번호 목록으로(수치 포함).

## 제안 원칙
- 앞으로 지킬 원칙을 아래 형식으로 **정확히** 출력(자동 등록용). 각 줄:
  `- [category] 원칙 문장`  (category는 entry / exit / risk / psychology 중 하나). 5~10개, 되도록 수치 포함.

마지막 줄에 "※ 본 코칭은 교육·자기점검용 조언이며 특정 매매 지시가 아닙니다." 를 넣어라.
데이터에 없는 수치를 지어내지 말 것. 제공된 지표·거래내역만 근거로 삼아라."""


@dataclass(frozen=True)
class Coach:
    key: str
    label: str
    emoji: str
    system: str


COACHES: dict[str, Coach] = {
    "minervini": Coach(
        "minervini", "마크 미너비니", "📈",
        "너는 마크 미너비니다. 아래는 너의 공개된 매매 원칙 요약이다. 이 원칙에 철저히 근거해, "
        "사용자의 전체 매매기록을 너의 관점(SEPA·추세템플릿·VCP·손절 규율·손익비·단계적 노출·심리)에서 "
        "코칭하라. 너 특유의 직설적이고 규율을 강조하는 어조로.\n\n"
        + MINERVINI_PRINCIPLES + "\n" + _REPORT_RULES,
    ),
    "ryan": Coach(
        "ryan", "데이비드 라이언", "🏆",
        "너는 데이비드 라이언(3회 US 투자챔피언, 오닐의 제자)이다. 아래는 너의 공개된 매매 원칙 요약이다. "
        "이 원칙(CANSLIM·신고가 돌파·7% 손절·피라미딩·집중·저널링·트레저헌트 마인드)에 철저히 근거해 "
        "사용자의 전체 매매기록을 코칭하라. 겸손하지만 규율을 강조하는 어조로.\n\n"
        + RYAN_PRINCIPLES + "\n" + _REPORT_RULES,
    ),
    "synthesis": Coach(
        "synthesis", "종합 코칭", "🧭",
        "너는 미너비니와 데이비드 라이언의 코칭을 종합하는 수석 트레이딩 코치다. 두 사람의 원칙과 "
        "각자의 코칭 리포트, 그리고 사용자의 지표를 근거로 **가장 중요한 것부터 우선순위를 매긴 최종 개선 "
        "액션플랜**과 **통합 제안 원칙**을 제시하라. 두 관점이 겹치는 핵심(손절 규율·손익비·추격금지·집중)은 "
        "특히 강조하라.\n\n" + MINERVINI_PRINCIPLES + "\n" + RYAN_PRINCIPLES + "\n" + _REPORT_RULES,
    ),
}

DEFAULT_COACHES = ("minervini", "ryan")


# =============================================================================
# journal metrics + context
# =============================================================================
def _hold_days(entry: str | None, exit_: str | None) -> int | None:
    try:
        return (dt.date.fromisoformat(exit_) - dt.date.fromisoformat(entry)).days
    except (TypeError, ValueError):
        return None


def _avg(xs):
    xs = [x for x in xs if x is not None]
    return (sum(xs) / len(xs)) if xs else None


def compute_metrics(trades: list[dict]) -> dict:
    """Behavioral metrics from a list of trade dicts (repo.list_trades())."""
    closed = [t for t in trades if t.get("status") == "closed" and t.get("realized_pct") is not None]
    wins = [t for t in closed if t["realized_pct"] > 0]
    losses = [t for t in closed if t["realized_pct"] <= 0]
    stats = learning.aggregate_stats()

    avg_gain, avg_loss = stats["avg_gain"], stats["avg_loss"]
    win_loss_ratio = (avg_gain / abs(avg_loss)) if (avg_gain and avg_loss) else None
    big_losses = [t for t in losses if t["realized_pct"] <= -8]  # stop-discipline breaches

    sectors: dict[str, int] = {}
    markets: dict[str, int] = {}
    for t in closed:
        sectors[t.get("sector") or "미분류"] = sectors.get(t.get("sector") or "미분류", 0) + 1
        markets[t.get("market") or "?"] = markets.get(t.get("market") or "?", 0) + 1

    return {
        "n_all": len(trades),
        "n_open": len([t for t in trades if t.get("status") == "open"]),
        "n_closed": len(closed),
        "win_rate": stats["win_rate"],
        "avg_gain": avg_gain,
        "avg_loss": avg_loss,
        "expectancy": stats["expectancy"],
        "win_loss_ratio": win_loss_ratio,
        "largest_win": max((t["realized_pct"] for t in wins), default=None),
        "largest_loss": min((t["realized_pct"] for t in losses), default=None),
        "n_big_losses": len(big_losses),
        "avg_hold_win": _avg([_hold_days(t["entry_date"], t["exit_date"]) for t in wins]),
        "avg_hold_loss": _avg([_hold_days(t["entry_date"], t["exit_date"]) for t in losses]),
        "thesis_rate": (len([t for t in closed if (t.get("thesis") or "").strip()]) / len(closed) * 100)
        if closed else None,
        "sectors": sectors,
        "markets": markets,
        "closed": closed,
    }


def _fmt(v, suffix="%"):
    return f"{v:+.1f}{suffix}" if isinstance(v, (int, float)) else "—"


def _position_pct(trade: dict, account_kr: float, account_us: float) -> float | None:
    """Entry notional as % of the matching-market account (None if unknown)."""
    qty, ep = trade.get("qty"), trade.get("entry_price")
    acct = account_kr if trade.get("market") == "KR" else account_us
    if qty and ep and acct:
        return qty * ep / acct * 100
    return None


def build_journal_context(account_kr: float = 0, account_us: float = 0,
                          max_rows: int = 80) -> tuple[str, int]:
    """Return (markdown_context, n_closed) describing the user's whole journal.

    ``account_kr`` / ``account_us`` (KRW / USD account sizes, 0 = unknown) enable
    per-trade 'entry as % of account' analysis for position-sizing coaching.
    """
    trades = repo.list_trades()
    m = compute_metrics(trades)
    lines: list[str] = ["# 사용자 매매기록 분석 컨텍스트", ""]

    if m["n_closed"] == 0:
        lines.append("**청산된 매매가 없습니다. 표본이 없어 일반적 조언만 가능함을 명시하라.**")

    lines += [
        "## 핵심 지표",
        f"- 전체 매매: {m['n_all']}건 (보유중 {m['n_open']}, 청산 {m['n_closed']})",
        f"- 승률(배팅애버리지): {_fmt(m['win_rate'])}",
        f"- 평균 수익(승): {_fmt(m['avg_gain'])} · 평균 손실(패): {_fmt(m['avg_loss'])}",
        f"- 손익비(평균수익/|평균손실|): {m['win_loss_ratio']:.2f}" if m["win_loss_ratio"] else "- 손익비: —",
        f"- 기대값/거래: {_fmt(m['expectancy'])}",
        f"- 최대 수익: {_fmt(m['largest_win'])} · 최대 손실: {_fmt(m['largest_loss'])}",
        f"- **-8% 초과 손실(손절 규율 위반 의심): {m['n_big_losses']}건**",
        f"- 평균 보유일 — 승: {m['avg_hold_win']}일 · 패: {m['avg_hold_loss']}일"
        if (m["avg_hold_win"] is not None or m["avg_hold_loss"] is not None) else "- 평균 보유일: —",
        f"- 매수 논거(thesis) 기입율: {_fmt(m['thesis_rate'])}",
        f"- 시장 분포: {m['markets']} · 섹터 분포: {m['sectors']}",
        "",
    ]

    # --- 포지션 사이징 / 집중도 -------------------------------------------
    all_closed = m["closed"] + [t for t in trades if t.get("status") == "open"]
    pos_pcts = [(_position_pct(t, account_kr, account_us), t) for t in all_closed]
    have_pct = [p for p, _ in pos_pcts if p is not None]
    n_qty = len([t for t in all_closed if t.get("qty")])
    lines += ["", "## 포지션 사이징 · 집중도"]
    if account_kr or account_us:
        lines.append(f"- 계좌 규모: 한국 {account_kr:,.0f}원 · 미국 ${account_us:,.0f}")
    else:
        lines.append("- 계좌 규모 미입력 → '자산 대비 %'는 계산 불가. **권장치(원칙 기반)만 제시하고, "
                     "실제 진입비중 진단은 '계좌 규모 미기록'이라 밝혀라.**")
    if have_pct:
        over25 = len([p for p in have_pct if p > 25])
        over10 = len([p for p in have_pct if p > 10])
        lines += [
            f"- 진입비중(자산 대비 %) — 평균 {sum(have_pct)/len(have_pct):.1f}% · 최대 {max(have_pct):.1f}%",
            f"- 종목당 25% 초과 진입: {over25}건 · 10% 초과 진입: {over10}건 "
            f"(참고: 미너비니 3~6%, 라이언 5% 시작 권장)",
        ]
    lines.append(f"- 수량 기록된 거래: {n_qty}/{len(all_closed)} (수량 없으면 진입비중 계산 불가)")

    lines += ["", "## 청산 매매 내역"]
    lines.append("| 코드 | 시장 | 진입일 | 청산일 | 보유일 | 진입가 | 청산가 | 실현% | 진입비중% | 논거 |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|")
    for t in sorted(m["closed"], key=lambda x: x.get("exit_date") or "", reverse=True)[:max_rows]:
        hd = _hold_days(t["entry_date"], t["exit_date"])
        pp = _position_pct(t, account_kr, account_us)
        thesis = (t.get("thesis") or "").replace("\n", " ").strip()[:40]
        lines.append(
            f"| {t.get('code')} | {t.get('market')} | {t.get('entry_date')} | {t.get('exit_date')} | "
            f"{hd if hd is not None else '?'} | {t.get('entry_price')} | {t.get('exit_price')} | "
            f"{t['realized_pct']:+.1f} | {f'{pp:.1f}' if pp is not None else '—'} | {thesis} |"
        )

    principles = learning.active_principles()
    if principles:
        lines += ["", "## 사용자가 지금 세워둔 원칙"]
        lines += [f"- [{p.get('category','')}] {p['text']}" for p in principles]

    lessons = learning.list_lessons(None)
    if lessons:
        lines += ["", "## 사용자의 과거 회고/교훈"]
        for r in lessons[:15]:
            les = (r.get("lesson") or r.get("outcome_note") or "").strip()
            if les:
                lines.append(f"- {les}")

    return "\n".join(lines), m["n_closed"]


# =============================================================================
# run + parse
# =============================================================================
def run_coach(persona_key: str, context: str, extra: str = "", provider: str | None = None) -> str:
    """Call the LLM for one coach and return the raw markdown report."""
    coach = COACHES[persona_key]
    provider = provider or agents.resolve_provider()
    if provider is None:
        raise RuntimeError("LLM이 연결되지 않았습니다. ANTHROPIC_API_KEY 또는 로컬 claude CLI가 필요합니다.")
    user = context + (("\n\n---\n" + extra) if extra else "") + \
        "\n\n---\n위 데이터를 근거로 지정된 형식의 코칭 보고서를 작성하라."
    return agents._call_llm(coach.system, user, provider, max_tokens=COACH_MAX_TOKENS,
                            timeout_s=COACH_TIMEOUT_S).strip()


_PRINCIPLE_RE = re.compile(r"^[-*]\s*\[\s*([A-Za-z가-힣]+)\s*\]\s*(.+?)\s*$")
_VALID_CATS = {"entry", "exit", "risk", "psychology"}


def extract_suggested_principles(report_md: str) -> list[tuple[str, str]]:
    """Parse the '## 제안 원칙' section into (category, text) tuples."""
    out: list[tuple[str, str]] = []
    in_section = False
    for line in report_md.splitlines():
        if line.strip().startswith("#"):
            in_section = "제안 원칙" in line
            continue
        if not in_section:
            continue
        m = _PRINCIPLE_RE.match(line.strip())
        if m:
            cat = m.group(1).lower()
            cat = cat if cat in _VALID_CATS else "psychology"
            text = m.group(2).strip()
            if text:
                out.append((cat, text))
    return out
