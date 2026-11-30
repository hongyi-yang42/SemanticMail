"""CSS injection for SemanticMail.

Only what native Streamlit widgets cannot express: page padding, literal
wrapped email text, highlight marks, left-aligned button text for the inbox
list, the minimum column widths that let a keyed column row wrap on narrow
screens, and the width-dependent rules that wrapping alone cannot express
(which Replies blocks show, where the Casebook's thread-so-far sits).
Everything else uses theme variables and native containers so light/dark and
narrow layouts keep working.
"""

import streamlit as st


def inject_styles() -> None:
    """Inject the few custom CSS rules the app needs."""
    st.markdown(
        """
        <style>
        /* Streamlit's fixed header (collapse control, Deploy, ⋮) is 60px
           tall and opaque at every width; the first row of the main area
           starts below it so the layout switch in the top-right corner is
           never covered. */
        .block-container {
            padding-top: 4.5rem;
            padding-bottom: 2rem;
            max-width: 1400px;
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

        /* Wording that can be located in the original email: quotes from the
           model's analysis and from the author's signal list, in the body and
           repeated in the interpretation. */
        .sm-hl {
            background: rgba(255, 213, 79, 0.26);
            border-bottom: 2px solid rgba(255, 213, 79, 0.75);
            border-radius: 2px;
            color: inherit;
            padding: 0 0.1em;
        }
        .sm-hl-soft {
            background: transparent;
            border-bottom: 1px dotted rgba(255, 213, 79, 0.85);
            color: inherit;
            padding: 0 0.05em;
        }
        .sm-reading-note {
            font-size: 0.86em;
            line-height: 1.5;
            opacity: 0.8;
        }
        .sm-reading-quote {
            font-size: 0.95em;
            line-height: 1.5;
            margin: 0.15rem 0 0.4rem 0;
        }

        /* Inbox Simulator: email-list rows read left-to-right. Streamlit does
           not nest widgets inside markdown HTML, so the rule is scoped to the
           keyed list container (`st.container(key="sm-inbox-list")`); it only
           changes alignment, never visibility or size. */
        .st-key-sm-inbox-list .stButton > button {
            text-align: left !important;
            justify-content: flex-start !important;
        }

        /* Streamlit columns never stack. A keyed column row may declare a
           minimum width per column; the row already wraps (flex-wrap), so a
           column that cannot honour its minimum drops to its own line and
           grows to the full width. Used for the top row (title | layout
           switch), the case header (title | Choose case), the Casebook
           (email | reading notes) and the two drafts. */
        .st-key-sm-topbar [data-testid="stColumn"],
        .st-key-sm-case-header [data-testid="stColumn"],
        .st-key-sm-casebook [data-testid="stColumn"],
        .st-key-sm-replies-wide [data-testid="stColumn"] {
            flex-grow: 1;
        }
        .st-key-sm-topbar [data-testid="stColumn"]:nth-child(1),
        .st-key-sm-case-header [data-testid="stColumn"]:nth-child(1) {
            min-width: 16rem;
        }
        .st-key-sm-topbar [data-testid="stColumn"]:nth-child(2) {
            min-width: 9.5rem;
        }
        .st-key-sm-case-header [data-testid="stColumn"]:nth-child(2) {
            min-width: 17rem;
        }
        .st-key-sm-casebook [data-testid="stColumn"]:nth-child(1) {
            /* never wider than the row itself: a phone narrower than 24rem
               shows the whole email, not a few pixels of sideways scroll */
            min-width: min(24rem, 100%);
        }
        .st-key-sm-casebook [data-testid="stColumn"]:nth-child(2) {
            min-width: 18rem;
        }
        .st-key-sm-replies-wide [data-testid="stColumn"] {
            min-width: 20rem;
        }

        /* Narrow screens (below 47rem = 752px, where the Casebook's 24rem +
           18rem columns plus gap and page padding stop fitting side by side).
           The Replies page renders every block and hides the ones that do not
           apply: display:none keeps the hidden widgets out of the Tab order.
           Narrow: the wide-screen layout choice and the two side-by-side
           drafts go, the switcher with the chosen draft stays — one tap,
           nothing to pick first. Streamlit wraps each keyed block of the main
           area in a layout wrapper, and an empty wrapper still counts as a
           flex child (a gap of blank space on each side), so the wrapper is
           hidden with the block; the :has() rules sit apart from the plain
           ones so a browser without :has() loses only the gap, not the hiding.
           The Casebook's notes column has stacked under the email; its
           thread-so-far (sm-casebook-history, wrapped the same way, and the
           wrapper is the flex item) moves below the Compare replies button so
           the order reads: key wording, earlier wording, Compare replies, the
           rest of the thread, then the full analysis. */
        @media (max-width: 751.98px) {
            .st-key-sm-replies-layout,
            .st-key-sm-replies-wide {
                display: none;
            }
            [data-testid="stLayoutWrapper"]:has(> .st-key-sm-replies-layout),
            [data-testid="stLayoutWrapper"]:has(> .st-key-sm-replies-wide) {
                display: none;
            }
            .st-key-sm-casebook [data-testid="stLayoutWrapper"]:has(> .st-key-sm-casebook-history) {
                order: 1;
            }
        }
        @media (min-width: 752px) {
            .st-key-sm-replies-narrow {
                display: none;
            }
            [data-testid="stLayoutWrapper"]:has(> .st-key-sm-replies-narrow) {
                display: none;
            }
        }

        /* Holds only the <style> of replies_one_at_a_time_css(); the sheet
           applies from inside a hidden element. */
        .st-key-sm-replies-override {
            display: none;
        }
        [data-testid="stLayoutWrapper"]:has(> .st-key-sm-replies-override) {
            display: none;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def replies_one_at_a_time_css() -> str:
    """The Replies page's extra rule when the reader picks "One at a time" on a
    wide screen: the switcher with the chosen draft takes the place of the two
    side-by-side drafts. Rendered on that page after the global sheet, so it
    wins at equal specificity. A narrow screen needs no override — it shows
    the switcher whatever the choice says."""
    return """
        <style>
        /* Replies, "One at a time" on a wide screen */
        @media (min-width: 752px) {
            .st-key-sm-replies-wide {
                display: none;
            }
            .st-key-sm-replies-narrow {
                display: flex;
            }
            [data-testid="stLayoutWrapper"]:has(> .st-key-sm-replies-wide) {
                display: none;
            }
            [data-testid="stLayoutWrapper"]:has(> .st-key-sm-replies-narrow) {
                display: flex;
            }
        }
        </style>
        """
