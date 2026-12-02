"""Reader — Casebook: one email of a case, the evidence around it, and what
the model read into it.

Data-driven end to end. The email text comes from the thread; the highlights
are spans that the stored analysis (or the author's signal list) quotes *and*
that occur verbatim in that email; the earlier wording shown beside a
highlight comes from the same signal entry; the timing lines and the header
notes (who was added to CC, who moved from CC to From) are computed from the
dates and headers of the thread itself. Nothing is typed in for a particular
case, so all 15 cases render from existing data and a quote that is not in
the email is simply not shown.

Three kinds of material appear on the page and are labelled as such
(:func:`ui.components.kind_label`): the original email, the model's reading
of it (brief first, the full analysis behind an expander), and the author's
notes written with the dataset.
"""

from __future__ import annotations

import email.utils
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Optional

import streamlit as st

from prompts.requests import pic_request
from ui.components import (
    NOT_PRECOMPUTED,
    POLITENESS_LABELS,
    UNKNOWN_LABEL,
    escape,
    kind_label,
    load_or_generate,
    md_escape,
    risk_pill,
    sender_name,
    tone_pill,
)
from ui.subtext_tab import (
    _as_list,
    _as_text,
    _call_cached,
    align_by_email_index,
    parse_pic,
)
from ui.view_state import go_to_reader_page, selected_email, set_selected_email

# ---------------------------------------------------------------------------
# Wording
# ---------------------------------------------------------------------------

#: A quoted span: an opening quote not glued to a word (so the apostrophe in
#: "it's" is not one), 3–160 characters without a line break — inner
#: apostrophes between letters are fine — and a closing quote not followed by
#: a letter (so "Zhang's" does not close it).
_QUOTE = re.compile(r"(?<![\w'’])['‘“]((?:[^'‘’“”\n]|(?<=\w)['’](?=\w)){3,160})['’”](?!\w)")


def quoted_spans(text: Any) -> list[str]:
    """Spans inside quotation marks, in order of appearance."""
    if not isinstance(text, str):
        return []
    return [m.group(1).strip() for m in _QUOTE.finditer(text) if len(m.group(1).strip()) >= 3]


def locate(span: str, body: str) -> Optional[tuple[int, int]]:
    """``(start, end)`` of ``span`` inside ``body``, verbatim; only runs of
    whitespace may differ. ``None`` when the span is not in the body."""
    if not span or not body:
        return None
    i = body.find(span)
    if i >= 0:
        return i, i + len(span)
    pattern = r"\s+".join(re.escape(tok) for tok in span.split())
    m = re.search(pattern, body)
    return (m.start(), m.end()) if m else None


def iter_strings(obj: Any) -> Iterator[str]:
    """Every string inside a nested JSON value."""
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for value in obj.values():
            yield from iter_strings(value)
    elif isinstance(obj, (list, tuple)):
        for value in obj:
            yield from iter_strings(value)


_DATE_FORMATS = ("%b %d, %Y", "%B %d, %Y", "%Y-%m-%d", "%d %b %Y", "%b %d %Y")


def parse_date(value: Any) -> Optional[date]:
    """Date from an RFC 2822 header ("Fri, 31 Aug 2001 16:51:25 -0700") or a
    plain "Jan 18, 2026"; ``None`` when neither parses."""
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return email.utils.parsedate_to_datetime(text).date()
    except (TypeError, ValueError):
        pass
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def short_date(value: Any) -> str:
    """"Jan 6, 2026" (the demo threads' own format) or the raw value."""
    d = parse_date(value)
    return f"{d:%b} {d.day}, {d.year}" if d else str(value or "")


def calendar_days(before: Any, after: Any) -> Optional[int]:
    """Calendar days from one date to a later one — 0 for the same day, the
    signed value if the order is reversed, ``None`` when either date is
    missing or unreadable (then the gap is unknown, never zero)."""
    d0, d1 = parse_date(before), parse_date(after)
    if d0 is None or d1 is None:
        return None
    return (d1 - d0).days


def reply_gap_days(messages: list[dict[str, Any]], pos: int) -> Optional[int]:
    """Whole days from email ``pos - 1`` to email ``pos`` (1-based); ``None``
    for the first email, an undatable pair or a non-positive gap."""
    if pos < 2:
        return None
    gap = calendar_days(messages[pos - 2].get("date"), messages[pos - 1].get("date"))
    return gap if gap is not None and gap > 0 else None


