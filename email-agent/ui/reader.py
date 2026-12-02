"""Reader layout — the default interface, written for someone seeing the
project for the first time: pick a case, read the email, see what the model
read into it, judge the replies. The Enron inbox and the data & methods pages
hang off the same page navigation; only the pages that are about a case show
the case selector. Only the selected page renders per run."""

from __future__ import annotations

from typing import Optional

import streamlit as st

from data.scenario_labels import scenario_label
from ui.components import escape, sender_name
from ui.reader_casebook import is_multi_subject, render_casebook, thread_title_subject
from ui.reader_detail import render_reader_detail
from ui.reader_first_visit import (
    BACK_LABEL,
    FIRST_VISIT_CASE,
    back_to_example,
    first_visit_story,
    is_first_visit_eligible,
    render_first_visit,
)
from ui.reader_inbox import render_reader_inbox
from ui.reader_methods import methods_tab, render_reader_methods
from ui.reader_replies import render_reader_replies
from ui.topbar import render_topbar
from ui.view_state import (
    METHODS_MAILBOX,
    PASTE_CASE,
    READER_CASE,
    READER_DETAIL,
    READER_INBOX,
    READER_METHODS,
    READER_PAGE_LABELS,
    READER_PAGES,
    READER_REPLIES,
    case_for_label,
    case_options,
    casebook_expanded,
    current_case,
    current_thread_data,
    label_for_case,
    reader_page,
    set_case,
    set_reader_page,
    synced,
)

# ---------------------------------------------------------------------------
# Widgets → canonical value
# ---------------------------------------------------------------------------


def _write_case() -> None:
    set_case(case_for_label(st.session_state["reader_case"]))


def _write_page() -> None:
    set_reader_page(st.session_state["reader_page"])


def _write_paste() -> None:
    st.session_state["nav_paste_text"] = st.session_state["reader_paste_input"]


# ---------------------------------------------------------------------------
# Case header: the title, the one line of participants and counts, and
# "Choose case" beside it
# ---------------------------------------------------------------------------


def _participants(messages: list[dict]) -> str:
    """"Li Wei and Prof. Zhang" — the distinct senders, in order of appearance."""
    names: list[str] = []
    for m in messages:
        name = sender_name(m.get("from"))
        if name not in names:
            names.append(name)
    if not names:
        return ""
    if len(names) == 1:
        return names[0]
    return f"{', '.join(names[:-1])} and {names[-1]}"


def case_title(thread_data: Optional[dict], label: str) -> str:
    """What the case is called on the page. A case under one subject is titled
    by that subject (reply prefixes dropped); a case that carries several
    subjects (Thread M) by its scenario label, the open email's subject then
    sitting above the email itself."""
    messages = (thread_data or {}).get("messages") or []
    if is_multi_subject(thread_data):
        return label
    return thread_title_subject(messages) or label


def _render_case_picker() -> None:
    """The Reader's one case selector (widget key ``reader_case``): in the
    case header of every case page, or inside "Browse cases" on the
    first-visit page. Only one is rendered per run; ``synced`` puts it on the
    canonical case before it is created."""
    options = case_options()
    synced("reader_case", label_for_case(current_case()))
    st.selectbox("Choose case", options, key="reader_case", on_change=_write_case)


def _render_case_header() -> None:
    with st.container(key="sm-case-header"):
        title_col, pick_col = st.columns([3, 2], vertical_alignment="center")
        with pick_col:
            _render_case_picker()
        with title_col:
            title = current_case()
            thread = current_thread_data()
            if title == PASTE_CASE:
                st.caption("Pasted email")
                st.markdown(f"### {escape(case_title(thread, 'Pasted email'))}")
                st.caption("Analysed ad hoc in local development; nothing is precomputed for it.")
                return
            label = scenario_label(title)
            # The label is the eyebrow only when the title is the subject; a
            # multi-subject case is titled by the label itself.
            if case_title(thread, label) != label:
                st.caption(label)
            st.markdown(f"### {escape(case_title(thread, label))}")
            messages = thread.get("messages", []) if thread else []
            meta = " · ".join(part for part in (
                _participants(messages),
                f"{len(messages)} message{'s' if len(messages) != 1 else ''}" if messages else "",
                (thread or {}).get("scenario", ""),
            ) if part)
            if meta:
                st.caption(meta)


