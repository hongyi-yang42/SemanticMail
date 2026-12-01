"""Reader layout — the default interface, written for someone seeing the
project for the first time: pick a case, read the email, see what the model
read into it, judge the replies. The Enron inbox and the data & methods pages
hang off the same case selector. Only the selected page renders per run."""

from __future__ import annotations

from typing import Optional

import streamlit as st

from data.scenario_labels import scenario_label
from ui.components import escape, sender_name
from ui.reader_casebook import render_casebook
from ui.reader_detail import render_reader_detail
from ui.reader_inbox import render_reader_inbox
from ui.reader_methods import render_reader_methods
from ui.reader_replies import render_reader_replies
from ui.topbar import render_topbar
from ui.view_state import (
    PASTE_CASE,
    READER_CASE,
    READER_DETAIL,
    READER_INBOX,
    READER_METHODS,
    READER_PAGES,
    READER_PAGE_LABELS,
    READER_REPLIES,
    case_for_label,
    case_options,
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
# Case header: the thread subject as the title, the case label as an eyebrow,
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
    """What the case is called on the page: the thread's subject when there is
    one (what the reader reads), else the case label."""
    messages = (thread_data or {}).get("messages") or []
    subject = str(messages[0].get("subject") or "").strip() if messages else ""
    return subject or label


def _render_case_header() -> None:
    options = case_options()
    expected = label_for_case(current_case())
    synced("reader_case", expected)
    with st.container(key="sm-case-header"):
        title_col, pick_col = st.columns([3, 2], vertical_alignment="center")
        with pick_col:
            st.selectbox("Choose case", options, index=options.index(expected), key="reader_case", on_change=_write_case)
        with title_col:
            title = current_case()
            thread = current_thread_data()
            if title == PASTE_CASE:
                st.caption("Pasted email")
                st.markdown(f"### {escape(case_title(thread, 'Pasted email'))}")
                st.caption("Analysed ad hoc in local development; nothing is precomputed for it.")
                return
            label = scenario_label(title)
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
        value=pasted,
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


def _render_page_nav(page: str) -> None:
    synced("reader_page", page)
    st.radio(
        "Page",
        READER_PAGES,
        index=READER_PAGES.index(page),
        format_func=lambda p: READER_PAGE_LABELS[p],
        horizontal=True,
        label_visibility="collapsed",
        key="reader_page",
        on_change=_write_page,
    )


# ---------------------------------------------------------------------------
# Layout
# ---------------------------------------------------------------------------


def render_reader(view: str) -> None:
    """Render the Reader layout for the current reading position."""
    render_topbar(view)

    page = reader_page()
    if page == READER_INBOX:
        _render_page_nav(page)
        render_reader_inbox()
        return

    _render_case_header()
    if current_case() == PASTE_CASE:
        _render_paste_input()
    thread_data = current_thread_data()
    if thread_data is None:
        st.stop()

    _render_page_nav(page)

    if page == READER_CASE:
        render_casebook(thread_data)
    elif page == READER_REPLIES:
        render_reader_replies(thread_data)
    elif page == READER_DETAIL:
        render_reader_detail(thread_data)
    elif page == READER_METHODS:
        render_reader_methods(thread_data)