def _days_text(days: Optional[int]) -> str:
    if days is None:
        return "an unknown time"
    return f"{days} day{'s' if days != 1 else ''}"


def relation_text(messages: list[dict[str, Any]], pos: int) -> Optional[str]:
    """How the open email stands to the one before it, from the dates and the
    subjects only: a reply (or a same-sender follow-up) under the same
    subject, or a new subject sent so long after — never called a reply.
    ``None`` for the first email."""
    if pos < 2 or pos > len(messages):
        return None
    before, after = messages[pos - 2], messages[pos - 1]
    days = calendar_days(before.get("date"), after.get("date"))
    if days is None:
        span, when = "(date unknown)", _days_text(None)
    else:
        span = f"({escape(short_date(before.get('date')))} → {escape(short_date(after.get('date')))})"
        when = "the same day" if days == 0 else _days_text(days)
    if not same_subject(before.get("subject"), after.get("subject")):
        return f"New subject · sent **{when}** after email {pos - 1}, which it does not answer {span}"
    verb = "Sent" if sender_name(before.get("from")) == sender_name(after.get("from")) else "Replied"
    if days == 0:
        return f"{verb} **the same day** as email {pos - 1} (0 days) {span}"
    return f"{verb} **{when}** after email {pos - 1} {span}"


# ---------------------------------------------------------------------------
# Subjects
# ---------------------------------------------------------------------------

_RE_PREFIX = re.compile(r"^\s*(re|fw|fwd)\s*:\s*", re.IGNORECASE)


def strip_subject_prefix(value: Any) -> str:
    """The subject without its ``Re:`` / ``Fwd:`` prefixes, case kept."""
    text = str(value or "").strip()
    while True:
        stripped = _RE_PREFIX.sub("", text).strip()
        if stripped == text:
            return text
        text = stripped


def normalize_subject(value: Any) -> str:
    """What two subject lines must share to name the same conversation."""
    return strip_subject_prefix(value).lower()


def same_subject(a: Any, b: Any) -> bool:
    """True when two subject lines name the same thread (``Re:`` and ``Fwd:``
    prefixes ignored); false when either is empty."""
    na, nb = normalize_subject(a), normalize_subject(b)
    return bool(na) and na == nb


def subject_groups(messages: list[dict[str, Any]]) -> list[list[str]]:
    """Distinct normalized subjects in order of first appearance."""
    groups: list[str] = []
    for m in messages:
        key = normalize_subject(m.get("subject"))
        if key not in groups:
            groups.append(key)
    return groups


def is_multi_subject(thread_data: Optional[dict[str, Any]]) -> bool:
    """A case that carries more than one subject (Thread M). Such a case is
    titled by its scenario label; the open email's subject then sits above
    the email itself."""
    groups = subject_groups((thread_data or {}).get("messages") or [])
    return len([g for g in groups if g]) > 1


def thread_title_subject(messages: list[dict[str, Any]]) -> str:
    """The subject a single-subject case is titled by: the first message's
    subject without its reply prefixes; empty when there is none."""
    return strip_subject_prefix(messages[0].get("subject")) if messages else ""


# ---------------------------------------------------------------------------
# Timing — computed from the dates, no model involved
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Gap:
    """A response time inside one subject: ``days`` from email ``start`` to
    the reply ``end`` (1-based positions), ``None`` when a date is missing."""

    subject: str
    start: int
    end: Optional[int]
    start_kind: str  #: "request" (the subject's first email) or "follow-up"
    end_kind: str  #: "first reply", "reply" or "none" (no reply in the thread)
    days: Optional[int] = None
    start_date: Optional[date] = None
    end_date: Optional[date] = None


