"""Reader — the first-visit page: the one screen a first-time visitor lands on.

The default case (Thread A) opens on its last email beside the one earlier
line it should be read against, with the way in to the two replies. Nothing
here comes from the cache: the email comes from the thread, the pairing from
the author's signal list (``author_highlights``), and the one sentence of
interpretation is written here — a possibility, never a verdict. Everything
else the Reader offers is reached from this page (the case picker, the Enron
inbox, Data & methods, the Classic layout) or by opening the full Casebook,
which replaces the page for the rest of the session. Any condition missing —
another runtime, another case, the reader not on the last email, the pairing
not found — and ``render_reader`` goes on with the ordinary pages.

``render_reader`` imports this module and passes the case picker in; this
module never imports ``ui.reader``.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Optional

import streamlit as st

from data.threads import THREAD_A
from ui.components import escape, sender_name
from ui.reader_casebook import (
    Highlight,
    address_names,
    author_highlights,
    highlights_for,
    locate,
    parse_date,
    reply_target,
    short_date,
    strip_subject_prefix,
)
from ui.view_state import (
    READER_CASE,
    READER_INBOX,
    READER_METHODS,
    READER_REPLIES,
    casebook_expanded,
    current_case,
    go_to_reader_page,
    is_public_demo,
    reader_page,
    selected_email,
    set_casebook_expanded,
    set_reader_page,
    set_selected_email,
    view_switch_button,
)

# ---------------------------------------------------------------------------
# The case and the pair this page is built on
# ---------------------------------------------------------------------------

#: The case the demo opens on (the first of ``THREAD_MAP``); its title is the
#: stable id of the case.
FIRST_VISIT_CASE: str = THREAD_A["title"]

#: The sentence of the last email that is marked, and the earlier wording the
#: author paired it with (the text, and the email it is in). Matched by source
#: and text, never by position in the highlight list — the greeting shift lands
#: on the same email.
MARK_TEXT = "I will review when I get a chance"
EARLIER_TEXT = "Sure, happy to help!"
EARLIER_POS = 2

# ---------------------------------------------------------------------------
# Wording
# ---------------------------------------------------------------------------

BRAND = "SemanticMail"
HEADLINE = "Would you follow up?"
SUBTITLE = "Read one email, then compare two ways to reply."
BROWSE_CASES = "Browse cases"
INBOX_LABEL = "Enron inbox"
METHODS_LABEL = "Methods"
COMPARE_LABEL = "Compare two replies →"
FULL_THREAD_LABEL = "View full thread ({n})"
BACK_LABEL = "Back to the example"

EARLIER_HEADING = "The earlier reply"
CHANGE_HEADING = "What may have changed"
#: A reading of the pair, not a verdict: "leaves the timing open" says the
#: email promises no date — the delay is not read as a refusal.
CHANGE_NOTE = "The professor sounded ready to help on Jan 6. The latest reply leaves the timing open."
CHANGE_NOTE_NARROW = "The latest reply leaves the timing open."
EARLIER_LINE_NARROW = "Earlier reply"

HOW_LABEL = "How this case was analysed"
HOW_TEXT = (
    "This case was **constructed by the data authors** to exhibit a pragmatic signal: "
    "the professor's wording cools between two replies. The pair of quotes shown here "
    "comes from the authors' signal list and was **matched verbatim against the emails**; "
    "the one-sentence reading beside it is written for this page, not model output. "
    "The reply drafts and the full analysis are **precomputed** — nothing is generated "
    "while you read. Open the full thread for the detailed evidence, the gaps between "
    "the emails, the model's reading of each one and the author's notes."
)
SOURCE_LINE = "Constructed case · Drafts and analysis are precomputed."
SOURCE_LINE_NARROW = "Constructed case · Precomputed drafts"


# ---------------------------------------------------------------------------
# The story, read from the thread
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Story:
    """What the page shows, all of it from the thread: the last email, the
    span marked in it (its full stop included when that is the next character)
    and the earlier email the author paired it with."""

    subject: str
    sender: str
    recipients: str
    date: str
    body: str
    mark_start: int
    mark_end: int
    earlier_text: str
    earlier_pos: int
    earlier_date: str
    earlier_sender: str
    n_messages: int

    @property
    def marked(self) -> str:
        return self.body[self.mark_start:self.mark_end]


def _month_day(value: Any) -> str:
    """"Jan 6" from a date header; the raw value when it does not parse."""
    d = parse_date(value)
    return f"{d:%b} {d.day}" if d else str(value or "")


def _is_the_pair(h: Highlight) -> bool:
    c = h.contrast or {}
    return (
        "author" in h.sources
        and h.text == MARK_TEXT
        and c.get("text") == EARLIER_TEXT
        and c.get("pos") == EARLIER_POS
    )


def first_visit_story(thread_data: Optional[dict[str, Any]]) -> Optional[Story]:
    """The page's content for the current reading position, or ``None`` when
    the reader is not on the case's last email (the one the drafts answer) or
    the author's pair is not where this page expects it. No cached result is
    read: the email is in the thread and the pair in the signal list."""
    messages = (thread_data or {}).get("messages") or []
    n = len(messages)
    if not n or selected_email(n) != reply_target(messages):
        return None
    msg = messages[n - 1]
    body = msg.get("body", "") or ""
    author = author_highlights(thread_data)
    pair = next((h for h in highlights_for(msg, n, thread_data, None, author) if _is_the_pair(h)), None)
    if pair is None:
        return None
    contrast = pair.contrast or {}
    earlier = messages[EARLIER_POS - 1]
    # The pairing must trace back to the thread: the earlier wording, as the
    # signal list quotes it, occurs verbatim in that earlier email.
    if not locate(contrast.get("text", ""), earlier.get("body", "") or ""):
        return None
    # The signal list quotes the sentence without its full stop; the mark takes
    # the stop in only when it is the next character of the email.
    end = pair.end + 1 if body[pair.end:pair.end + 1] == "." else pair.end
    return Story(
        subject=strip_subject_prefix(msg.get("subject")) or "(no subject)",
        sender=sender_name(msg.get("from")),
        recipients=address_names(msg.get("to")),
        date=short_date(msg.get("date")),
        body=body,
        mark_start=pair.start,
        mark_end=end,
        earlier_text=str(contrast.get("text") or ""),
        earlier_pos=EARLIER_POS,
        earlier_date=_month_day(earlier.get("date")),
        earlier_sender=sender_name(earlier.get("from")),
        n_messages=n,
    )


def is_first_visit_eligible() -> bool:
    """Whether the Reader opens on the first-visit page: in the public demo
    (the deployed demo's landing screen), on the Casebook page, for the default
    case, until the reader has opened its full Casebook in this session. The
    reading position and the pair are checked by :func:`first_visit_story`."""
    return (
        is_public_demo()
        and reader_page() == READER_CASE
        and current_case() == FIRST_VISIT_CASE
        and not casebook_expanded()
    )


# ---------------------------------------------------------------------------
# HTML
# ---------------------------------------------------------------------------


def story_html(story: Story) -> str:
    """The email and the earlier reply beside it, escaped. The marked sentence
    takes its own line; the rest of its paragraph follows below it — the
    words and the punctuation are the email's, only the line break is added.
    The aside is written twice, once per layout (side by side, stacked), and
    the stylesheet shows the one that fits; neither holds a control."""
    before, after = story.body[:story.mark_start], story.body[story.mark_end:]
    tail = after.lstrip(" \t")
    if not tail.strip():
        rest = ""
    elif tail.startswith("\n"):
        rest = escape(tail)  # the sentence ended its paragraph: the email's own line breaks follow
    else:
        rest = f"<br>{escape(tail)}"  # the rest of the paragraph, on the next line
    route = f"{escape(story.sender)} → {escape(story.recipients)}" if story.recipients else escape(story.sender)
    meta = " &middot; ".join(part for part in (route, escape(story.date)) if part)
    earlier_meta = f"{escape(story.earlier_date)} &middot; {escape(story.earlier_sender)}"
    quote = f"&ldquo;{escape(story.earlier_text)}&rdquo;"
    return (
        '<div class="sm-fv-story">'
        '<article class="sm-fv-email">'
        f'<h2 class="sm-fv-subject">{escape(story.subject)}</h2>'
        f'<div class="sm-fv-meta">{meta}</div>'
        f'<div class="sm-fv-body">{escape(before)}<mark class="sm-fv-mark">{escape(story.marked)}</mark>{rest}</div>'
        "</article>"
        '<aside class="sm-fv-aside" aria-label="The earlier reply">'
        '<div class="sm-fv-aside-wide">'
        f'<h2 class="sm-fv-aside-title">{EARLIER_HEADING}</h2>'
        f'<div class="sm-fv-aside-meta">{earlier_meta}</div>'
        f'<blockquote class="sm-fv-quote">{quote}</blockquote>'
        f'<h3 class="sm-fv-aside-sub">{CHANGE_HEADING}</h3>'
        f'<p class="sm-fv-aside-note">{escape(CHANGE_NOTE)}</p>'
        "</div>"
        '<div class="sm-fv-aside-narrow">'
        f'<div class="sm-fv-aside-meta">{escape(story.earlier_date)} &middot; {EARLIER_LINE_NARROW}</div>'
        f'<blockquote class="sm-fv-quote">{quote}</blockquote>'
        f'<p class="sm-fv-aside-note">{escape(CHANGE_NOTE_NARROW)}</p>'
        "</div>"
        "</aside>"
        "</div>"
    )


# ---------------------------------------------------------------------------
# Callbacks
# ---------------------------------------------------------------------------


def _open_full_thread() -> None:
    set_casebook_expanded(True)


def back_to_example() -> None:
    """From the full Casebook of the default case back to the first-visit
    page: the case's last email, the page no longer expanded."""
    set_selected_email(0)
    set_casebook_expanded(False)


# ---------------------------------------------------------------------------
# Page
# ---------------------------------------------------------------------------


def render_first_visit(view: str, story: Story, render_case_picker: Callable[[], None]) -> None:
    """The first-visit page. ``render_case_picker`` is the Reader's one case
    selector (widget key ``reader_case``), rendered inside "Browse cases" so
    only one real selector exists per run. The controls sit directly in their
    keyed block (no nested keyed block around a group of them): Streamlit 1.44
    sizes a block that holds a flex row to its min-content, which squeezed
    the brand bar's entries to one letter each. The two entries the narrow
    brand bar has no room for are repeated in the footer with their own keys;
    ``ui/styles.py`` shows one pair per width and hides the other with its
    element container, out of the Tab order."""
    full_thread = FULL_THREAD_LABEL.format(n=story.n_messages)
    with st.container(key="sm-first-visit"):
        with st.container(key="sm-first-header"):
            st.markdown(f'<span class="sm-fv-brand">{escape(BRAND)}</span>', unsafe_allow_html=True)
            with st.popover(BROWSE_CASES):
                render_case_picker()
            st.button(INBOX_LABEL, key="reader_first_inbox_top", type="tertiary", on_click=set_reader_page, args=(READER_INBOX,))
            st.button(METHODS_LABEL, key="reader_first_methods_top", type="tertiary", on_click=set_reader_page, args=(READER_METHODS,))
        with st.container(key="sm-first-intro"):
            st.markdown(
                f'<h1 class="sm-fv-headline">{escape(HEADLINE)}</h1>'
                f'<p class="sm-fv-subtitle">{escape(SUBTITLE)}</p>',
                unsafe_allow_html=True,
            )
        with st.container(key="sm-first-story"):
            st.markdown(story_html(story), unsafe_allow_html=True)
        with st.container(key="sm-first-actions"):
            st.button(COMPARE_LABEL, key="reader_first_compare", type="primary", on_click=go_to_reader_page(READER_REPLIES))
            st.button(full_thread, key="reader_first_full_thread", type="tertiary", on_click=_open_full_thread)
        with st.container(key="sm-first-footer"):
            st.markdown(
                f'<div class="sm-fv-source sm-fv-source-wide">{escape(SOURCE_LINE)}</div>'
                f'<div class="sm-fv-source sm-fv-source-narrow">{escape(SOURCE_LINE_NARROW)}</div>',
                unsafe_allow_html=True,
            )
            st.button(INBOX_LABEL, key="reader_first_inbox_foot", type="tertiary", on_click=set_reader_page, args=(READER_INBOX,))
            st.button(METHODS_LABEL, key="reader_first_methods_foot", type="tertiary", on_click=set_reader_page, args=(READER_METHODS,))
            view_switch_button(view, key="reader_view_switch")
            with st.expander(HOW_LABEL):
                st.markdown(HOW_TEXT, unsafe_allow_html=True)
