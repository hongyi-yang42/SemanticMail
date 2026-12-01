"""Reader — Enron inbox: the whole mailbox snapshot, searchable by subject and
filterable by risk, one row selectable; the selected email with its triage and
stored detail, beside the results on a wide screen and under them on a narrow
one.

The result list is a column of native row buttons, one per email, each
carrying its original index in the label (``#331``) and in its widget key.
A row is selected by clicking anywhere on it, the open email *is* the
selected row (no separate highlight state that a re-sort could detach from
the detail), and sorting happens only through the Sort control. When the
current filter removes the open email from the results, the detail gives way
to a prompt to select a result; the open position is kept so clearing the
filter or switching to the Classic replay brings it back. Cache lookups keep
the repository's identifier scheme (``simulator_cache`` keyed by the index as
a string, ``triage_results`` by ``_email_idx``).
"""

from __future__ import annotations

import email.utils
from datetime import datetime
from typing import Any, Optional

import streamlit as st

from ui.components import escape, kind_label, md_escape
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

#: Rows rendered as buttons; beyond this the reader narrows the search.
MAX_ROWS = 60
_ROW_PX = 50


# ---------------------------------------------------------------------------
# Rows, filtering, sorting, labels — pure
# ---------------------------------------------------------------------------


def _instant(value: Any) -> tuple[int, Any]:
    """Sort key for an ISO timestamp: parsed to a UTC instant when possible,
    else the raw string (which still groups undatable rows last)."""
    text = str(value or "")
    try:
        return (0, email.utils.parsedate_to_datetime(text).timestamp())
    except (TypeError, ValueError):
        return (1, text)


def display_date(value: Any) -> str:
    """"17 Oct 2001" from an ISO 8601 or RFC 2822 timestamp; the first ten
    characters when it does not parse."""
    text = str(value or "").strip()
    d = None
    try:
        d = datetime.fromisoformat(text)
    except ValueError:
        try:
            d = email.utils.parsedate_to_datetime(text)
        except (TypeError, ValueError):
            d = None
    if d is None:
        try:
            d = datetime.strptime(text[:10], "%Y-%m-%d")
        except ValueError:
            return text[:10]
    return f"{d.day} {d:%b %Y}"


