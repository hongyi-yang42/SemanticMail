"""SemanticMail — Pragmatic Email Analysis Tool."""

import streamlit as st

from data.scenario_labels import scenario_label, thread_title_for_label
from data.threads import THREAD_MAP, build_thread_from_raw
from llm.cache import RUNTIME_LOCAL_DEV, _runtime
from ui.ablation_tab import render_ablation_tab
from ui.draft_tab import render_draft_tab
from ui.inbox_simulator import render_inbox_simulator
from ui.overview_tab import render_overview_tab
from ui.real_data_tab import render_real_data_dashboard
from ui.simulator_tab import render_simulator_tab
from ui.styles import inject_styles
from ui.subtext_tab import render_subtext_tab

# ---------------------------------------------------------------------------
# Page config
# ---------------------------------------------------------------------------
st.set_page_config(
    page_title="SemanticMail",
    page_icon="✉",
    layout="wide",
)

inject_styles()

RUNTIME_ALLOWS_LIVE = _runtime() == RUNTIME_LOCAL_DEV
DEMO_BADGE = (
    "Local development — live model calls are enabled on cache misses"
    if RUNTIME_ALLOWS_LIVE
    else "Precomputed demo — every result was generated ahead of time; nothing is sent to a model"
)
PROJECT_DESCRIPTION = (
    "SemanticMail reads workplace email for what is *meant*, not only what is "
    "*said*: a 4-layer Pragmatic Inference Chain (Grice, Brown & Levinson, "
    "Spencer-Oatey) over Chinese workplace scenarios, with analysis in English."
)

# ---------------------------------------------------------------------------
# Sidebar: mode toggle (top)
# ---------------------------------------------------------------------------
app_mode = st.sidebar.radio(
    "Mode",
    ["Scenario Explorer", "Inbox Simulator (400 Enron)", "Real Data Dashboard"],
    index=0,
    label_visibility="collapsed",
)

if app_mode != "Scenario Explorer":
    st.sidebar.title("SemanticMail")
    st.sidebar.caption(app_mode)
    st.sidebar.caption(DEMO_BADGE)
    st.sidebar.divider()
    st.sidebar.markdown("### About")
    st.sidebar.markdown(PROJECT_DESCRIPTION)

# ---------------------------------------------------------------------------
# Inbox Simulator Mode
# ---------------------------------------------------------------------------
if app_mode == "Inbox Simulator (400 Enron)":
    render_inbox_simulator()

# ---------------------------------------------------------------------------
# Real Data Dashboard Mode
# ---------------------------------------------------------------------------
elif app_mode == "Real Data Dashboard":
    render_real_data_dashboard()

# ---------------------------------------------------------------------------
# Scenario Explorer (default)
# ---------------------------------------------------------------------------
else:
    st.sidebar.title("SemanticMail")
    st.sidebar.caption("Pragmatic Email Analysis")
    st.sidebar.caption(DEMO_BADGE)
    st.sidebar.divider()

    # Paste mode requires local_dev runtime — the public demo is cache-only.
    PASTE_OPTION = "Paste your own email…"
    scenario_options = [scenario_label(title) for title in THREAD_MAP]
    if RUNTIME_ALLOWS_LIVE:
        scenario_options = scenario_options + [PASTE_OPTION]
    selected_label = st.sidebar.selectbox("Scenario", scenario_options)

    if RUNTIME_ALLOWS_LIVE and selected_label == PASTE_OPTION:
        raw_email = st.sidebar.text_area(
            "Paste raw email (with headers)",
            height=220,
            key="paste_email_input",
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
        title = thread_title_for_label(selected_label) or selected_label
        thread_data = THREAD_MAP.get(title)
        if thread_data is None:
            st.error(f"Unknown scenario: {selected_label}")
            st.stop()
        st.sidebar.caption(thread_data.get("scenario", ""))

    st.sidebar.divider()
    st.sidebar.markdown("### About")
    st.sidebar.markdown(PROJECT_DESCRIPTION)

    # -------------------------------------------------------------------
    # Main area: section dispatcher (replaces st.tabs so only the
    # selected section's render function runs on each rerun).
    # -------------------------------------------------------------------
    SECTION_OPTIONS = ["pic", "compare", "strategies", "overview", "ablation"]
    SECTION_LABELS = {
        "pic": "PIC Analysis",
        "compare": "Reply Comparison",
        "strategies": "Reply Strategies",
        "overview": "Thread Overview",
        "ablation": "Ablation",
    }
    section = st.radio(
        "Section",
        SECTION_OPTIONS,
        format_func=lambda s: SECTION_LABELS[s],
        horizontal=True,
        label_visibility="collapsed",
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
