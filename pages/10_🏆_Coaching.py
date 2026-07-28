"""Page 10 — 🏆 매매 코칭 (미너비니·데이비드 라이언이 내 매매기록 전체를 분석).

전체 매매기록의 지표를 계산해, 두 트레이딩 레전드의 공개 원칙에 근거한 코칭 리포트를
생성한다. 리포트를 저장하고, 제안된 개선 원칙을 앱의 원칙 목록에 바로 등록할 수 있다.
"""
from __future__ import annotations

import streamlit as st

import config
from core import agents, coaching, env_store, learning
from core.db import engine, repo

st.set_page_config(page_title="매매 코칭", page_icon="🏆", layout="wide")
engine.init_db()

st.title("🏆 매매 코칭 — 미너비니 · 데이비드 라이언")
st.caption("내 전체 매매기록을 분석해 두 레전드의 원칙에 근거한 개선 조언을 받습니다. "
           "근거 원칙: `docs/coaching_minervini_ryan.md`. 교육·자기점검용이며 매매 지시가 아닙니다.")

provider = agents.resolve_provider()
if provider is None:
    st.warning("LLM이 연결되지 않았습니다. `ANTHROPIC_API_KEY`(.env) 또는 로컬 `claude` CLI가 필요합니다. "
               "(코칭 생성은 불가하지만 과거 리포트는 아래에서 볼 수 있습니다.)")

# --- 계좌 규모 (자산 대비 % 진단용) -----------------------------------------
acct_kr0, acct_us0 = config.trading_accounts()
with st.expander("💰 계좌 규모 입력 (진입비중 '자산의 몇 %' 진단용)", expanded=not (acct_kr0 or acct_us0)):
    st.caption("각 시장 계좌의 총자산을 넣으면, 각 매매의 진입금액을 자산 대비 %로 진단합니다. "
               "비워두면 원칙 기반 권장치만 제시합니다. (로컬 .env에 저장, 환율 계산 없음)")
    a1, a2 = st.columns(2)
    in_kr = a1.number_input("한국 계좌 (원)", min_value=0.0, value=float(acct_kr0), step=1_000_000.0)
    in_us = a2.number_input("미국 계좌 (달러)", min_value=0.0, value=float(acct_us0), step=1000.0)
    if st.button("계좌 규모 저장"):
        env_store.set_env_var("TRADING_ACCOUNT_KRW", str(in_kr))
        env_store.set_env_var("TRADING_ACCOUNT_USD", str(in_us))
        st.success("저장했습니다.")
        st.rerun()

account_kr, account_us = config.trading_accounts()

# --- 실행 -------------------------------------------------------------------
labels = {k: f"{c.emoji} {c.label}" for k, c in coaching.COACHES.items() if k != "synthesis"}
picked = st.multiselect("코치 선택", list(labels), default=list(coaching.DEFAULT_COACHES),
                        format_func=lambda k: labels[k])
add_synthesis = st.checkbox("두 코치를 종합한 '최종 코칭'도 생성", value=True,
                            disabled=len(picked) < 2)

if st.button("🏆 코칭 받기", type="primary", disabled=(provider is None or not picked)):
    try:
        context, n_closed = coaching.build_journal_context(account_kr, account_us)
        if n_closed == 0:
            st.info("청산된 매매가 없어 일반적 조언 위주가 됩니다. 매매가 쌓인 뒤 다시 받아보세요.")
        results = []
        indiv_reports = []
        for key in picked:
            with st.spinner(f"{labels[key]} 코칭 생성 중…"):
                rep = coaching.run_coach(key, context, provider=provider)
            rid = repo.add_coaching_report(key, config.AGENT_MODEL, rep, n_closed)
            results.append({"key": key, "label": labels[key], "report": rep, "id": rid})
            indiv_reports.append(f"### {coaching.COACHES[key].label}의 코칭\n{rep}")
        if add_synthesis and len(picked) >= 2:
            with st.spinner("🧭 최종 종합 코칭 생성 중…"):
                syn = coaching.run_coach("synthesis", context,
                                         extra="\n\n".join(indiv_reports), provider=provider)
            rid = repo.add_coaching_report("synthesis", config.AGENT_MODEL, syn, n_closed)
            results.append({"key": "synthesis", "label": "🧭 종합 코칭", "report": syn, "id": rid})
        st.session_state["coaching_results"] = results
        st.success(f"코칭 완료 — 리포트 {len(results)}개 생성·저장됨")
    except Exception as e:  # noqa: BLE001
        st.error(f"코칭 생성 실패: {e}")

# --- 결과 표시 + 제안 원칙 등록 ----------------------------------------------
results = st.session_state.get("coaching_results") or []
if results:
    existing = {p["text"].strip() for p in repo.list_principles()}
    tabs = st.tabs([r["label"] for r in results])
    for tab, r in zip(tabs, results):
        with tab:
            st.markdown(r["report"])
            suggestions = coaching.extract_suggested_principles(r["report"])
            new = [(c, t) for c, t in suggestions if t.strip() not in existing]
            if new:
                st.divider()
                st.markdown("**제안 원칙 — 체크해서 내 원칙 목록에 등록**")
                picks = [
                    st.checkbox(f"[{c}] {t}", value=True, key=f"prin_{r['id']}_{i}")
                    for i, (c, t) in enumerate(new)
                ]
                if st.button("선택 원칙 등록", key=f"reg_{r['id']}"):
                    added = 0
                    for (c, t), chk in zip(new, picks):
                        if chk and t.strip() not in existing:
                            learning.add_principle(t.strip(), category=c)
                            existing.add(t.strip())
                            added += 1
                    st.success(f"{added}개 원칙을 등록했습니다. (📚 Review & Principles / 📥 매수기록에 반영)")
                    st.rerun()
            elif suggestions:
                st.caption("제안된 원칙이 이미 모두 등록되어 있습니다.")

# --- 과거 리포트 ------------------------------------------------------------
st.divider()
with st.expander("📜 과거 코칭 리포트"):
    past = repo.list_coaching_reports()
    if not past:
        st.caption("아직 저장된 리포트가 없습니다.")
    for row in past[:20]:
        label = coaching.COACHES.get(row["persona"])
        name = label.label if label else row["persona"]
        st.markdown(f"**{name}** · {row['created_at']} · 청산 {row.get('n_trades')}건")
        st.markdown((row["report_md"] or "")[:400] + " …")
        st.divider()
