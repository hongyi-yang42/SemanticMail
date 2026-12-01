"""Reader — Thread detail: the three precomputed summary modules and the
three alternative replies for the current case, reusing the Classic
renderers."""

from __future__ import annotations

import streamlit as st

from ui.overview_tab import render_overview_modules
from ui.simulator_tab import render_strategies
from ui.view_state import READER_CASE, go_to_reader_page


def render_reader_detail(thread_data: dict) -> None:
    """The Thread detail page for one case."""
    n = len(thread_data.get("messages", []))
    st.markdown("#### Thread overview")
    st.caption(f"Intent, tasks and a summary over all {n} emails of this case.")
    render_overview_modules(thread_data)

    st.divider()
    st.markdown("#### Reply strategies")
    st.caption("Three alternative replies the last recipient could send, each with a risk assessment and its trade-offs.")
    render_strategies(thread_data, heading_level="#####")

    st.divider()
    st.button("Back to the email", key="reader_detail_back", on_click=go_to_reader_page(READER_CASE))