def timing_lines(messages: list[dict[str, Any]]) -> list[Gap]:
    """One line per reply in the thread, per subject: how long the request
    waited for its first answer, how long a follow-up in between waited for
    that same answer, and how long every later follow-up waited for its own.
    A subject nobody answered yields one ``end=None`` line so the silence is
    seen, not dropped."""
    out: list[Gap] = []
    for subject in subject_groups(messages):
        if not subject:
            continue
        positions = [p for p, m in enumerate(messages, 1) if normalize_subject(m.get("subject")) == subject]
        first = positions[0]
        display = strip_subject_prefix(messages[first - 1].get("subject"))
        requester = sender_name(messages[first - 1].get("from"))
        replied = False

        def gap(start: int, end: Optional[int], start_kind: str, end_kind: str, _subject: str = display) -> Gap:
            return Gap(
                subject=_subject,
                start=start,
                end=end,
                start_kind=start_kind,
                end_kind=end_kind,
                days=calendar_days(messages[start - 1].get("date"), messages[end - 1].get("date")) if end else None,
                start_date=parse_date(messages[start - 1].get("date")),
                end_date=parse_date(messages[end - 1].get("date")) if end else None,
            )

        for p in positions[1:]:
            if sender_name(messages[p - 1].get("from")) == requester:
                continue  # the requester's own follow-up; its answer is timed with the reply
            previous = positions[positions.index(p) - 1]
            if not replied:
                out.append(gap(first, p, "request", "first reply"))
                replied = True
                if previous != first:
                    out.append(gap(previous, p, "follow-up", "reply"))
            else:
                out.append(gap(previous, p, "follow-up", "reply"))
        if not replied:
            out.append(gap(first, None, "request", "none"))
    return out


def gap_label(gap: Gap) -> str:
    """A timing line as a button label (Markdown). Opens the email the wait
    started from, so each line leads back to the mail."""
    def d(value: Any, fallback: str) -> str:
        return md_escape(short_date(value)) if value else fallback

    days = f"**{_days_text(gap.days)}**" if gap.days is not None else "**unknown** (a date is missing)"
    subject = md_escape(gap.subject)
    if gap.end is None:
        return f"{subject} · no reply in the thread · request #{gap.start} {d(gap.start_date, 'date unknown')}"
    span = f"#{gap.start} {d(gap.start_date, 'date unknown')} → #{gap.end} {d(gap.end_date, 'date unknown')}"
    if gap.end_kind == "first reply":
        return f"{subject} · {days} to first reply · {span}"
    return f"{subject} · follow-up #{gap.start} answered in {days} · {span}"


# ---------------------------------------------------------------------------
# Highlights
# ---------------------------------------------------------------------------


@dataclass
class Highlight:
    """A span of this email's body that is quoted elsewhere."""

    start: int
    end: int
    text: str
    #: ``"model"`` (the stored analysis of this email quotes it), ``"author"``
    #: (the dataset's signal list quotes it).
    sources: set[str] = field(default_factory=set)
    #: Model sentences that quote the span.
    context: list[str] = field(default_factory=list)
    #: Earlier wording the author paired with it (``text``, ``pos``, ``date``,
    #: ``sender``), only for "before → after" entries.
    contrast: Optional[dict[str, Any]] = None

    @property
    def primary(self) -> bool:
        """Wording the author paired or listed — the sentence the case is about."""
        return bool(self.contrast) or "author" in self.sources


def _positions(span: str, messages: list[dict[str, Any]]) -> list[int]:
    return [p for p, m in enumerate(messages, 1) if locate(span, m.get("body", "") or "")]


def author_highlights(thread_data: dict[str, Any]) -> Optional[dict[int, list[tuple[int, int, dict]]]]:
    """Per 1-based email position: the spans the author's signal list quotes.

    An entry written as ``'A' → 'B'`` is a shift: ``A`` is taken from its
    first occurrence and ``B`` from its last occurrence after that, and ``B``
    gets ``A`` as its contrast. Other entries quote every occurrence.
    """
    messages = thread_data.get("messages", [])
    out: Optional[dict[int, list[tuple[int, int, dict]]]] = {}
    for signal in thread_data.get("pragmatic_signals") or []:
        if not isinstance(signal, str):
            continue
        spans = quoted_spans(signal)
        if not spans:
            continue
        if "→" in signal and len(spans) >= 2:
            before = _positions(spans[0], messages)
            after = [p for p in _positions(spans[-1], messages) if before and p > before[0]]
            pairs = []
            if before:
                loc = locate(spans[0], messages[before[0] - 1].get("body", "") or "")
                if loc:
                    pairs.append((before[0], loc, None))
            if after:
                loc = locate(spans[-1], messages[after[-1] - 1].get("body", "") or "")
                if loc:
                    msg = messages[before[0] - 1] if before else {}
                    pairs.append((after[-1], loc, {"text": spans[0], "pos": before[0] if before else None,
                                                   "date": msg.get("date"), "sender": sender_name(msg.get("from"))}))
            for pos, loc, contrast in pairs:
                out.setdefault(pos, []).append((loc[0], loc[1], contrast))
            continue
        for span in spans:
            for pos in _positions(span, messages):
                loc = locate(span, messages[pos - 1].get("body", "") or "")
                if loc:
                    out.setdefault(pos, []).append((loc[0], loc[1], None))
    return out


