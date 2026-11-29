"""Reader — Enron inbox: the whole mailbox snapshot, searchable by subject and
filterable by risk, with one row selectable; the selected email with its
triage and stored detail.

Row → email goes through the original index carried in the table's "Email"
column. Streamlit reports a selected row as an index into the dataframe it
was given (it maps the grid's own sorting back), so ``display[r]["_idx"]`` is
the original index whatever order the grid shows; the table widget's key
includes the row order, so a new search or sort starts from an empty
selection instead of inheriting a row position that now means another email.
Cache lookups keep the repository's identifier scheme (``simulator_cache``
keyed by the index as a string, ``triage_results`` by ``_email_idx``).
"""

from __future__ import annotations

import email.utils
import hashlib
from typing import Any, Optional

import pandas as pd
import streamlit as st

from ui.components import escape
from ui.inbox_simulator import (
    DRAFT_AVAILABLE,
    DRAFT_MISSING,
    DRAFT_SKIPPED_SAFE,
    UNKNOWN_RISK,
    _render_drafts,
    _render_email_reader,
    _render_memory_recall,
    _render_pic_analysis,
    _render_triage,
    draft_state,
    load_inbox,
    mailbox_summary,
    resolve_triage,
)
from ui.view_state import CLASSIC, go_to_view, synced

RISK_ANY = "any"
RISK_FILTERS = (RISK_ANY, "critical", "warning", "caution", "safe", UNKNOWN_RISK)
RISK_FILTER_LABELS = {RISK_ANY: "Any risk", UNKNOWN_RISK: "not analyzed"}

SORT_NEWEST = "newest"
SORT_OLDEST = "oldest"
SORT_SUBJECT = "subject"
SORT_RISK = "risk"
SORT_OPTIONS = (SORT_NEWEST, SORT_OLDEST, SORT_SUBJECT, SORT_RISK)
SORT_LABELS = {
    SORT_NEWEST: "Newest first",
    SORT_OLDEST: "Oldest first",
    SORT_SUBJECT: "Subject A–Z",
    SORT_RISK: "Risk (highest first)",
}
_RISK_RANK = {"critical": 0, "warning": 1, "caution": 2, "safe": 3}

COLUMNS = ["Email", "Date", "From", "Subject", "Risk"]


# ---------------------------------------------------------------------------
# Rows, filtering, sorting, selection — pure
# ---------------------------------------------------------------------------


def _instant(value: Any) -> tuple[int, Any]:
    """Sort key for an ISO timestamp: parsed to a UTC instant when possible,
    else the raw string (which still groups undatable rows last)."""
    text = str(value or "")
    try:
        return (0, email.utils.parsedate_to_datetime(text).timestamp())
    except (TypeError, ValueError):
        return (1, text)


def build_rows(emails: list[dict[str, Any]], triage_map: dict, sim_cache: dict) -> list[dict[str, Any]]:
    """One display row per email, carrying its original index."""
    rows = []
    for i, e in enumerate(emails):
        triage = resolve_triage(sim_cache.get(str(i)), triage_map, i)
        rows.append(
            {
                "_idx": i,
                "_message_id": e.get("message_id", ""),
                "_instant": _instant(e.get("date_iso") or e.get("date")),
                "Email": f"#{i}",
                "Date": (e.get("date_iso") or "")[:10],
                "From": (e.get("from") or "?").split("<")[0].strip() or "?",
                "Subject": e.get("subject") or "(no subject)",
                "Risk": triage.get("risk_level") or UNKNOWN_RISK,
            }
        )
    return rows


