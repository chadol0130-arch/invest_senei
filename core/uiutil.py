"""Small Streamlit helpers shared across pages (session picking, formatting)."""
from __future__ import annotations

import streamlit as st

from core.db import repo

DECISION_LABEL = {
    "undecided": "⚪ 미정",
    "selected": "🟢 선택",
    "passed": "🔴 패스",
    "watch": "🟡 관찰",
}
DECISION_ORDER = ("selected", "watch", "undecided", "passed")


def get_active_session() -> dict | None:
    """Active session from session_state, falling back to the latest one."""
    sid = st.session_state.get("active_session_id")
    if sid:
        s = repo.get_session(sid)
        if s:
            return s
    s = repo.latest_session()
    if s:
        st.session_state["active_session_id"] = s["id"]
    return s


def session_selector(label: str = "스크리닝 세션", sidebar: bool = True) -> dict | None:
    """Render a session picker; returns the chosen session dict (or None)."""
    sessions = repo.list_sessions()
    if not sessions:
        return None
    options = {f'#{s["id"]} · {s["label"]} ({s["screening_date"]})': s["id"] for s in sessions}
    keys = list(options.keys())
    active = st.session_state.get("active_session_id")
    idx = next((i for i, k in enumerate(keys) if options[k] == active), 0)
    box = st.sidebar if sidebar else st
    chosen = box.selectbox(label, keys, index=idx)
    sid = options[chosen]
    st.session_state["active_session_id"] = sid
    return repo.get_session(sid)


def fmt_pct(v) -> str:
    if v is None:
        return "—"
    try:
        return f"{float(v):+.1f}%"
    except (TypeError, ValueError):
        return "—"