def highlights_for(
    msg: dict[str, Any],
    pos: int,
    thread_data: dict[str, Any],
    analysis: Optional[dict[str, Any]],
    author: Optional[dict[int, list[tuple[int, int, dict]]]],
) -> list[Highlight]:
    """Non-overlapping highlights of email ``pos``, in text order."""
    body = msg.get("body", "") or ""
    found: dict[tuple[int, int], Highlight] = {}

    def hit(start: int, end: int) -> Highlight:
        return found.setdefault((start, end), Highlight(start, end, body[start:end]))

    if analysis:
        for sentence in iter_strings(analysis):
            for span in quoted_spans(sentence):
                loc = locate(span, body)
                if loc:
                    h = hit(*loc)
                    h.sources.add("model")
                    if sentence.strip() not in h.context:
                        h.context.append(sentence.strip())
    for start, end, contrast in author.get(pos, []):
        h = hit(start, end)
        h.sources.add("author")
        if contrast:
            h.contrast = contrast

    ordered = sorted(found.values(), key=lambda h: (h.start, -(h.end - h.start)))
    kept: list[Highlight] = []
    for h in ordered:
        if kept and h.start < kept[-1].end:
            continue
        kept.append(h)
    return kept


# ---------------------------------------------------------------------------
# Rendering helpers
# ---------------------------------------------------------------------------


def _mark(text: str, soft: bool = False) -> str:
    """A verbatim quote. Paired or author-listed wording gets the full mark;
    spans only the model quoted get the soft one (underline), so the sentence
    the case is about stays the most visible one."""
    return f'<mark class="{"sm-hl-soft" if soft else "sm-hl"}">{escape(text)}</mark>'


def body_html(body: str, highlights: list[Highlight]) -> str:
    """The email text, escaped, with every highlight marked."""
    out: list[str] = []
    last = 0
    for h in highlights:
        out.append(escape(body[last:h.start]))
        out.append(_mark(h.text, soft=not h.primary))
        last = h.end
    out.append(escape(body[last:]))
    return "".join(out)


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().strip(".,!;:")


def sentence_html(sentence: str, highlights: list[Highlight]) -> str:
    """A model sentence with the quoted spans it shares with the email marked,
    so the wording can be found in the original above."""
    targets = [_norm(h.text) for h in highlights]
    spans = []
    for span in quoted_spans(sentence):
        norm = _norm(span)
        if any(norm == t or norm in t or t in norm for t in targets):
            i = sentence.find(span)
            if i >= 0:
                spans.append((i, i + len(span)))
    out: list[str] = []
    last = 0
    for start, end in sorted(set(spans)):
        if start < last:
            continue
        out.append(escape(sentence[last:start]))
        out.append(_mark(sentence[start:end], soft=True))
        last = end
    out.append(escape(sentence[last:]))
    return "".join(out)


def tone_of(by_position: dict[int, dict[str, Any]], pos: int) -> str:
    social = (by_position.get(pos) or {}).get("social_dynamics")
    return _as_text(social.get("tone_label")) if isinstance(social, dict) else ""


# ---------------------------------------------------------------------------
# Header evidence — who is on the email, derived from the headers only
# ---------------------------------------------------------------------------


def address_list(field: Any) -> list[str]:
    """Readable names of one or more ``Name <addr>`` entries (the address
    itself when there is no name)."""
    if not field:
        return []
    names = []
    for name, addr in email.utils.getaddresses([str(field)]):
        names.append(name.strip() or addr.strip())
    return [n for n in names if n] or [str(field)]


def address_names(field: Any) -> str:
    return ", ".join(address_list(field))


