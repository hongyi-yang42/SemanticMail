"""Reader — Data & methods: how the readings are produced and what the
mailbox pipeline holds. The three prompting conditions are shown for the
current case (and lead back to it); the mailbox data reuses the Real Data
Dashboard renderers and is about the whole snapshot, not the case."""

from __future__ import annotations

from typing import Optional

import streamlit as st

from ui.ablation_tab import render_ablation
from ui.real_data_tab import render_real_data_dashboard
from ui.view_state import (
    METHODS_CONDITIONS,
    METHODS_TAB_LABELS,
    METHODS_TABS,
    READER_CASE,
    READER_DETAIL,
    READER_REPLIES,
    go_to_reader_page,
)


def methods_tab() -> str:
    """The Data & methods sub-page open now (session state)."""
    tab = st.session_state.get("nav_methods_tab", METHODS_CONDITIONS)
    return tab if tab in METHODS_TABS else METHODS_CONDITIONS


def _set_tab(tab: str) -> None:
    if tab in METHODS_TABS:
        st.session_state["nav_methods_tab"] = tab


def render_reader_methods(thread_data: Optional[dict]) -> None:
    """The Data & methods page. ``thread_data`` is the current case for the
    prompting-conditions sub-page; ``None`` is enough for the mailbox
    sub-page, which is about the whole snapshot."""
    tab = methods_tab()
    with st.container(key="sm-methods-nav"):
        cols = st.columns(len(METHODS_TABS))
        for col, candidate in zip(cols, METHODS_TABS):
            with col:
                st.button(
                    METHODS_TAB_LABELS[candidate],
                    key=f"reader_methods_tab_{candidate}",
                    type="secondary" if candidate == tab else "tertiary",
                    use_container_width=True,
                    on_click=_set_tab,
                    args=(candidate,),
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
