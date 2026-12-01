"""SemanticMail — Pragmatic Email Analysis Tool.

One page config, one deployment, two switchable layouts: the Reader (default,
``?view=reader``) and the Classic interface (``?view=classic``). Both share
the cases, the cache and the reading position; only the selected layout and
page render on each run (see ``ui/view_state.py``).
"""

import streamlit as st

from ui.classic import render_classic
from ui.reader import render_reader
from ui.styles import inject_styles
from ui.view_state import CLASSIC, current_view, init_state

# ---------------------------------------------------------------------------
# Page config
# ---------------------------------------------------------------------------
st.set_page_config(
    page_title="SemanticMail",
    page_icon="✉",
    layout="wide",
)

inject_styles()
init_state()

view = current_view()
if view == CLASSIC:
    render_classic(view)
else:
    render_reader(view)
