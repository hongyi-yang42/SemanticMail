"""The one row both layouts share: brand on the left, the layout switch at
the right end. Rendered first in every page so the switch is reachable from
anywhere; it is a native tertiary button (keyboard-focusable, low emphasis).
"""

from __future__ import annotations

import streamlit as st

from ui.view_state import READER, view_switch_button


def render_topbar(view: str) -> None:
    layout_name = "Reader" if view == READER else "Classic"
    with st.container(key="sm-topbar"):
        brand, switch = st.columns([5, 1], vertical_alignment="center")
        with brand:
            st.markdown(
                f"**SemanticMail** <span style='opacity:0.6'>· {layout_name} view</span>",
                unsafe_allow_html=True,
            )
        with switch:
            view_switch_button(view, key=f"{view}_view_switch")
