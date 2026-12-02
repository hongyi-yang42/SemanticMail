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

# ---------------------------------------------------------------------------
# Keyed blocks and the box Streamlit puts around them
# ---------------------------------------------------------------------------

#: The box around a ``st.container(key=…)`` — a direct child of the parent
#: vertical block, and so the real flex item. Streamlit 1.56 (dev machines)
#: calls it a layout wrapper; 1.44 (the pinned version) a border wrapper.
_WRAPPER = ':is([data-testid="stLayoutWrapper"], [data-testid="stVerticalBlockBorderWrapper"])'


def _wrapper_of(key: str) -> str:
    """Selector for the box around keyed block ``key`` *as a flex item* of its
    vertical block — so an outer box that merely contains the block (the one
    around a whole page section) does not match."""
    return f'[data-testid="stVerticalBlock"] > {_WRAPPER}:has(.st-key-{key})'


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
        .sm-email-meta div {
            line-height: 1.5;
        }
        .sm-email-meta-key {
            display: inline-block;
            min-width: 3.6em;
            opacity: 0.65;
        }
        /* What changed in the audience since the previous email (header notes) */
        .sm-email-meta-note {
            opacity: 0.7;
        }

        /* Which kind of material a block is: the email as sent, the model's
           reading, the author's notes, a note verified against the emails.
           A small label with a coloured bar — text always says which. */
        .sm-kind {
            font-size: 0.8em;
            font-weight: 600;
            letter-spacing: 0.02em;
            line-height: 1.4;
            padding-left: 0.5em;
            border-left: 3px solid transparent;
            margin: 0 0 0.3rem 0;
        }
        .sm-kind-source { border-color: transparent; opacity: 0.75; }
        .sm-kind-model { border-color: var(--primary-color); }
        .sm-kind-author { border-color: rgba(255, 213, 79, 0.8); }
        .sm-kind-checked { border-color: #2e9e5b; }
        .sm-note { opacity: 0.7; }
        .sm-missing { font-style: italic; opacity: 0.7; }

        /* Aligned comparison (Data & methods · prompting conditions): one
           metric per row, one condition per column; a thin grid, no card
           per condition, so the eye compares along a line on any width. */
        table.sm-compare {
            width: 100%;
            border-collapse: collapse;
            font-size: 0.9em;
            line-height: 1.45;
            table-layout: fixed;
            margin: 0.25rem 0 0.5rem 0;
        }
        table.sm-compare th, table.sm-compare td {
            text-align: left;
            vertical-align: top;
            padding: 0.45rem 0.6rem;
            border-bottom: 1px solid rgba(128, 128, 128, 0.25);
            overflow-wrap: anywhere;
        }
        table.sm-compare thead th {
            font-weight: 600;
            border-bottom: 1px solid rgba(128, 128, 128, 0.5);
        }
        table.sm-compare tbody th {
            font-weight: 600;
            width: 22%;
        }
        table.sm-compare td.sm-cell-missing { opacity: 0.8; }
        /* Narrow screen: one block per metric, each value in front of its
           condition name (from data-label), so the three stay comparable
           without squeezing four columns into a phone. */
        @media (max-width: 751.98px) {
            table.sm-compare thead { display: none; }
            table.sm-compare tbody, table.sm-compare tr, table.sm-compare tbody th, table.sm-compare td { display: block; }
            table.sm-compare tr { padding: 0.5rem 0; border-bottom: 1px solid rgba(128, 128, 128, 0.35); }
            table.sm-compare tbody th { width: auto; padding: 0 0 0.25rem 0; border: none; }
            table.sm-compare td { display: flex; gap: 0.6rem; padding: 0.2rem 0; border: none; }
            table.sm-compare td::before {
                content: attr(data-label);
                flex: 0 0 7.5rem;
                font-weight: 600;
                opacity: 0.85;
            }
        }

        /* Counts with their denominators (Mailbox data) */
        table.sm-counts {
            width: 100%;
            border-collapse: collapse;
            font-size: 0.9em;
            line-height: 1.45;
        }
        table.sm-counts th, table.sm-counts td {
            text-align: left;
            vertical-align: top;
            padding: 0.35rem 0.5rem 0.35rem 0;
            border-bottom: 1px solid rgba(128, 128, 128, 0.2);
        }
        table.sm-counts tbody th { font-weight: 500; width: 42%; }
        table.sm-counts td.sm-count { font-weight: 600; font-size: 1.15em; white-space: nowrap; padding-right: 0.8rem; }
        .sm-bars { margin: 0.2rem 0; }
        .sm-bar {
            display: flex;
            align-items: center;
            gap: 0.6rem;
            margin: 0.3rem 0;
            font-size: 0.88em;
            line-height: 1.5;
        }
        .sm-bar-label { flex: 0 0 9.5rem; }
        .sm-bar-track { flex: 1 1 auto; height: 0.8rem; background: rgba(128, 128, 128, 0.18); border-radius: 3px; overflow: hidden; }
        .sm-bar-fill { display: block; height: 100%; }
        .sm-bar-value { flex: 0 0 auto; white-space: nowrap; }
        @media (max-width: 751.98px) {
            .sm-bar-label { flex-basis: 7rem; }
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

        /* Row lists — the Enron results, the Casebook's thread list and timing
           lines — read left-to-right. Streamlit does not nest widgets inside
           markdown HTML, so the rule is scoped to the keyed list containers;
           it only changes alignment, never visibility or size. */
        .st-key-sm-inbox-list .stButton > button,
        .st-key-sm-thread-list button,
        .st-key-sm-timing button {
            text-align: left !important;
            justify-content: flex-start !important;
        }
        /* The rows are a list: the space between them is the list's, not a
           paragraph gap. */
        .st-key-sm-thread-list [data-testid="stElementContainer"],
        .st-key-sm-timing [data-testid="stElementContainer"] {
            margin-top: -0.4rem;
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
        /* Enron inbox: results beside the reading area; when the two stop
           fitting, the row wraps and the results stack above the detail.
           Only the row's own two columns — a descendant selector would also
           catch the filter columns inside the results and widen them. */
        .st-key-sm-inbox > [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(1) {
            min-width: min(20rem, 100%);
        }
        .st-key-sm-inbox > [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(2) {
            min-width: min(24rem, 100%);
        }
        /* Button rows (the Reader pages, the Data & methods sub-pages, the
           Thread detail actions, the inbox's placeholder actions): one button per column, each column only as
           wide as its button, so the buttons pack from the left and the row
           wraps on a narrow screen instead of squeezing five labels into one
           line. Streamlit feeds each column's measured width back as a fixed
           pixel width on the column's inner block and on the button's element
           container; left alone that freezes whatever the first frame
           measured, so both are released here too. */
        .st-key-sm-page-nav [data-testid="stColumn"],
        .st-key-sm-methods-nav [data-testid="stColumn"],
        .st-key-sm-detail-actions [data-testid="stColumn"],
        .st-key-sm-inbox-actions [data-testid="stColumn"] {
            flex: 0 1 auto;
            width: auto;
            min-width: min-content;
        }
        .st-key-sm-page-nav [data-testid="stVerticalBlock"],
        .st-key-sm-methods-nav [data-testid="stVerticalBlock"],
        .st-key-sm-detail-actions [data-testid="stVerticalBlock"],
        .st-key-sm-inbox-actions [data-testid="stVerticalBlock"] {
            width: auto;
        }
        .st-key-sm-page-nav [data-testid="stElementContainer"],
        .st-key-sm-methods-nav [data-testid="stElementContainer"],
        .st-key-sm-detail-actions [data-testid="stElementContainer"],
        .st-key-sm-inbox-actions [data-testid="stElementContainer"] {
            width: auto !important;
        }
        .st-key-sm-page-nav button p,
        .st-key-sm-methods-nav button p,
        .st-key-sm-detail-actions button p,
        .st-key-sm-inbox-actions button p {
            white-space: nowrap;
        }

        </style>
        """
        + _width_rules()
        + first_visit_css(),
        unsafe_allow_html=True,
    )


def _width_rules() -> str:
    """The rules that depend on the screen width, in a second <style> inside
    the same element (a separate element would cost a gap of blank space).
    Rendered from Python so the wrapper selectors stay in step with
    :func:`replies_one_at_a_time_css`."""
    return f"""
        <style>
        /* Narrow screens (below 47rem = 752px, where the Casebook's 24rem +
           18rem columns plus gap and page padding stop fitting side by side).
           The Replies page renders every block and hides the ones that do not
           apply: display:none keeps the hidden widgets out of the Tab order.
           Narrow: the wide-screen layout choice and the two side-by-side
           drafts go, the switcher with the chosen draft stays — one tap,
           nothing to pick first. Streamlit puts a box around each keyed block
           and that box is the flex item; an empty box still counts (a gap of
           blank space on each side), so the box is hidden with the block. The
           :has() rules sit apart from the plain ones so a browser without
           :has() loses only the gap, not the hiding. The Casebook's notes
           column has stacked under the email; its thread-so-far
           (sm-casebook-history) moves below the Compare replies button — the
           order on the box, scoped to the casebook so the box around the whole
           casebook section, which also contains it, is untouched — so the
           order reads: key wording, earlier wording, Compare replies, the rest
           of the thread, then the full analysis. */
        @media (max-width: 751.98px) {{
            .st-key-sm-replies-layout,
            .st-key-sm-replies-wide {{
                display: none;
            }}
            {_wrapper_of("sm-replies-layout")},
            {_wrapper_of("sm-replies-wide")} {{
                display: none;
            }}
            .st-key-sm-casebook {_wrapper_of("sm-casebook-history")} {{
                order: 1;
            }}
        }}
        @media (min-width: 752px) {{
            .st-key-sm-replies-narrow {{
                display: none;
            }}
            {_wrapper_of("sm-replies-narrow")} {{
                display: none;
            }}
        }}

        /* Holds only the <style> of replies_one_at_a_time_css(); the sheet
           applies from inside a hidden element. */
        .st-key-sm-replies-override {{
            display: none;
        }}
        {_wrapper_of("sm-replies-override")} {{
            display: none;
        }}
        </style>
        """


def replies_one_at_a_time_css() -> str:
    """The Replies page's extra rule when the reader picks "One at a time" on a
    wide screen: the switcher with the chosen draft takes the place of the two
    side-by-side drafts. Rendered on that page after the global sheet, so it
    wins at equal specificity. A narrow screen needs no override — it shows
    the switcher whatever the choice says."""
    return f"""
        <style>
        /* Replies, "One at a time" on a wide screen */
        @media (min-width: 752px) {{
            .st-key-sm-replies-wide {{
                display: none;
            }}
            .st-key-sm-replies-narrow {{
                display: flex;
            }}
            {_wrapper_of("sm-replies-wide")} {{
                display: none;
            }}
            {_wrapper_of("sm-replies-narrow")} {{
                display: flex;
                flex-direction: column;
            }}
        }}
        </style>
        """


def first_visit_css() -> str:
    """The first-visit page (``ui/reader_first_visit.py``): one centred
    paper-white sheet whose colours are set here, not taken from the theme, so
    it reads the same under the dark theme. Everything is scoped to the keyed
    root and written as ``.st-key-sm-first-visit x``: Streamlit styles
    markdown's ``h1``/``h2``/``p``/``blockquote`` through one emotion class
    plus the element (``.st-emotion-cache-… h1``, 0,1,1), which a bare class
    cannot beat.

    Streamlit 1.44 facts the layout selectors rest on (checked in the browser):
    a keyed block is a flex column (gap 16px) two levels below its border
    wrapper, and a nested keyed block holding a flex row is sized to its
    min-content — so the rows here are the keyed blocks themselves, the
    controls directly inside them; a button is ``stElementContainer >
    stButton > button`` and the element container is a direct child of the
    keyed block (a block that Streamlit sizes to the full width, so a row of
    them needs ``width: auto``); ``st.markdown`` containers carry
    ``margin-bottom: -16px`` to cancel the block gap, which the page's own
    ``gap: 0`` would otherwise turn into an overlap; ``h1`` from markdown comes
    with an anchor link (hidden here, so it is out of the Tab order);
    ``st.popover`` has no ``key``, so its trigger is reached through the keyed
    header block. The breakpoint is the project's 752px. Below it the two
    entries of the brand bar are repeated in the footer with their own keys;
    the pair that does not apply is ``display: none`` with its element
    container, so it is neither laid out nor focusable."""
    return """
        <style>
        /* ---- First-visit page ---- */
        .st-key-sm-first-visit {
            --fv-paper: #FCFCF9;
            --fv-ink: #192621;
            --fv-ink-2: #4D5E55;
            --fv-green: #245745;
            --fv-green-dark: #1B4636;
            --fv-label: #3B6151;
            --fv-rule: #D4DCD5;
            --fv-mark: #EFDF9F;
            --fv-quote: #487761;
            box-sizing: border-box;
            max-width: 1052px;
            margin: 0 auto;
            padding: 0 47px;
            gap: 0;
            background: var(--fv-paper);
            color: var(--fv-ink);
            font-family: Arial, Helvetica, sans-serif;
            border-radius: 8px;
        }
        .st-key-sm-first-visit [data-testid="stMarkdownContainer"] { margin-bottom: 0; }
        .st-key-sm-first-visit [data-testid="stMarkdownContainer"] p { margin: 0; padding: 0; }
        .st-key-sm-first-visit [data-testid="stHeaderActionElements"] { display: none; }
        /* the element that holds the stylesheet is the first child of the main
           block: empty, but the block's 16px gap still counts — only here */
        .block-container:has(.st-key-sm-first-visit) [data-testid="stElementContainer"]:has(> [data-testid="stMarkdown"] > [data-testid="stMarkdownContainer"] > style) {
            display: none;
        }
        .st-key-sm-first-visit [data-testid="stMarkdownContainer"], .st-key-sm-first-visit button,
        .st-key-sm-first-visit summary, .st-key-sm-first-visit [data-testid="stExpander"] p {
            font-family: Arial, Helvetica, sans-serif;
        }
        .st-key-sm-first-visit h1, .st-key-sm-first-visit h2, .st-key-sm-first-visit h3,
        .st-key-sm-first-visit p, .st-key-sm-first-visit blockquote, .st-key-sm-first-visit mark {
            font-family: Arial, Helvetica, sans-serif;
            padding: 0;
        }

        /* Brand bar: the brand on the left (it takes the remaining width), the
           entries packed at the right, a rule under it */
        .st-key-sm-first-header {
            flex-direction: row;
            flex: 0 0 auto;  /* a flex item ignores height unless its basis is auto */
            align-items: center;
            gap: 4px;
            height: 76px;
            border-bottom: 1px solid var(--fv-rule);
        }
        .st-key-sm-first-header > [data-testid] { flex: 0 0 auto; width: auto !important; }
        .st-key-sm-first-header > [data-testid="stElementContainer"]:has(.sm-fv-brand) { flex: 1 1 auto; }
        .st-key-sm-first-visit .sm-fv-brand { font-size: 22px; font-weight: 700; color: var(--fv-ink); letter-spacing: -0.01em; }

        /* Quiet entries: text in the link green, a 44px touch target, the
           native focus ring kept (outlined in the same green) */
        .st-key-sm-first-visit button[data-testid="stBaseButton-tertiary"],
        .st-key-sm-first-visit button[data-testid="stPopoverButton"] {
            min-height: 44px;
            padding: 0 8px;
            border-radius: 5px;
            background: transparent;
            border-color: transparent;
            color: var(--fv-green);
            font-size: 15px;
            font-weight: 500;
        }
        .st-key-sm-first-visit button[data-testid="stBaseButton-tertiary"] p,
        .st-key-sm-first-visit button[data-testid="stPopoverButton"] p { font-size: 15px; font-weight: 500; color: var(--fv-green); }
        .st-key-sm-first-visit button[data-testid="stBaseButton-tertiary"]:hover,
        .st-key-sm-first-visit button[data-testid="stPopoverButton"]:hover { background: rgba(36, 87, 69, 0.08); color: var(--fv-green-dark); }
        .st-key-sm-first-visit button[data-testid="stBaseButton-tertiary"]:focus-visible,
        .st-key-sm-first-visit button[data-testid="stPopoverButton"]:focus-visible,
        .st-key-sm-first-visit button[data-testid="stBaseButton-primary"]:focus-visible {
            outline: 2px solid var(--fv-green);
            outline-offset: 2px;
        }

        /* Hero: the one H1, the subtitle, then a rule */
        .st-key-sm-first-intro { padding: 34px 0 26px; border-bottom: 1px solid var(--fv-rule); }
        .st-key-sm-first-visit .sm-fv-headline {
            margin: 0;
            font-size: 41px;
            line-height: 1.1;
            font-weight: 700;
            letter-spacing: -0.015em;
            color: var(--fv-ink);
        }
        .st-key-sm-first-visit .sm-fv-subtitle { margin: 10px 0 0; font-size: 18px; line-height: 1.4; color: var(--fv-ink-2); }

        /* The email and the earlier reply beside it — 55 : 45, the aside behind a rule */
        .st-key-sm-first-story { padding-top: 36px; }
        .st-key-sm-first-visit .sm-fv-story {
            display: grid;
            grid-template-columns: minmax(0, 55fr) minmax(0, 45fr);
        }
        .st-key-sm-first-visit .sm-fv-subject { margin: 0; font-size: 23px; line-height: 1.2; font-weight: 650; color: var(--fv-ink); }
        .st-key-sm-first-visit .sm-fv-meta { margin-top: 8px; font-size: 15px; line-height: 1.4; color: var(--fv-ink-2); }
        .st-key-sm-first-visit .sm-fv-body {
            margin-top: 22px;
            max-width: 480px;
            font-size: 19px;
            line-height: 27px;
            color: var(--fv-ink);
            white-space: pre-wrap;
            overflow-wrap: anywhere;
        }
        .st-key-sm-first-visit .sm-fv-mark { background: var(--fv-mark); color: inherit; padding: 0.06em 0.05em; border-radius: 2px; box-decoration-break: clone; }
        .st-key-sm-first-visit .sm-fv-aside { padding-left: 30px; border-left: 1px solid var(--fv-rule); }
        .st-key-sm-first-visit .sm-fv-aside-title,
        .st-key-sm-first-visit .sm-fv-aside-sub {
            margin: 0;
            font-size: 14px;
            line-height: 1.3;
            font-weight: 600;
            letter-spacing: 0.02em;
            color: var(--fv-label);
        }
        .st-key-sm-first-visit .sm-fv-aside-meta { margin-top: 8px; font-size: 15px; line-height: 1.4; color: var(--fv-ink-2); }
        .st-key-sm-first-visit .sm-fv-quote {
            margin: 18px 0 0;
            padding: 2px 0 2px 14px;
            border-left: 3px solid var(--fv-quote);
            font-size: 23px;
            line-height: 1.3;
            color: var(--fv-ink);
        }
        .st-key-sm-first-visit .sm-fv-aside-sub { margin-top: 26px; }
        .st-key-sm-first-visit .sm-fv-aside-note { margin: 8px 0 0; font-size: 17px; line-height: 24px; color: var(--fv-ink-2); }
        .st-key-sm-first-visit .sm-fv-aside-narrow { display: none; }

        /* Actions: the one primary button of the page, the quiet one beside it */
        .st-key-sm-first-actions { flex-direction: row; align-items: center; gap: 28px; margin-top: 80px; }
        .st-key-sm-first-actions > [data-testid="stElementContainer"] { width: auto !important; }
        .st-key-sm-first-actions button[data-testid="stBaseButton-tertiary"],
        .st-key-sm-first-actions button[data-testid="stBaseButton-tertiary"] p { font-size: 16px; }
        .st-key-sm-first-visit button[data-testid="stBaseButton-primary"] {
            min-height: 44px;
            padding: 0 16px;
            border-radius: 5px;
            border-color: var(--fv-green);
            background: var(--fv-green);
            color: #fff;
            font-size: 16px;
            font-weight: 600;
        }
        .st-key-sm-first-visit button[data-testid="stBaseButton-primary"] p { font-size: 16px; font-weight: 600; color: #fff; }
        .st-key-sm-first-visit button[data-testid="stBaseButton-primary"]:hover { background: var(--fv-green-dark); border-color: var(--fv-green-dark); }
        .st-key-sm-first-visit button[data-testid="stBaseButton-primary"]:active { background: #163A2D; border-color: #163A2D; }

        /* Footer: a wrapping row — the disclosure on its own line, then the
           source line with the way to the other layout at the right */
        .st-key-sm-first-footer {
            flex-direction: row;
            flex-wrap: wrap;
            align-items: center;
            gap: 6px 4px;
            margin-top: 40px;
            padding: 14px 0 24px;
            border-top: 1px solid var(--fv-rule);
        }
        .st-key-sm-first-footer > [data-testid="stExpander"] { order: -1; flex: 0 0 100%; }
        .st-key-sm-first-footer [data-testid="stExpander"] details { border: 0; border-radius: 0; background: transparent; }
        .st-key-sm-first-footer [data-testid="stExpander"] summary { padding: 6px 0; color: var(--fv-ink); }
        .st-key-sm-first-footer [data-testid="stExpander"] summary p { font-size: 15px; font-weight: 500; color: var(--fv-green); }
        .st-key-sm-first-footer [data-testid="stExpander"] [data-testid="stExpanderDetails"] { padding: 0 0 8px; }
        .st-key-sm-first-footer [data-testid="stExpanderDetails"] p { font-size: 15px; line-height: 1.5; color: var(--fv-ink-2); }
        .st-key-sm-first-footer [data-testid="stExpanderToggleIcon"] { color: var(--fv-green); }
        .st-key-sm-first-footer > [data-testid="stElementContainer"] { flex: 0 0 auto; width: auto !important; }
        .st-key-sm-first-footer > [data-testid="stElementContainer"]:has(.sm-fv-source) { flex: 1 1 auto; }
        .st-key-sm-first-visit .sm-fv-source { font-size: 14px; line-height: 1.4; color: var(--fv-ink-2); }
        .st-key-sm-first-visit .sm-fv-source-narrow { display: none; }
        .st-key-sm-first-footer .st-key-reader_first_inbox_foot, .st-key-sm-first-footer .st-key-reader_first_methods_foot { display: none; }

        /* Back to the example — above the full Casebook of the default case */
        .st-key-sm-back-to-example > [data-testid="stElementContainer"] { width: auto !important; }

        /* ---- Narrow screens (the project's 752px) ---- */
        @media (max-width: 751.98px) {
            /* the sheet fills the width under the fixed header; its own padding is the gutter */
            .block-container:has(.st-key-sm-first-visit) { padding-left: 0; padding-right: 0; padding-top: 60px; }
            .st-key-sm-first-visit { padding: 0 20px; border-radius: 0; }
            .st-key-sm-first-header .st-key-reader_first_inbox_top, .st-key-sm-first-header .st-key-reader_first_methods_top { display: none; }
            .st-key-sm-first-intro { padding: 26px 0 22px; }
            .st-key-sm-first-visit .sm-fv-headline { font-size: 32px; }
            .st-key-sm-first-visit .sm-fv-subtitle { font-size: 17px; line-height: 23px; }
            .st-key-sm-first-story { padding-top: 22px; }
            .st-key-sm-first-visit .sm-fv-story { grid-template-columns: minmax(0, 1fr); }
            .st-key-sm-first-visit .sm-fv-subject { font-size: 22px; line-height: 26px; }
            .st-key-sm-first-visit .sm-fv-meta { font-size: 14px; }
            .st-key-sm-first-visit .sm-fv-body { margin-top: 16px; max-width: none; font-size: 17px; line-height: 23px; }
            /* the aside stacks after the signature, behind a rule */
            .st-key-sm-first-visit .sm-fv-aside { margin-top: 28px; padding: 18px 0 0; border-left: 0; border-top: 1px solid var(--fv-rule); }
            .st-key-sm-first-visit .sm-fv-aside-wide { display: none; }
            .st-key-sm-first-visit .sm-fv-aside-narrow { display: block; }
            .st-key-sm-first-visit .sm-fv-aside-narrow .sm-fv-aside-meta { margin-top: 0; font-size: 14px; }
            .st-key-sm-first-visit .sm-fv-aside-narrow .sm-fv-quote { margin-top: 10px; padding: 0; border-left: 0; font-size: 20px; }
            .st-key-sm-first-visit .sm-fv-aside-narrow .sm-fv-aside-note { margin-top: 10px; font-size: 16px; line-height: 23px; }
            .st-key-sm-first-actions { flex-direction: column; align-items: flex-start; gap: 8px; margin-top: 20px; }
            .st-key-sm-first-visit button[data-testid="stBaseButton-primary"],
            .st-key-sm-first-visit button[data-testid="stBaseButton-primary"] p { font-size: 15px; }
            /* the footer carries the two entries the brand bar has no room for */
            .st-key-sm-first-footer { margin-top: 28px; padding: 16px 0 24px; }
            .st-key-sm-first-footer > [data-testid="stExpander"] { order: 5; }
            .st-key-sm-first-footer > [data-testid="stElementContainer"]:has(.sm-fv-source) { flex: 0 0 100%; }
            .st-key-sm-first-visit .sm-fv-source { font-size: 13px; }
            .st-key-sm-first-visit .sm-fv-source-wide { display: none; }
            .st-key-sm-first-visit .sm-fv-source-narrow { display: block; }
            .st-key-sm-first-footer .st-key-reader_first_inbox_foot, .st-key-sm-first-footer .st-key-reader_first_methods_foot { display: block; }
        }
        </style>
        """
