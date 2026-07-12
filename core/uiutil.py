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


def session_folder_nav() -> dict | None:
    """Folder-style session picker: drill 연도 → 월 → 주차 → 일 like a file explorer.
    Returns the currently active session dict (or None if none chosen yet)."""
    from core import screening, session_nav

    sessions = repo.list_sessions()
    if not sessions:
        return None
    tree = session_nav.build_tree(sessions)

    y = st.session_state.get("nav_y")
    m = st.session_state.get("nav_m")
    w = st.session_state.get("nav_w")
    # Drop stale selections that no longer exist in the tree.
    if y not in tree:
        y = m = w = None
    elif m not in tree.get(y, {}):
        m = w = None
    elif w not in tree.get(y, {}).get(m, {}):
        w = None
    st.session_state["nav_y"], st.session_state["nav_m"], st.session_state["nav_w"] = y, m, w

    # --- breadcrumb (click a segment to jump back up) ---
    crumbs = [("🗂 전체", (None, None, None))]
    if y is not None:
        crumbs.append((f"📂 {y}", (y, None, None)))
    if m is not None:
        crumbs.append((f"{m}월", (y, m, None)))
    if w is not None:
        crumbs.append((f"{w}주차", (y, m, w)))
    ccols = st.columns(len(crumbs) + 2)
    for i, (lbl, (py, pm, pw)) in enumerate(crumbs):
        if ccols[i].button(lbl, key=f"crumb_{i}"):
            st.session_state.update(nav_y=py, nav_m=pm, nav_w=pw)
            st.rerun()

    def _grid(items):
        for base in range(0, len(items), 6):
            row = items[base:base + 6]
            cols = st.columns(6)
            for j, (lbl, upd) in enumerate(row):
                if cols[j].button(lbl, key=f"nav_{base + j}_{lbl}", use_container_width=True):
                    st.session_state.update(upd)
                    st.rerun()

    if y is None:
        _grid([(f"📁 {yy}", {"nav_y": yy}) for yy in sorted(tree, reverse=True)])
    elif m is None:
        _grid([(f"📁 {mm}월", {"nav_m": mm}) for mm in sorted(tree[y], reverse=True)])
    elif w is None:
        _grid([(f"📁 {ww}주차", {"nav_w": ww}) for ww in sorted(tree[y][m])])
    else:  # day level → each day's session(s)
        for dd in sorted(tree[y][m][w]):
            for s in tree[y][m][w][dd]:
                cnt = screening.decision_counts(s["id"])
                total = sum(cnt.values())
                decided = total - cnt.get("undecided", 0)
                active = st.session_state.get("active_session_id") == s["id"]
                if st.button(f'📄 {dd}일 · {s["label"]} · 선별 {decided}/{total}',
                             key=f"daysess_{s['id']}", use_container_width=True,
                             type="primary" if active else "secondary"):
                    st.session_state["active_session_id"] = s["id"]
                    st.rerun()

    active_id = st.session_state.get("active_session_id")
    return repo.get_session(active_id) if active_id else None


def fmt_pct(v) -> str:
    if v is None:
        return "—"
    try:
        return f"{float(v):+.1f}%"
    except (TypeError, ValueError):
        return "—"
