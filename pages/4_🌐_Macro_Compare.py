"""Page 4 — 매크로 메모 & 종목 간 비교."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from core import analysis
from core.db import engine, repo
from core.uiutil import DECISION_LABEL, fmt_pct, session_selector

st.set_page_config(page_title="Macro Compare", page_icon="🌐", layout="wide")
engine.init_db()

st.title("🌐 매크로 메모 & 비교")

session = session_selector()
if session is None:
    st.warning("먼저 **📥 Universe Upload** 에서 종목을 업로드하세요.")
    st.stop()

REGIMES = ["", "risk-on", "risk-off", "골디락스", "인플레", "긴축", "완화", "경기침체", "회복"]

# --- 글로벌 매크로 메모 (종목 무관) ------------------------------------------
st.subheader("글로벌 매크로 뷰 (이 세션)")
g = analysis.get_macro(None, session["id"]) or {}
with st.form("global_macro"):
    g_regime = st.selectbox(
        "현재 국면", REGIMES,
        index=REGIMES.index(g.get("regime_tag")) if g.get("regime_tag") in REGIMES else 0,
    )
    g_thesis = st.text_area("매크로 견해", value=g.get("thesis", ""), height=90)
    g_rationale = st.text_area("근거", value=g.get("rationale", ""), height=90)
    if st.form_submit_button("💾 글로벌 매크로 저장", type="primary"):
        analysis.save_macro(None, session["id"], g_thesis, g_rationale, g_regime)
        st.success("글로벌 매크로 저장됨")

st.divider()

# --- 종목별 매크로 thesis ----------------------------------------------------
candidates = repo.list_candidates(session["id"])
if candidates:
    st.subheader("종목별 매크로 thesis")
    labels = [f'{c["code"]} · {c["name"]} [{DECISION_LABEL[c["decision"]]}]' for c in candidates]
    sel = st.selectbox("종목", range(len(candidates)), format_func=lambda i: labels[i])
    cand = candidates[sel]
    m = analysis.get_macro(cand["security_id"], session["id"]) or {}
    with st.form("name_macro"):
        n_regime = st.selectbox(
            "연관 국면", REGIMES,
            index=REGIMES.index(m.get("regime_tag")) if m.get("regime_tag") in REGIMES else 0,
        )
        n_thesis = st.text_area("이 종목 매크로 thesis", value=m.get("thesis", ""), height=90)
        n_rationale = st.text_area("근거", value=m.get("rationale", ""), height=90)
        if st.form_submit_button("💾 종목 매크로 저장", type="primary"):
            analysis.save_macro(cand["security_id"], session["id"], n_thesis, n_rationale, n_regime)
            st.success(f'{cand["code"]} 매크로 저장됨')

    # --- 비교 표 ------------------------------------------------------------
    st.divider()
    st.subheader("매크로 비교 (전 종목)")
    macro_by_sec = {
        mv["security_id"]: mv for mv in analysis.list_macro_for_session(session["id"])
        if mv["security_id"] is not None
    }
    rows = []
    for c in candidates:
        mv = macro_by_sec.get(c["security_id"], {})
        snap = repo.get_counterfactual(c["candidate_id"]) or {}
        thesis = (mv.get("thesis") or "").strip().replace("\n", " ")
        rows.append(
            {
                "코드": c["code"], "종목": c["name"],
                "결정": DECISION_LABEL.get(c["decision"], c["decision"]),
                "국면": mv.get("regime_tag", ""),
                "thesis": (thesis[:60] + "…") if len(thesis) > 60 else thesis,
                "수익률%": fmt_pct(snap.get("counterfactual_pct")),
            }
        )
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
