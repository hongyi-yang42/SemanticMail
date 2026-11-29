"""Reader — Data & methods: how the readings are produced and what the
mailbox pipeline holds. The three prompting conditions are shown for the
current case (and lead back to it); the mailbox data reuses the Real Data
Dashboard renderers."""

from __future__ import annotations

import streamlit as st

from ui.ablation_tab import render_ablation
from ui.real_data_tab import render_real_data_dashboard
from ui.view_state import (
    METHODS_CONDITIONS,
    METHODS_TABS,
    METHODS_TAB_LABELS,
    READER_CASE,
    READER_DETAIL,
    READER_REPLIES,
    go_to_reader_page,
    synced,
)


def _tab() -> str:
    tab = st.session_state.get("nav_methods_tab", METHODS_CONDITIONS)
    return tab if tab in METHODS_TABS else METHODS_CONDITIONS


def _write_tab() -> None:
    st.session_state["nav_methods_tab"] = st.session_state["reader_methods_tab"]


def render_reader_methods(thread_data: dict) -> None:
    """The Data & methods page for one case."""
    tab = _tab()
    synced("reader_methods_tab", tab)
    st.radio(
        "Section",
        METHODS_TABS,
        index=METHODS_TABS.index(tab),
        format_func=lambda t: METHODS_TAB_LABELS[t],
        horizontal=True,
        label_visibility="collapsed",
        key="reader_methods_tab",
        on_change=_write_tab,
    )

    if tab == METHODS_CONDITIONS:
        st.markdown("#### Three prompting conditions · this case")
        st.caption(
            "The same emails analysed under three prompts with the same JSON schema enforced. "
            "One precomputed run per condition; the comparison reports what each returned."
        )
        render_ablation(thread_data)
    else:
        st.markdown("#### Mailbox data")
        st.caption(
            "Pipeline output over the Enron inbox snapshot: triage distribution, contacts, "
            "the obligation ledger and the memory index. Choose a case with the selector above; "
            "open a single email under Enron inbox."
        )
        render_real_data_dashboard()

    st.divider()
    col_case, col_replies, col_detail = st.columns(3)
    with col_case:
        st.button("Back to the case", key="reader_methods_back", on_click=go_to_reader_page(READER_CASE), use_container_width=True)
    with col_replies:
        st.button("Compare replies", key="reader_methods_replies", on_click=go_to_reader_page(READER_REPLIES), use_container_width=True)
    with col_detail:
        st.button("Thread detail", key="reader_methods_detail", on_click=go_to_reader_page(READER_DETAIL), use_container_width=True)
