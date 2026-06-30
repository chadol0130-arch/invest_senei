"""minervibi senei — 매매 리서치·저널링 앱 (홈/대시보드).

실행: ``streamlit run app.py``  (좌측 사이드바에서 단계별 페이지 이동)
"""
from __future__ import annotations

import streamlit as st

import config
from core import learning
from core.db import engine, repo
from core.uiutil import DECISION_LABEL, fmt_pct

st.set_page_config(page_title="minervibi senei", page_icon="📈", layout="wide")
engine.init_db()  # ensure schema exists on first launch

st.title("📈 minervibi senei")
st.caption("리서치 → 차트 선별 → 정성분석 → 매매기록 → 수익·기회비용 추적 → 다음 매매에 반영")

session = repo.latest_session()
if session is None:
    st.info(
        "아직 스크리닝 세션이 없습니다. 좌측 **📥 Universe Upload** 에서 종목 CSV를 "
        "업로드해 시작하세요. (티커 컬럼만 있으면 됩니다)"
    )
else:
    st.subheader(f"최근 세션 · #{session['id']} {session['label']}  ({session['screening_date']})")
    candidates = repo.list_candidates(session["id"])
    counts = {k: 0 for k in DECISION_LABEL}
    for c in candidates:
        counts[c["decision"]] = counts.get(c["decision"], 0) + 1

    open_trades = repo.list_trades(status="open")
    closed_trades = repo.list_trades(status="closed")

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("후보 종목", len(candidates))
    c2.metric("🟢 선택", counts.get("selected", 0))
    c3.metric("🔴 패스", counts.get("passed", 0))
    c4.metric("보유 포지션", len(open_trades))
    c5.metric("청산 매매", len(closed_trades))

    # Quick screening-value read: avg counterfactual of passed vs selected.
    sel_cf, pass_cf = [], []
    for c in candidates:
        snap = repo.get_counterfactual(c["candidate_id"])
        if not snap or snap.get("counterfactual_pct") is None:
            continue
        (sel_cf if c["decision"] == "selected" else pass_cf if c["decision"] == "passed" else []).append(
            snap["counterfactual_pct"]
        )
    if sel_cf or pass_cf:
        st.divider()
        d1, d2 = st.columns(2)
        d1.metric("선택 종목 평균 (선별일 대비)",
                  fmt_pct(sum(sel_cf) / len(sel_cf)) if sel_cf else "—")
        d2.metric("패스 종목 평균 (기회비용)",
                  fmt_pct(sum(pass_cf) / len(pass_cf)) if pass_cf else "—")
        st.caption("📊 자세한 추적은 **Performance** 페이지에서 새로고침 후 확인하세요.")

    # 매매 성과 집계 (학습 루프)
    stats = learning.aggregate_stats()
    if stats["n_closed"]:
        st.divider()
        st.markdown("##### 매매 성과")
        e1, e2, e3, e4 = st.columns(4)
        e1.metric("청산 매매", stats["n_closed"])
        e2.metric("승률", fmt_pct(stats["win_rate"]) if stats["win_rate"] is not None else "—")
        e3.metric("평균 수익 / 손실", f'{fmt_pct(stats["avg_gain"])} / {fmt_pct(stats["avg_loss"])}')
        e4.metric("기대값", fmt_pct(stats["expectancy"]))

st.divider()
st.markdown(
    """
    ### 사용 흐름
    1. **📥 Universe Upload** — 종목 CSV 업로드 → 가격 자동 수집, 선별 기준일 고정
    2. **📈 Chart Review** — 일/주봉 캔들 + 이동평균 + Minervini 추세템플릿으로 선별
    3. **🔬 Qualitative Analysis** — 분기/연도 매출·영업이익 추이, 사업·워크플로우 메모
    4. **🌐 Macro Compare** — 매크로 thesis·근거 비교
    5. **💵 Trade Entry** — 과거 기록·원칙 체크리스트를 보며 매수 기록
    6. **📊 Performance** — 보유/청산/기회비용(선택 vs 패스) 추적
    7. **📚 Review & Principles** — 회고·교훈 태깅, 매매 원칙 관리
    """
)
if not config.HAS_DART_KEY:
    st.warning(
        "🇰🇷 한국 **재무(매출·영업이익)** 는 OpenDART 키가 있어야 수집됩니다. "
        "`.env` 에 `OPENDART_API_KEY` 설정 시 활성화 — 없어도 가격·차트·매매·기회비용은 모두 동작합니다. "
        "키 발급: https://opendart.fss.or.kr/",
        icon="🔑",
    )