def header_notes(msg: dict[str, Any], prev: Optional[dict[str, Any]], prev_pos: int) -> dict[str, str]:
    """What changed in the audience since the previous email, from the two
    headers alone: a CC name that was not on the previous email at all
    ("added since email 2"), one that sent it, or a sender who was on CC.
    Each note is bound to the recipient it was derived from — a CC line of
    "Blair, Drew" over a previous CC of "Blair" says Drew was added, whoever
    comes first in the line. Empty when nothing can be said."""
    if not prev:
        return {}
    before = set(address_list(prev.get("from"))) | set(address_list(prev.get("to"))) | set(address_list(prev.get("cc")))
    prev_sender = set(address_list(prev.get("from")))
    prev_cc = set(address_list(prev.get("cc")))
    notes: dict[str, str] = {}
    cc_names = address_list(msg.get("cc"))
    pairs: list[tuple[str, str]] = []
    for name in cc_names:
        if name in prev_sender:
            pairs.append((name, f"sent email {prev_pos}"))
        elif name not in before:
            pairs.append((name, f"added since email {prev_pos}"))
    if pairs:
        # One name on the CC line: the note reads on its own ("added since
        # email 2"). Several: every note names its recipient.
        if len(cc_names) == 1:
            notes["CC"] = "; ".join(note for _, note in pairs)
        else:
            notes["CC"] = "; ".join(f"{name} {note}" for name, note in pairs)
    from_notes = [f"was CC on email {prev_pos}" for name in address_list(msg.get("from")) if name in prev_cc]
    if from_notes:
        notes["From"] = "; ".join(from_notes)
    return notes


def header_html(msg: dict[str, Any], prev: Optional[dict[str, Any]], pos: int) -> str:
    """From / To / CC / Date as key-value rows; CC only when the email has
    one. The notes say what changed since the previous email."""
    notes = header_notes(msg, prev, pos - 1)
    out = []
    for key, value in (("From", address_names(msg.get("from"))), ("To", address_names(msg.get("to"))),
                       ("CC", address_names(msg.get("cc"))), ("Date", str(msg.get("date") or ""))):
        if not value:
            continue
        line = f'<div><span class="sm-email-meta-key">{key}</span> {escape(value)}'
        if notes.get(key):
            line += f' <span class="sm-email-meta-note">· {escape(notes[key])}</span>'
        out.append(line + "</div>")
    return "".join(out)


def thread_row_label(msg: dict[str, Any], pos: int, selected: bool, multi_subject: bool) -> str:
    """One row of the thread list: number, date and sender on the first line;
    the subject (a case with several subjects) or the opening line of the body
    (the subject is already the page title) on the second. The open email is
    marked. Email text is escaped for Markdown, never formatted by it."""
    marker = "▶ " if selected else ""
    meta = f"{pos} · {md_escape(short_date(msg.get('date')) or 'date unknown')} · {md_escape(sender_name(msg.get('from')))}"
    if multi_subject:
        tail = md_escape(strip_subject_prefix(msg.get("subject")) or "(no subject)")
    else:
        first_line = next((line.strip() for line in str(msg.get("body") or "").splitlines() if line.strip()), "")
        tail = md_escape(first_line[:80] + ("…" if len(first_line) > 80 else ""))
    return f"{marker}{meta}  \n**{tail}**"


# ---------------------------------------------------------------------------
# Sections
# ---------------------------------------------------------------------------


def _render_addresses(msg: dict[str, Any]) -> None:
    """The full header values (addresses included) on demand."""
    lines = [f"{k}: {msg.get(k)}" for k in ("from", "to", "cc", "date", "subject") if msg.get(k)]
    with st.popover("Addresses"):
        st.text("\n".join(lines))


def _render_email(
    msg: dict[str, Any],
    pos: int,
    n: int,
    highlights: list[Highlight],
    prev: Optional[dict[str, Any]],
    multi_subject: bool = False,
) -> None:
    if multi_subject:
        st.markdown(f"#### {escape(msg.get('subject') or '(no subject)')}")
    st.markdown(kind_label("source", f"{pos} of {n}"), unsafe_allow_html=True)
    st.markdown(f'<div class="sm-email-meta">{header_html(msg, prev, pos)}</div>', unsafe_allow_html=True)
    _render_addresses(msg)
    st.markdown(f'<div class="sm-email-body">{body_html(msg.get("body", "") or "", highlights)}</div>', unsafe_allow_html=True)


