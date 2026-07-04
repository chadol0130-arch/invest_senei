"""Page 7 — 매매 회고 · 교훈 태깅 · 매매 원칙 관리."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from core import learning, trades
from core.db import engine
from core.uiutil import fmt_pct

st.set_page_config(page_title="Review & Principles", page_icon="📚", layout="wide")
engine.init_db()

st.title("📚 회고 · 원칙")

tab_review, tab_principles, tab_lessons = st.tabs(["📝 매매 회고", "📐 매매 원칙", "💡 교훈 모음"])

# =============================================================================
# 매매 회고
# =============================================================================
with tab_review:
    all_t = trades.all_trades()
    if not all_t:
        st.info("아직 매매 기록이 없습니다. **💵 Trade Entry** 에서 먼저 매수를 기록하세요.")
    else:
        # 청산 매매를 위로
        all_t = sorted(all_t, key=lambda t: 0 if t["status"] == "closed" else 1)
        opt = {
            f'#{t["trade_id"]} {t["code"]} {t["name"]} [{t["status"]}] {fmt_pct(t.get("realized_pct"))}': t
            for t in all_t
        }
        pick = st.selectbox("매매 선택", list(opt.keys()))
        t = opt[pick]

        with st.form("review_form"):
            outcome = st.text_area("결과 요약", height=80)
            c1, c2 = st.columns(2)
            worked = c1.text_area("잘한 점", height=90)
            failed = c2.text_area("아쉬운 점", height=90)
            lesson = st.text_area("핵심 교훈", height=80)
            tags = st.text_input("태그 (콤마로 구분, 예: 추격매수,손절지연)")
            if st.form_submit_button("💾 회고 저장", type="primary"):
                learning.add_review(t["trade_id"], outcome, worked, failed, lesson, tags)
                st.success("회고 저장됨")
                st.rerun()

        existing = [r for r in learning.list_lessons() if r["trade_id"] == t["trade_id"]]
        if existing:
            st.markdown("**이 매매의 회고**")
            for r in existing:
                st.write(f'· {r.get("lesson") or r.get("outcome_note")}  '
                         f'{("_" + r["tags"] + "_") if r.get("tags") else ""}')

# =============================================================================
# 매매 원칙
# =============================================================================
with tab_principles:
    st.markdown("매수/매도/리스크/심리에 대한 **나만의 규칙**을 등록하면, Trade Entry에서 체크리스트로 뜹니다.")
    with st.form("principle_form", clear_on_submit=True):
        c1, c2 = st.columns([3, 1])
        text = c1.text_input("원칙")
        category = c2.selectbox("분류", ["entry", "exit", "risk", "psychology"])
        if st.form_submit_button("➕ 추가", type="primary") and text.strip():
            learning.add_principle(text.strip(), category)
            st.success("원칙 추가됨")
            st.rerun()

    principles = learning.all_principles()
    if not principles:
        st.caption("등록된 원칙이 없습니다.")
    else:
        for p in principles:
            c1, c2, c3 = st.columns([6, 1, 1])
            status = "🟢" if p["active"] else "⚪"
            c1.markdown(f'{status} **[{p["category"]}]** {p["text"]}')
            if c2.button("토글", key=f'tg_{p["id"]}'):
                learning.set_principle_active(p["id"], not bool(p["active"]))
                st.rerun()
            if c3.button("삭제", key=f'del_{p["id"]}'):
                learning.delete_principle(p["id"])
                st.rerun()

# =============================================================================
# 교훈 모음 + 집계
# =============================================================================
with tab_lessons:
    stats = learning.aggregate_stats()
    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("매매 수", stats["n_trades"])
    m2.metric("승률", fmt_pct(stats["win_rate"]) if stats["win_rate"] is not None else "—")
    m3.metric("평균 수익", fmt_pct(stats["avg_gain"]))
    m4.metric("평균 손실", fmt_pct(stats["avg_loss"]))
    m5.metric("기대값", fmt_pct(stats["expectancy"]))

    st.divider()
    tags = learning.all_tags()
    tag = st.selectbox("태그 필터", ["(전체)"] + tags)
    lessons = learning.list_lessons(None if tag == "(전체)" else tag)
    if lessons:
        df = pd.DataFrame(
            [
                {
                    "종목": f'{r["code"]} {r["name"]}',
                    "실현%": fmt_pct(r.get("realized_pct")),
                    "교훈": r.get("lesson"),
                    "태그": r.get("tags"),
                    "일시": r.get("created_at"),
                }
                for r in lessons
            ]
        )
        st.dataframe(df, use_container_width=True, hide_index=True)
    else:
        st.caption("교훈이 없습니다. 매매 회고를 작성하면 여기에 모입니다.")
