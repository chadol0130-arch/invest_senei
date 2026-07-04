"""Page 5 — 매수 기록 (상단에 과거 기록·원칙 학습 서피스)."""
from __future__ import annotations

import datetime as dt

import streamlit as st

from core import learning, trades
from core.db import engine, repo
from core.uiutil import DECISION_LABEL, fmt_pct, session_selector

st.set_page_config(page_title="Trade Entry", page_icon="💵", layout="wide")
engine.init_db()

st.title("💵 매수 기록")

session = session_selector()
if session is None:
    st.warning("먼저 **📥 Universe Upload** 에서 종목을 업로드하세요.")
    st.stop()

candidates = repo.list_candidates(session["id"])
if not candidates:
    st.warning("이 세션에는 후보 종목이 없습니다.")
    st.stop()

order = {"selected": 0, "watch": 1, "undecided": 2, "passed": 3}
candidates = sorted(candidates, key=lambda c: order.get(c["decision"], 9))
labels = [f'{c["code"]} · {c["name"]} [{DECISION_LABEL[c["decision"]]}]' for c in candidates]
sel = st.selectbox("매수 검토 종목", range(len(candidates)), format_func=lambda i: labels[i])
cand = candidates[sel]

# =============================================================================
# 학습 서피스 — 결정 시점에 과거 기록을 자동으로 꺼내 보여준다
# =============================================================================
st.subheader("🧠 과거 기록 (이 결정에 반영)")
records = learning.relevant_records(cand["security_id"], cand.get("sector"))
stats = learning.aggregate_stats()

s1, s2, s3, s4 = st.columns(4)
s1.metric("전체 승률", fmt_pct(stats["win_rate"]) if stats["win_rate"] is not None else "—")
s2.metric("평균 수익(승)", fmt_pct(stats["avg_gain"]))
s3.metric("평균 손실(패)", fmt_pct(stats["avg_loss"]))
s4.metric("기대값", fmt_pct(stats["expectancy"]))

cols = st.columns(2)
with cols[0]:
    st.markdown("**이 종목 과거 매매**")
    if records["prior_trades"]:
        for t in records["prior_trades"]:
            st.write(
                f'· {t["entry_date"]} 매수@{t["entry_price"]:.2f} '
                f'[{t["status"]}] {fmt_pct(t.get("realized_pct"))}'
            )
    else:
        st.caption("기록 없음 (첫 매매)")

    st.markdown("**동일 섹터 매매**")
    if records["sector_trades"]:
        for t in records["sector_trades"][:5]:
            st.write(f'· {t["code"]} {t["name"]} [{t["status"]}] {fmt_pct(t.get("realized_pct"))}')
    else:
        st.caption("동일 섹터 기록 없음")

with cols[1]:
    st.markdown("**과거 교훈(회고)**")
    if records["prior_reviews"]:
        for r in records["prior_reviews"][:5]:
            lesson = r.get("lesson") or r.get("outcome_note") or ""
            tags = f' _{r.get("tags")}_' if r.get("tags") else ""
            st.write(f"· {lesson}{tags}")
    else:
        st.caption("이 종목 관련 회고 없음")

    st.markdown("**과거 정성 분석**")
    if records["prior_analyses"]:
        for a in records["prior_analyses"][:3]:
            st.write(f'· {(a.get("business_desc") or "")[:50]} (확신도 {a.get("rating")})')
    else:
        st.caption("분석 기록 없음")

    st.markdown("**🤖 에이전트 분석**")
    agent_latest = repo.latest_agent_reports(cand["security_id"], session["id"])
    if agent_latest:
        from core.agents import PERSONAS
        badge = {"매수적합": "🟢", "관망": "🟡", "회피": "🔴"}
        for pk, r in agent_latest.items():
            label = PERSONAS[pk].label if pk in PERSONAS else pk
            st.write(f'· {label}: {badge.get(r["verdict"], "—")} '
                     f'{r["verdict"] or "형식오류"} ({r["confidence"] or "—"}/10)')
    else:
        st.caption("보고서 없음 — **🤖 Agent Analysis** 에서 실행")

# --- 원칙 체크리스트 (비차단 게이트) -----------------------------------------
st.divider()
st.markdown("**✅ 매매 원칙 체크리스트** — 지키고 있는지 점검 (강제 아님)")
active = learning.active_principles()
checked: list[str] = []
if active:
    for p in active:
        if st.checkbox(f'[{p.get("category","")}] {p["text"]}', key=f'prin_{p["id"]}'):
            checked.append(p["text"])
    st.caption(f"체크 {len(checked)}/{len(active)}")
else:
    st.caption("등록된 원칙이 없습니다. **📚 Review & Principles** 에서 추가하세요.")

# =============================================================================
# 매수 입력
# =============================================================================
st.divider()
st.subheader("매수 입력")
latest = repo.latest_close(cand["security_id"])
default_price = float(latest[1]) if latest else 0.0

with st.form("buy_form"):
    c1, c2, c3 = st.columns(3)
    entry_date = c1.date_input("매수일", value=dt.date.today())
    entry_price = c2.number_input("매수가", min_value=0.0, value=default_price, step=0.01, format="%.2f")
    qty = c3.number_input("수량", min_value=0.0, value=0.0, step=1.0)
    c4, c5 = st.columns(2)
    stop_price = c4.number_input("손절가 (선택)", min_value=0.0, value=0.0, step=0.01, format="%.2f")
    target_price = c5.number_input("목표가 (선택)", min_value=0.0, value=0.0, step=0.01, format="%.2f")
    thesis = st.text_area("매수 논거 (thesis)", height=110)
    submitted = st.form_submit_button("💵 매수 기록", type="primary")

if submitted:
    if entry_price <= 0:
        st.error("매수가를 입력하세요.")
    else:
        full_thesis = thesis
        if active:
            full_thesis += f"\n\n[원칙 체크: {len(checked)}/{len(active)} 준수]"
            if checked:
                full_thesis += "\n- " + "\n- ".join(checked)
        tid = trades.record_buy(
            cand["security_id"], entry_date.isoformat(), entry_price,
            qty or None, full_thesis,
            stop_price or None, target_price or None, session_id=session["id"],
        )
        st.success(f'매수 기록됨 (trade #{tid}) — {cand["code"]} @ {entry_price:.2f}')
        st.info("➡️ **📊 Performance** 에서 평가손익을 추적하세요.")

# =============================================================================
# 청산
# =============================================================================
st.divider()
st.subheader("청산 (보유 → 매도)")
open_pos = trades.open_trades()
if not open_pos:
    st.caption("보유 중인 포지션이 없습니다.")
else:
    opt = {f'#{t["trade_id"]} {t["code"]} {t["name"]} 매수@{t["entry_price"]:.2f} ({t["entry_date"]})': t
           for t in open_pos}
    pick = st.selectbox("청산할 포지션", list(opt.keys()))
    t = opt[pick]
    with st.form("sell_form"):
        c1, c2 = st.columns(2)
        exit_date = c1.date_input("매도일", value=dt.date.today(), key="exit_date")
        exit_price = c2.number_input("매도가", min_value=0.0, value=float(t["entry_price"]),
                                     step=0.01, format="%.2f")
        if st.form_submit_button("청산 기록", type="primary"):
            realized = trades.record_sell(t["trade_id"], exit_date.isoformat(), exit_price)
            st.success(f"청산됨 — 실현 수익률 {fmt_pct(realized)}")
            st.rerun()