def _render_earlier_wording(highlights: list[Highlight], pos: int) -> None:
    """The earlier wording the author paired with a highlighted span, each
    pair matched verbatim against the emails, with the way to the email the
    earlier wording is in."""
    paired = [h for h in highlights if h.contrast]
    if not paired:
        return
    st.markdown("**Earlier wording in this thread**")
    st.caption(
        "Pairs listed in the scenario notes, each quote matched verbatim against the emails; "
        "dotted underlines in the email are the model's own quotes."
    )
    opened: set[int] = set()
    for h in paired:
        c = h.contrast or {}
        st.markdown(f'<div class="sm-reading-quote">{_mark(h.text)}</div>', unsafe_allow_html=True)
        st.markdown(
            f'<div class="sm-reading-note">vs. email {escape(c.get("pos"))} &middot; {escape(short_date(c.get("date")))} '
            f'&middot; {escape(c.get("sender"))}</div>',
            unsafe_allow_html=True,
        )
        st.markdown(f'<div class="sm-reading-quote">{_mark(c.get("text", ""))}</div>', unsafe_allow_html=True)
        target = c.get("pos")
        if target and target not in opened:
            opened.add(target)
            st.button(
                f"Open email {target}", key=f"reader_open_email_{pos}_{target}",
                type="tertiary", on_click=set_selected_email, args=(target,),
            )


def reply_target(messages: list[dict[str, Any]]) -> int:
    """The email both cached drafts answer: the thread's last message — the
    convention every draft request is built on (``prompts/draft.py``: "two
    reply drafts for the last message in an email thread"). Kept apart from
    the reading position so a reader on email 3 is told the drafts are for
    email 5."""
    return len(messages)


def compare_label(messages: list[dict[str, Any]], pos: int) -> str:
    target = reply_target(messages)
    return "Compare replies →" if pos == target else f"Compare replies to email {target} →"


def _render_notes(
    highlights: list[Highlight],
    messages: list[dict[str, Any]],
    pos: int,
    multi_subject: bool,
) -> None:
    """Beside the email: the earlier wording the author paired, how this email
    stands to the one before it, the response times computed from the dates,
    then the way in to the replies; the whole thread as rows (the open one
    marked — this is also how the reader moves between emails) follows. On a
    narrow screen the column stacks under the email in the same order, so the
    evidence and the button stay within the first screen and the list is one
    scroll further."""
    _render_earlier_wording(highlights, pos)
    relation = relation_text(messages, pos)
    if relation:
        st.markdown(relation, unsafe_allow_html=True)

    gaps = timing_lines(messages)
    if gaps:
        st.markdown('<div class="sm-reading-note">Timing · computed from the dates</div>', unsafe_allow_html=True)
        with st.container(key="sm-timing"):
            for gap in gaps:
                st.button(
                    gap_label(gap),
                    key=f"reader_timing_{gap.start}_{gap.end}",
                    type="tertiary",
                    use_container_width=True,
                    on_click=set_selected_email,
                    args=(gap.start,),
                )

    st.button(compare_label(messages, pos), key="reader_compare_replies_top", type="primary", on_click=go_to_reader_page("replies"))

    st.markdown(f'<div class="sm-reading-note">Thread · {len(messages)} email{"s" if len(messages) != 1 else ""}</div>', unsafe_allow_html=True)
    with st.container(key="sm-thread-list"):
        for p in range(1, len(messages) + 1):
            st.button(
                thread_row_label(messages[p - 1], p, p == pos, multi_subject),
                key=f"reader_email_row_{p}",
                type="secondary" if p == pos else "tertiary",
                use_container_width=True,
                on_click=set_selected_email,
                args=(p,),
            )


def _render_brief(analysis: dict[str, Any], pos: int, highlights: list[Highlight]) -> None:
    """The model's reading of this email in short: risk and tone, what it
    says, what it may mean, and the signals in the wording — each quoting
    back to spans marked in the email above. The rest sits behind the
    expander."""
    pragmatic = analysis.get("pragmatic_inference")
    pragmatic = pragmatic if isinstance(pragmatic, dict) else {}
    social = analysis.get("social_dynamics")
    social = social if isinstance(social, dict) else {}
    risk = _as_text(analysis.get("risk_level"))
    tone = _as_text(social.get("tone_label"))

    st.markdown(kind_label("model", f"email {pos}"), unsafe_allow_html=True)
    badges = []
    if risk:
        badges.append(f"Risk {risk_pill(risk)}")
    if tone:
        badges.append(f"Tone {tone_pill(tone)}")
    if badges:
        st.markdown("&nbsp;&nbsp;".join(badges), unsafe_allow_html=True)
    st.markdown(_as_text(analysis.get("literal_content")) or UNKNOWN_LABEL)
    implicature = _as_text(pragmatic.get("implicature"))
    if implicature:
        st.markdown(f"*May mean:* {sentence_html(implicature, highlights)}", unsafe_allow_html=True)
    violations = [v for v in _as_list(pragmatic.get("gricean_violations")) if v]
    acts = [a for a in _as_list(pragmatic.get("indirect_speech_acts")) if _as_text(a)]
    if violations or acts:
        st.markdown("**Signals in the wording**")
    for v in violations:
        if isinstance(v, dict):
            maxim = _as_text(v.get("maxim")).capitalize() or "Unspecified maxim"
            desc = _as_text(v.get("description"))
            st.markdown(f"- **{escape(maxim)}** — {sentence_html(desc, highlights)}" if desc else f"- **{escape(maxim)}**",
                        unsafe_allow_html=True)
        else:
            st.markdown(f"- {escape(str(v))}")
    for a in acts:
        st.markdown(f"- *Indirect speech act* — {sentence_html(_as_text(a), highlights)}", unsafe_allow_html=True)
    st.caption("Quoted wording is marked where it occurs in the email above.")