def build_rows(emails: list[dict[str, Any]], triage_map: dict, sim_cache: dict) -> list[dict[str, Any]]:
    """One display row per email, carrying its original index."""
    rows = []
    for i, e in enumerate(emails):
        triage = resolve_triage(sim_cache.get(str(i)), triage_map, i)
        stamp = e.get("date_iso") or e.get("date") or ""
        rows.append(
            {
                "_idx": i,
                "_message_id": e.get("message_id", ""),
                "_instant": _instant(stamp),
                "Email": f"#{i}",
                "Date": str(stamp)[:10],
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


def row_label(row: dict[str, Any], stamp: str, selected: bool) -> str:
    """One result row (Markdown): the subject first and bold, then sender,
    date, risk and the original index — each later item quieter than the one
    before. The open row is marked; the index is what the detail heading
    below repeats, de-emphasised. Email text is escaped for Markdown, never
    formatted by it."""
    marker = "▶ " if selected else ""
    return (
        f"{marker}**{md_escape(row['Subject'])}** · {md_escape(row['From'])} · {display_date(stamp)} · "
        f"{md_escape(row['Risk'])} · {md_escape(row['Email'])}"
    )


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


def _select(idx: int) -> None:
    st.session_state["nav_inbox_idx"] = int(idx)


# ---------------------------------------------------------------------------
# Page
# ---------------------------------------------------------------------------


def _in_results(display: list[dict[str, Any]], selected: int) -> bool:
    return any(r["_idx"] == selected for r in display)


def render_reader_inbox() -> None:
    """The Enron inbox page: results on the left, the open email on the right
    (stacked on a narrow screen). The open email is the selected row; when a
    search or filter removes it from the results, the detail gives way to a
    prompt to select a result — the open position itself is kept, so clearing
    the filter or switching to the Classic replay brings it back."""
    emails, triage_map, sim_cache = load_inbox()
    if not emails:
        st.warning("No emails loaded. Run the agent pipeline first.")
        return
    summary = mailbox_summary(emails)

    st.markdown("#### Enron inbox")
    st.caption(
        f"dasovich-j · {summary['count']} emails · {display_date(summary['first'])} to {display_date(summary['last'])} · "
        "read as Jeff Dasovich. Search the whole snapshot by subject; every count below is computed from it."
    )

    selected = st.session_state.get("nav_inbox_idx")
    if selected is None or not 0 <= selected < len(emails):
        selected = len(emails) - 1
        st.session_state["nav_inbox_idx"] = selected

    with st.container(key="sm-inbox"):
        list_col, detail_col = st.columns([2, 3], vertical_alignment="top")
        with list_col:
            query = st.session_state.get("nav_inbox_q", "")
            synced("reader_inbox_q", query)
            st.text_input(
                "Search subject",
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
            col_risk, col_sort = st.columns([1, 1])
            with col_risk:
                st.selectbox(
                    "Risk", RISK_FILTERS, format_func=lambda r: RISK_FILTER_LABELS.get(r, r), key="reader_inbox_risk",
                    on_change=_write("reader_inbox_risk", "nav_inbox_risk"),
                )
            with col_sort:
                st.selectbox(
                    "Sort", SORT_OPTIONS, format_func=lambda s: SORT_LABELS[s], key="reader_inbox_sort",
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
                shown = display[:MAX_ROWS]
                # Up to eight rows flow at their natural height (a wrapped row on a
                # phone is two lines): no height argument at all, since Streamlit 1.44
                # (the pinned version) takes only an int or None and 1.56 also
                # "content". Longer lists scroll inside a fixed 8 * _ROW_PX = 400px box.
                if len(shown) <= 8:
                    list_box = st.container(key="sm-inbox-list", border=False)
                else:
                    list_box = st.container(key="sm-inbox-list", border=False, height=8 * _ROW_PX)
                with list_box:
                    for r in shown:
                        idx = int(r["_idx"])
                        st.button(
                            row_label(r, emails[idx].get("date_iso") or emails[idx].get("date"), selected == idx),
                            key=f"reader_inbox_row_{idx}",
                            type="secondary" if selected == idx else "tertiary",
                            use_container_width=True,
                            on_click=_select,
                            args=(idx,),
                        )
                if len(display) > len(shown):
                    st.caption(f"Showing the first {len(shown)} of {len(display)}; search or filter to narrow.")
            else:
                st.info("No email in the snapshot matches this search.")
                st.button("Clear the search", key="reader_inbox_clear", on_click=_clear_search)

        with detail_col:
            if not _in_results(display, selected):
                st.markdown("#### Select a result to open it")
                st.caption(
                    f"Email #{selected} was open before this search and is not among the results. "
                    "It is kept as the open position: clear the search to return to it, or open it in the classic replay."
                )
                with st.container(key="sm-inbox-actions"):
                    col_clear, col_classic = st.columns(2)
                    with col_clear:
                        st.button("Clear the search", key="reader_inbox_clear_unlisted", on_click=_clear_search, use_container_width=True)
                    with col_classic:
                        st.button(f"Open #{selected} in the classic replay", key="reader_inbox_classic", on_click=go_to_view(CLASSIC), use_container_width=True)
                return

            email_dict = emails[selected]
            cache_entry = sim_cache.get(str(selected))
            triage = resolve_triage(cache_entry, triage_map, selected)
            states = detail_states(cache_entry, triage)
            listed = any(r["_idx"] == selected for r in display[:MAX_ROWS])

            st.markdown(f"#### {escape(email_dict.get('subject') or '(no subject)')}")
            st.markdown(
                '<div class="sm-reading-note">'
                f'#{selected} &middot; {escape((email_dict.get("from") or "?").split("<")[0].strip() or "?")} &middot; '
                f'{escape(display_date(email_dict.get("date_iso") or email_dict.get("date")))}'
                + ("" if listed else " &middot; beyond the rows shown above; narrow the search to reach it")
                + "<br>"
                f'Triage: {escape(triage.get("risk_level") or UNKNOWN_RISK) if triage else "not available"} &middot; '
                f'Deep analysis: {"precomputed" if states["pic"] == "available" else "not in the precomputed results"} &middot; '
                f'Drafts: {_drafts_note(states["drafts"])} &middot; '
                f'Message-ID: <code>{escape(email_dict.get("message_id", ""))}</code></div>',
                unsafe_allow_html=True,
            )
            st.button("Open in the classic replay", key="reader_inbox_classic", type="tertiary", on_click=go_to_view(CLASSIC))
            st.markdown(kind_label("source", f"#{selected} as sent"), unsafe_allow_html=True)
            _render_email_reader(email_dict, triage, show_subject=False)

            st.markdown(kind_label("model", "triage, stored reading, drafts"), unsafe_allow_html=True)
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
