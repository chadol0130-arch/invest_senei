"""Page 8 — AI 에이전트 분석 (미너비니·버핏 등 페르소나가 선택 종목을 분석)."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from core import agents
from core.db import engine, repo
from core.uiutil import DECISION_LABEL, session_selector

st.set_page_config(page_title="Agent Analysis", page_icon="🤖", layout="wide")
engine.init_db()

st.title("🤖 AI 에이전트 분석")
st.caption("선택한 종목을 투자 대가 페르소나들이 각자의 관점으로 분석해 보고서를 남깁니다.")

session = session_selector()
if session is None:
    st.warning("먼저 **📥 Universe Upload** 에서 종목을 업로드하세요.")
    st.stop()

# --- 프로바이더 상태 -----------------------------------------------------------
provider = agents.resolve_provider()
if provider is None:
    st.error(
        "LLM 연결이 없습니다. 다음 중 하나를 설정하세요:\n"
        "- 이 PC에 **Claude Code CLI**(`claude`) 설치 — 구독으로 바로 동작 (권장)\n"
        "- `.env`에 `ANTHROPIC_API_KEY=` 설정 (API 과금)\n",
        icon="🔌",
    )
else:
    label = "Anthropic API" if provider == "api" else "로컬 claude CLI (Claude Code)"
    st.success(f"LLM 연결: **{label}** · 모델 `{agents.config.AGENT_MODEL}`", icon="🔌")

# --- 대상 종목 -----------------------------------------------------------------
candidates = repo.list_candidates(session["id"])
include_watch = st.checkbox("🟡 관찰 종목도 포함", value=False)
wanted = {"selected"} | ({"watch"} if include_watch else set())
targets = [c for c in candidates if c["decision"] in wanted]

if not targets:
    st.info("분석할 종목이 없습니다. **📈 Chart Review** 에서 먼저 `🟢 선택`을 해주세요.")
    st.stop()

st.markdown(f"**대상 {len(targets)}종목**: " + " · ".join(
    f'{c["code"]}({c["name"]})' for c in targets))

persona_keys = st.multiselect(
    "분석 에이전트",
    list(agents.PERSONAS.keys()),
    default=list(agents.DEFAULT_PERSONAS),
    format_func=lambda k: f"{agents.PERSONAS[k].emoji} {agents.PERSONAS[k].label}",
)

# --- 실행 ------------------------------------------------------------------------
if st.button("🤖 분석 실행", type="primary", disabled=(provider is None or not persona_keys)):
    total = len(targets) * len(persona_keys)
    prog = st.progress(0.0, text="시작…")
    done, errors = 0, []
    for c in targets:
        ctx = agents.build_context(c["security_id"], session["id"])
        for pk in persona_keys:
            p = agents.PERSONAS[pk]
            prog.progress(done / total, text=f'{c["code"]} × {p.label} 분석 중…')
            try:
                agents.run_agent(pk, c["security_id"], session["id"],
                                 context=ctx, provider=provider)
            except Exception as e:  # noqa: BLE001 — record and continue
                errors.append(f'{c["code"]} × {p.label}: {e}')
            done += 1
    prog.progress(1.0, text="완료")
    if errors:
        st.warning("일부 실패:\n" + "\n".join(f"- {e}" for e in errors))
    st.success(f"분석 완료 ({total - len(errors)}/{total})")
    st.rerun()

# --- 결과 요약 표 -----------------------------------------------------------------
st.divider()
st.subheader("결과 요약")
VERDICT_BADGE = {"매수적합": "🟢 매수적합", "관망": "🟡 관망", "회피": "🔴 회피", None: "—"}

summary_rows = []
latest_by_sec: dict[int, dict[str, dict]] = {}
for c in targets:
    latest = repo.latest_agent_reports(c["security_id"], session["id"])
    latest_by_sec[c["security_id"]] = latest
    row = {"코드": c["code"], "종목": c["name"],
           "결정": DECISION_LABEL.get(c["decision"], c["decision"])}
    for pk in agents.PERSONAS:
        r = latest.get(pk)
        row[agents.PERSONAS[pk].label] = (
            f'{VERDICT_BADGE.get(r["verdict"], r["verdict"] or "—")} ({r["confidence"]}/10)'
            if r else ""
        )
    summary_rows.append(row)

if any(any(v for k, v in row.items() if k not in ("코드", "종목", "결정")) for row in summary_rows):
    st.dataframe(pd.DataFrame(summary_rows), use_container_width=True, hide_index=True)
else:
    st.caption("아직 보고서가 없습니다. 위에서 분석을 실행하세요.")

# --- 보고서 본문 -------------------------------------------------------------------
st.subheader("보고서")
for c in targets:
    latest = latest_by_sec.get(c["security_id"], {})
    if not latest:
        continue
    with st.expander(f'{c["code"]} · {c["name"]}'):
        keys = [k for k in agents.PERSONAS if k in latest]
        tabs = st.tabs([f"{agents.PERSONAS[k].emoji} {agents.PERSONAS[k].label}" for k in keys])
        for tab, k in zip(tabs, keys):
            r = latest[k]
            with tab:
                st.markdown(
                    f'**{VERDICT_BADGE.get(r["verdict"], "—")}** · 확신도 '
                    f'{r["confidence"] or "—"}/10 · {r["created_at"]} · `{r["model"]}`'
                )
                st.markdown(r["report_md"])