def _render_interpretation(analysis: dict[str, Any], pos: int, highlights: list[Highlight]) -> None:
    """The complete stored analysis of one email."""
    pragmatic = analysis.get("pragmatic_inference")
    pragmatic = pragmatic if isinstance(pragmatic, dict) else {}
    social = analysis.get("social_dynamics")
    social = social if isinstance(social, dict) else {}
    risk = _as_text(analysis.get("risk_level"))

    header = "**Full analysis**"
    if risk:
        header += f"&nbsp;&nbsp;{risk_pill(risk)}"
    st.markdown(header, unsafe_allow_html=True)
    st.caption(f"Everything the precomputed analysis says about email {pos}; quoted wording is marked where it appears in the email above.")

    st.markdown("**1 · Literal content**")
    st.markdown(_as_text(analysis.get("literal_content")) or UNKNOWN_LABEL)
    st.markdown("**2 · Pragmatic inference**")
    st.markdown(f"*May mean:* {_as_text(pragmatic.get('implicature')) or UNKNOWN_LABEL}")

    violations = [v for v in _as_list(pragmatic.get("gricean_violations")) if v]
    acts = [a for a in _as_list(pragmatic.get("indirect_speech_acts")) if _as_text(a)]
    if violations:
        st.markdown("Gricean violations:")
    for v in violations:
        if isinstance(v, dict):
            maxim = _as_text(v.get("maxim")).capitalize() or "Unspecified maxim"
            desc = _as_text(v.get("description"))
            signal = _as_text(v.get("signal"))
            line = f"- **{escape(maxim)}** — {sentence_html(desc, highlights)}" if desc else f"- **{escape(maxim)}**"
            if signal:
                line += f"  \n  &nbsp;&nbsp;*Reads as:* {escape(signal)}"
            st.markdown(line, unsafe_allow_html=True)
        else:
            st.markdown(f"- {escape(str(v))}")
    if not violations:
        st.markdown("Gricean violations: none detected.")
    if acts:
        st.markdown("Indirect speech acts:")
        for a in acts:
            st.markdown(f"- *Indirect speech act* — {sentence_html(_as_text(a), highlights)}", unsafe_allow_html=True)
    else:
        st.markdown("Indirect speech acts: none detected.")

    st.markdown("**3 · Social dynamics**")
    st.markdown(f"Power: {_as_text(social.get('power_relationship')) or UNKNOWN_LABEL}")
    st.markdown(f"Face at stake: {_as_text(social.get('face_threats')) or UNKNOWN_LABEL}")
    strategy = _as_text(social.get("politeness_strategy")).lower()
    strategy_label = POLITENESS_LABELS.get(strategy, _as_text(social.get("politeness_strategy")) or UNKNOWN_LABEL)
    tone = _as_text(social.get("tone_label"))
    tone_html = f"&nbsp;{tone_pill(tone)}" if tone else ""
    st.markdown(f"Politeness: {escape(strategy_label)} &middot; Tone:{tone_html}", unsafe_allow_html=True)
    st.markdown("**4 · Risk**")
    st.markdown(risk_pill(risk) if risk else escape(UNKNOWN_LABEL), unsafe_allow_html=True)