def filter_rows(
    rows: list[dict[str, Any]], query: str, risk: str, sort: str
) -> list[dict[str, Any]]:
    """Subject substring (case-insensitive) + exact risk; then ordered. Stable
    for equal keys so the newest-first order is the tie-break."""
    needle = (query or "").strip().lower()
    out = [
        r for r in rows
        if (not needle or needle in r["Subject"].lower()) and (risk == RISK_ANY or r["Risk"] == risk)
    ]
    if sort == SORT_NEWEST:
        out.sort(key=lambda r: r["_instant"], reverse=True)
    elif sort == SORT_OLDEST:
        out.sort(key=lambda r: r["_instant"])
    elif sort == SORT_SUBJECT:
        out.sort(key=lambda r: (r["Subject"].lower(), r["_instant"]))
    elif sort == SORT_RISK:
        out.sort(key=lambda r: (_RISK_RANK.get(r["Risk"], 9), r["_instant"]))
    return out


def selected_index(display_rows: list[dict[str, Any]], selection_rows: Any) -> Optional[int]:
    """Original email index for the first selected row of ``display_rows``;
    ``None`` when nothing is selected or the index is out of range."""
    if not selection_rows:
        return None
    r = selection_rows[0]
    if isinstance(r, bool) or not isinstance(r, int) or not 0 <= r < len(display_rows):
        return None
    return int(display_rows[r]["_idx"])


def table_key(display_rows: list[dict[str, Any]]) -> str:
    digest = hashlib.md5(",".join(str(r["_idx"]) for r in display_rows).encode()).hexdigest()[:8]
    return f"reader_inbox_table_{digest}"


def detail_states(cache_entry: Optional[dict[str, Any]], triage: dict[str, Any]) -> dict[str, str]:
    """Three different things, named differently: a triage result, a step the
    rules skip, and a step whose expected result is absent."""
    cache_entry = cache_entry or {}
    pic = "available" if cache_entry.get("pic") else "missing"
    drafts, _, _ = draft_state(cache_entry, triage)
    recalled = cache_entry.get("recalled")
    memory = "available" if recalled else ("empty" if recalled == [] else "missing")
    return {"pic": pic, "drafts": drafts, "memory": memory}


# ---------------------------------------------------------------------------
# Controls (session only: a search is not a reading position to share)
# ---------------------------------------------------------------------------


def _write(key: str, canonical: str) -> None:
    def _go() -> None:
        st.session_state[canonical] = st.session_state[key]

    return _go


def _clear_search() -> None:
    st.session_state["nav_inbox_q"] = ""
    st.session_state["nav_inbox_risk"] = RISK_ANY


# ---------------------------------------------------------------------------
# Page
# ---------------------------------------------------------------------------


