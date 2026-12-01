"""Classic layout — the interface that existed before the Reader, unchanged in
behaviour: sidebar mode radio (Scenario Explorer / Inbox Simulator / Real Data
Dashboard), the Scenario Explorer's five sections, and the local_dev paste
mode. Its widgets carry ``classic_`` keys and are views onto the shared
navigation state, so a switch to the Reader and back lands on the same case
and section.
"""

from __future__ import annotations

import streamlit as st

from data.threads import THREAD_MAP, build_thread_from_raw
from llm.cache import RUNTIME_LOCAL_DEV, _runtime
from ui.ablation_tab import render_ablation_tab
from ui.draft_tab import render_draft_tab
from ui.inbox_simulator import render_inbox_simulator
from ui.overview_tab import render_overview_tab
from ui.real_data_tab import render_real_data_dashboard
from ui.simulator_tab import render_simulator_tab
from ui.subtext_tab import render_subtext_tab
from ui.topbar import render_topbar
from ui.view_state import (
    CLASSIC_DATA,
    CLASSIC_INBOX,
    CLASSIC_SCENARIO,
    PASTE_OPTION,
    allows_paste,
    case_for_label,
    case_options,
    classic_mode,
    classic_section,
    current_case,
    label_for_case,
    set_case,
    set_classic_section,
    synced,
)

SECTION_OPTIONS = ["pic", "compare", "strategies", "overview", "ablation"]
SECTION_LABELS = {
    "pic": "PIC Analysis",
    "compare": "Reply Comparison",
    "strategies": "Reply Strategies",
    "overview": "Thread Overview",
    "ablation": "Ablation",
}
MODE_OPTIONS = [CLASSIC_SCENARIO, CLASSIC_INBOX, CLASSIC_DATA]
MODE_LABELS = {
    CLASSIC_SCENARIO: "Scenario Explorer",
    CLASSIC_INBOX: "Inbox Simulator (400 Enron)",
    CLASSIC_DATA: "Real Data Dashboard",
}

PROJECT_DESCRIPTION = (
    "SemanticMail reads workplace email for what is *meant*, not only what is "
    "*said*: a 4-layer Pragmatic Inference Chain (Grice, Brown & Levinson, "
    "Spencer-Oatey) over Chinese workplace scenarios, with analysis in English."
)


def _demo_badge() -> str:
    """Evaluated per run (not at import) so the runtime can change between
    runs — tests and the CLI import this module once per process."""
    if _runtime() == RUNTIME_LOCAL_DEV:
        return "Local development — live model calls are enabled on cache misses"
    return "Precomputed demo — every result was generated ahead of time; nothing is sent to a model"


# ---------------------------------------------------------------------------
# Widget → canonical value
# ---------------------------------------------------------------------------


def _write_case() -> None:
    set_case(case_for_label(st.session_state["classic_scenario"]))


def _write_section() -> None:
    set_classic_section(st.session_state["classic_section"])


def _write_mode() -> None:
    st.session_state["nav_classic_mode"] = st.session_state["classic_mode"]


def _write_paste() -> None:
    st.session_state["nav_paste_text"] = st.session_state["classic_paste_input"]


# ---------------------------------------------------------------------------
# Scenario Explorer
# ---------------------------------------------------------------------------


def _render_sidebar(mode: str) -> None:
    st.sidebar.title("SemanticMail")
    st.sidebar.caption("Pragmatic Email Analysis" if mode == CLASSIC_SCENARIO else MODE_LABELS[mode])
    st.sidebar.caption(_demo_badge())
    st.sidebar.divider()


def _render_scenario_explorer() -> None:
    # Paste mode requires local_dev runtime — the public demo is cache-only.
    options = case_options()
    expected = label_for_case(current_case())
    synced("classic_scenario", expected)
    selected_label = st.sidebar.selectbox(
        "Scenario", options, index=options.index(expected),
        key="classic_scenario", on_change=_write_case,
    )

    if allows_paste() and selected_label == PASTE_OPTION:
        pasted = st.session_state.get("nav_paste_text", "")
        synced("classic_paste_input", pasted)
        raw_email = st.sidebar.text_area(
            "Paste raw email (with headers)",
            height=220,
            value=pasted,
            key="classic_paste_input",
            on_change=_write_paste,
            help=(
                "Paste an email in RFC 822 / .eml format: From/To/Subject/Date "
                "headers, then a blank line, then the body. Loose body-only "
                "paste is also accepted."
            ),
        )
        if raw_email and raw_email.strip():
            thread_data = build_thread_from_raw(raw_email)
        else:
            st.info("Paste an email in the sidebar to begin ad-hoc pragmatic analysis.")
            st.stop()
    else:
        title = case_for_label(selected_label)
        thread_data = THREAD_MAP.get(title)
        if thread_data is None:
            st.error(f"Unknown scenario: {selected_label}")
            st.stop()
        st.sidebar.caption(thread_data.get("scenario", ""))

    st.sidebar.divider()
    st.sidebar.markdown("### About")
    st.sidebar.markdown(PROJECT_DESCRIPTION)

    # Main area: section dispatcher (replaces st.tabs so only the
    # selected section's render function runs on each rerun).
    expected_section = classic_section()
    synced("classic_section", expected_section)
    section = st.radio(
        "Section",
        SECTION_OPTIONS,
        index=SECTION_OPTIONS.index(expected_section),
        format_func=lambda s: SECTION_LABELS[s],
        horizontal=True,
        label_visibility="collapsed",
        key="classic_section",
        on_change=_write_section,
    )

    if section == "pic":
        render_subtext_tab(thread_data)
    elif section == "compare":
        render_draft_tab(thread_data)
    elif section == "strategies":
        render_simulator_tab(thread_data)
    elif section == "overview":
        render_overview_tab(thread_data)
    elif section == "ablation":
        render_ablation_tab(thread_data)


# ---------------------------------------------------------------------------
# Layout
# ---------------------------------------------------------------------------


def render_classic(view: str) -> None:
    """Render the Classic layout for the current reading position."""
    render_topbar(view)

    expected_mode = classic_mode()
    synced("classic_mode", expected_mode)
    app_mode = st.sidebar.radio(
        "Mode",
        MODE_OPTIONS,
        index=MODE_OPTIONS.index(expected_mode),
        format_func=lambda m: MODE_LABELS[m],
        label_visibility="collapsed",
        key="classic_mode",
        on_change=_write_mode,
    )

    if app_mode == CLASSIC_INBOX:
        _render_sidebar(app_mode)
        st.sidebar.markdown("### About")
        st.sidebar.markdown(PROJECT_DESCRIPTION)
        render_inbox_simulator()
    elif app_mode == CLASSIC_DATA:
        _render_sidebar(app_mode)
        st.sidebar.markdown("### About")
        st.sidebar.markdown(PROJECT_DESCRIPTION)
        render_real_data_dashboard()
    else:
        _render_sidebar(app_mode)
        _render_scenario_explorer()