def _render_thread_level(thread_level: Any, n: int, by_position: dict[int, dict[str, Any]]) -> None:
    thread_level = thread_level if isinstance(thread_level, dict) else {}
    with st.expander(f"Thread-level read · model · all {n} emails"):
        trajectory = [_as_text(t) for t in _as_list(thread_level.get("tone_trajectory")) if _as_text(t)]
        chips = "&nbsp;<span style='opacity:0.6'>→</span>&nbsp;".join(tone_pill(t) for t in trajectory)
        st.markdown(f"Tone across the {n} emails:&nbsp; {chips if trajectory else escape(UNKNOWN_LABEL)}", unsafe_allow_html=True)
        overall = _as_text(thread_level.get("overall_risk"))
        st.markdown(f"Overall risk:&nbsp; {risk_pill(overall) if overall else escape(UNKNOWN_LABEL)}", unsafe_allow_html=True)
        st.markdown("**Recommended strategy**")
        st.write(_as_text(thread_level.get("recommended_strategy")) or UNKNOWN_LABEL)
        mistakes = [_as_text(m) for m in _as_list(thread_level.get("common_mistakes")) if _as_text(m)]
        if mistakes:
            st.markdown("**Common mistakes a naive reply would make**")
            for m in mistakes:
                st.markdown(f"- {m}")


def _render_scenario_notes(thread_data: dict) -> None:
    """Author-provided annotation that ships with the dataset; collapsed and
    kept apart from the model's reading."""
    with st.expander("Author notes · written with the dataset, not model output"):
        st.write(thread_data.get("scenario") or "")
        st.write(thread_data.get("description") or "")
        signals = _as_list(thread_data.get("pragmatic_signals"))
        if signals:
            st.markdown("Signals the scenario was written to exhibit:")
            for s in signals:
                st.markdown(f"- {s}")


# ---------------------------------------------------------------------------
# Page
# ---------------------------------------------------------------------------


def render_casebook(thread_data: dict) -> None:
    """The Casebook page for one case: the selected email with the evidence
    around it, then the model's reading of that email — brief first, the
    full analysis and the author's notes behind expanders."""
    messages = thread_data.get("messages", [])
    n = len(messages)
    pos = selected_email(n)
    multi = is_multi_subject(thread_data)

    request = pic_request(thread_data)
    raw = load_or_generate(
        request,
        feature="pic",
        thread_data=thread_data,
        button_label="Run PIC analysis",
        generate_fn=lambda: _call_cached(request),
    )
    result = parse_pic(raw) if raw is not None else None
    if raw is not None and result is None:
        st.warning("The precomputed PIC response is not valid JSON.")
        with st.expander("Raw response"):
            st.code(raw, language="json")

    by_position: dict[int, dict[str, Any]] = {}
    unmatched: list[dict[str, Any]] = []
    if result is not None:
        by_position, unmatched = align_by_email_index(result.get("per_email_analysis"), n)

    msg = messages[pos - 1]
    prev = messages[pos - 2] if pos > 1 else None
    author = author_highlights(thread_data)
    highlights = highlights_for(msg, pos, thread_data, by_position.get(pos), author)

    with st.container(key="sm-casebook"):
        email_col, notes_col = st.columns([3, 2], vertical_alignment="top")
        with email_col:
            _render_email(msg, pos, n, highlights, prev, multi)
        with notes_col:
            _render_notes(highlights, messages, pos, multi)

    st.divider()
    analysis = by_position.get(pos)
    if raw is None:
        st.info(NOT_PRECOMPUTED)
    elif result is None:
        pass  # already warned above
    elif analysis is not None:
        _render_brief(analysis, pos, highlights)
        with st.expander(f"Full analysis for email {pos}"):
            _render_interpretation(analysis, pos, highlights)
    else:
        st.markdown(kind_label("model", f"email {pos}"), unsafe_allow_html=True)
        st.caption("No analysis entry for this email in the precomputed result.")
    if unmatched:
        with st.expander(f"Analysis entries without a matching email ({len(unmatched)})"):
            for entry in unmatched:
                st.code(entry.get("_raw", entry) if isinstance(entry, dict) else entry, language="json")

    if result is not None:
        _render_thread_level(result.get("thread_level"), n, by_position)
    _render_scenario_notes(thread_data)

    st.divider()
    col_replies, col_detail = st.columns([1, 1])
    with col_replies:
        st.button(compare_label(messages, pos).rstrip(" →"), key="reader_compare_replies", on_click=go_to_reader_page("replies"), use_container_width=True)
    with col_detail:
        st.button("Thread detail", key="reader_thread_detail", on_click=go_to_reader_page("detail"), use_container_width=True)
