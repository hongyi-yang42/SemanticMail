"""CSS injection for SemanticMail.

Only what native Streamlit widgets cannot express: page padding, literal
wrapped email text, and left-aligned button text (the inbox list reads as
email rows). Everything else uses theme variables and native containers so
light/dark and narrow layouts keep working.
"""

import streamlit as st


def inject_styles() -> None:
    """Inject the few custom CSS rules the app needs."""
    st.markdown(
        """
        <style>
        .block-container {
            padding-top: 2rem;
            padding-bottom: 2rem;
            max-width: 1400px;
        }

        /* Narrow screens: the collapsed-sidebar control sits over the top-left
           of the main area; keep the section switcher clear of it. */
        @media (max-width: 640px) {
            .block-container {
                padding-top: 3.4rem;
            }
        }

        /* Literal email text: no markdown, wraps at container width */
        .sm-email-body {
            white-space: pre-wrap;
            word-break: break-word;
            overflow-wrap: anywhere;
            line-height: 1.55;
            margin-top: 0.4rem;
        }
        .sm-email-meta {
            font-size: 0.85em;
            line-height: 1.5;
        }
        .sm-email-meta-key {
            display: inline-block;
            min-width: 3.6em;
            opacity: 0.65;
        }

        /* Inbox Simulator: email-list rows read left-to-right. Streamlit does
           not nest widgets inside markdown HTML, so this cannot be scoped to
           the list; it only changes alignment, never visibility or size. */
        .stButton > button {
            text-align: left !important;
            justify-content: flex-start !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