def render_reader_inbox() -> None:
    """The Enron inbox page."""
    emails, triage_map, sim_cache = load_inbox()
    if not emails:
        st.warning("No emails loaded. Run the agent pipeline first.")
        return
    summary = mailbox_summary(emails)

    st.markdown("#### Enron inbox · dasovich-j")
    st.caption(
        f"{summary['count']} emails, {summary['first']} to {summary['last']}, read as Jeff Dasovich. "
        "Search the whole snapshot by subject; every count below is computed from it."
    )

    query = st.session_state.get("nav_inbox_q", "")
    synced("reader_inbox_q", query)
    st.text_input(
        "Search subject",
        value=query,
        placeholder="e.g. Negative CTC",
        key="reader_inbox_q",
        on_change=_write("reader_inbox_q", "nav_inbox_q"),
    )
    risk = st.session_state.get("nav_inbox_risk", RISK_ANY)
    if risk not in RISK_FILTERS:
        risk = RISK_ANY
    sort = st.session_state.get("nav_inbox_sort", SORT_NEWEST)
    if sort not in SORT_OPTIONS:
        sort = SORT_NEWEST
    synced("reader_inbox_risk", risk)
    synced("reader_inbox_sort", sort)
    col_risk, col_sort = st.columns([1, 2])
    with col_risk:
        st.selectbox(
            "Risk", RISK_FILTERS, index=RISK_FILTERS.index(risk),
            format_func=lambda r: RISK_FILTER_LABELS.get(r, r), key="reader_inbox_risk",
            on_change=_write("reader_inbox_risk", "nav_inbox_risk"),
        )
    with col_sort:
        st.selectbox(
            "Sort", SORT_OPTIONS, index=SORT_OPTIONS.index(sort),
            format_func=lambda s: SORT_LABELS[s], key="reader_inbox_sort",
            on_change=_write("reader_inbox_sort", "nav_inbox_sort"),
        )

    rows = build_rows(emails, triage_map, sim_cache)
    display = filter_rows(rows, query, risk, sort)
    st.caption(
        f"{len(display)} of {len(rows)} emails"
        + (f" matching “{escape(query.strip())}”" if query.strip() else "")
        + (f" · risk: {RISK_FILTER_LABELS.get(risk, risk)}" if risk != RISK_ANY else "")
    )

    if display:
        state = st.dataframe(
            pd.DataFrame([{c: r[c] for c in COLUMNS} for r in display]),
            hide_index=True,
            use_container_width=True,
            height=440,
            column_order=COLUMNS,
            column_config={
                "Email": st.column_config.TextColumn("Email", width=72, help="Original index of the email in the snapshot"),
                "Date": st.column_config.TextColumn("Date", width=100),
                "Risk": st.column_config.TextColumn("Risk", width=84),
            },
            selection_mode="single-row",
            on_select="rerun",
            key=table_key(display),
        )
        picked = selected_index(display, state.selection.rows)
        if picked is not None:
            st.session_state["nav_inbox_idx"] = picked
    else:
        st.info("No email in the snapshot matches this search.")
        st.button("Clear the search", key="reader_inbox_clear", on_click=_clear_search)

    st.divider()

    selected = st.session_state.get("nav_inbox_idx")
    if selected is None or not 0 <= selected < len(emails):
        selected = len(emails) - 1
        st.session_state["nav_inbox_idx"] = selected
    email_dict = emails[selected]
    cache_entry = sim_cache.get(str(selected))
    triage = resolve_triage(cache_entry, triage_map, selected)
    states = detail_states(cache_entry, triage)
    in_display = any(r["_idx"] == selected for r in display)

    st.markdown(f"#### Email #{selected}")
    if not in_display:
        st.caption("Selected before this search; it is not among the rows currently listed.")
    st.markdown(
        '<div class="sm-reading-note">'
        f'Triage: {escape(triage.get("risk_level") or UNKNOWN_RISK) if triage else "not available"} &middot; '
        f'Deep analysis: {"precomputed" if states["pic"] == "available" else "not in the precomputed results"} &middot; '
        f'Drafts: {_drafts_note(states["drafts"])} &middot; '
        f'Message-ID: <code>{escape(email_dict.get("message_id", ""))}</code></div>',
        unsafe_allow_html=True,
    )
    st.button("Open in the classic replay", key="reader_inbox_classic", on_click=go_to_view(CLASSIC))

    _render_email_reader(email_dict, triage)

    st.markdown("#### Triage")
    _render_triage(triage)
    # Tabs, not expanders: the memory panel contains an expander of its own,
    # and Streamlit refuses to nest one expander inside another.
    tab_reading, tab_memory, tab_drafts = st.tabs(["Reading (model)", "Memory recall", "Drafts"])
    with tab_reading:
        _render_pic_analysis(cache_entry)
    with tab_memory:
        if states["memory"] == "missing":
            st.caption("Memory recall is not in the precomputed results for this email.")
        else:
            _render_memory_recall(cache_entry, emails)
    with tab_drafts:
        _render_drafts(cache_entry, triage)


def _drafts_note(state: str) -> str:
    return {
        DRAFT_AVAILABLE: "precomputed below",
        DRAFT_SKIPPED_SAFE: "none — triaged safe, no reply drafted by rule",
        DRAFT_MISSING: "expected for this risk level, but none in the precomputed results",
    }.get(state, state)