def _render_paste_input() -> None:
    pasted = st.session_state.get("nav_paste_text", "")
    synced("reader_paste_input", pasted)
    raw_email = st.text_area(
        "Paste raw email (with headers)",
        height=220,
        key="reader_paste_input",
        on_change=_write_paste,
        help=(
            "Paste an email in RFC 822 / .eml format: From/To/Subject/Date "
            "headers, then a blank line, then the body. Loose body-only "
            "paste is also accepted."
        ),
    )
    if not (raw_email and raw_email.strip()):
        st.info("Paste an email above to begin ad-hoc pragmatic analysis. The same text is kept in the classic view.")
        st.stop()


#: Appended to the open page's button label; the marker a screen reader
#: hears for the current page (no ``aria-current`` on Streamlit 1.44 buttons).
CURRENT_MARKER = "· current"


def nav_label(candidate: str, page: str) -> str:
    """The label of one page-navigation button: the page name, with the
    current-page marker when it is the open one."""
    label = READER_PAGE_LABELS[candidate]
    return f"{label} {CURRENT_MARKER}" if candidate == page else label


def _render_page_nav(page: str) -> None:
    """The one control that changes the Reader page: a native button per page,
    the open one outlined and the others quiet, so the active state is visible
    and every option is reached and pressed from the keyboard. The open
    page's label also carries the text marker "· current": Streamlit 1.44's
    button has no ``aria-current``, and the label is the one part of a button
    a screen reader announces. The row wraps on a narrow screen
    (``ui/styles.py``). Each button's callback writes the canonical page; the
    row is rebuilt from the canonical page every run."""
    with st.container(key="sm-page-nav"):
        cols = st.columns(len(READER_PAGES))
        for col, candidate in zip(cols, READER_PAGES):
            with col:
                st.button(
                    nav_label(candidate, page),
                    key=f"reader_nav_{candidate}",
                    type="secondary" if candidate == page else "tertiary",
                    use_container_width=True,
                    on_click=set_reader_page,
                    args=(candidate,),
                )


def is_case_page(page: str) -> bool:
    """Whether the page is about the selected case (and so shows the case
    header). Data & methods is about the case on its prompting-conditions
    sub-page and about the whole mailbox on its mailbox sub-page; the Enron
    inbox is the whole mailbox."""
    return page not in (READER_INBOX,) and not (page == READER_METHODS and methods_tab() == METHODS_MAILBOX)


# ---------------------------------------------------------------------------
# Layout
# ---------------------------------------------------------------------------


def _render_back_to_example(thread_data: dict) -> None:
    """The way back to the first-visit page, shown once the full Casebook of
    the default case has been opened; another case has no example to go back
    to. Keeps the page on the Casebook — the next run simply is the example."""
    if thread_data.get("title") != FIRST_VISIT_CASE or not casebook_expanded():
        return
    with st.container(key="sm-back-to-example"):
        st.button(BACK_LABEL, key="reader_back_to_example", type="tertiary", on_click=back_to_example)


def render_reader(view: str) -> None:
    """Render the Reader layout for the current reading position. The default
    case opens on its first-visit page (``ui/reader_first_visit.py``) until
    the reader opens the full Casebook; everything else goes on below."""
    page = reader_page()
    if is_first_visit_eligible():
        story = first_visit_story(current_thread_data())
        if story is not None:
            render_first_visit(view, story, render_case_picker=_render_case_picker)
            return

    render_topbar(view)
    _render_page_nav(page)

    if page == READER_INBOX:
        render_reader_inbox()
        return
    if not is_case_page(page):  # Data & methods · Mailbox data: the whole mailbox, no case
        render_reader_methods(None)
        return

    _render_case_header()
    if current_case() == PASTE_CASE:
        _render_paste_input()
    thread_data = current_thread_data()
    if thread_data is None:
        st.stop()

    if page == READER_CASE:
        _render_back_to_example(thread_data)
        render_casebook(thread_data)
    elif page == READER_REPLIES:
        render_reader_replies(thread_data)
    elif page == READER_DETAIL:
        render_reader_detail(thread_data)
    elif page == READER_METHODS:
        render_reader_methods(thread_data)
    else:  # pragma: no cover — reader_page() only returns known pages
        st.stop()
