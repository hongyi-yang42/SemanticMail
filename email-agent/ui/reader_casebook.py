"""Reader — Casebook: one email of a case, its wording, and what the model
read into it.

Data-driven end to end. The email text comes from the thread; the highlights
are spans that the stored analysis (or the author's signal list) quotes *and*
that occur verbatim in that email; the earlier wording shown beside a
highlight comes from the same signal entry; the reply gap is computed from
the dates. Nothing is typed in for a particular case, so all 15 cases render
from existing data and a quote that is not in the email is simply not shown.
"""

from __future__ import annotations

import email.utils
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Iterator, Optional

import streamlit as st

from prompts.requests import pic_request
from ui.components import (
    NOT_PRECOMPUTED,
    UNKNOWN_LABEL,
    POLITENESS_LABELS,
    escape,
    load_or_generate,
    risk_pill,
    sender_name,
    tone_pill,
)
from ui.subtext_tab import _as_list, _as_text, _call_cached, align_by_email_index, parse_pic
from ui.view_state import go_to_reader_page, selected_email, set_selected_email, synced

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


def reply_gap_days(messages: list[dict[str, Any]], pos: int) -> Optional[int]:
    """Whole days from email ``pos - 1`` to email ``pos`` (1-based); ``None``
    for the first email, an undatable pair or a non-positive gap."""
    if pos < 2:
        return None
    before = parse_date(messages[pos - 2].get("date"))
    after = parse_date(messages[pos - 1].get("date"))
    if before is None or after is None:
        return None
    gap = (after - before).days
    return gap if gap > 0 else None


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


def author_highlights(thread_data: dict[str, Any]) -> dict[int, list[tuple[int, int, Optional[dict]]]]:
    """Per 1-based email position: the spans the author's signal list quotes.

    An entry written as ``'A' → 'B'`` is a shift: ``A`` is taken from its
    first occurrence and ``B`` from its last occurrence after that, and ``B``
    gets ``A`` as its contrast. Other entries quote every occurrence.
    """
    messages = thread_data.get("messages", [])
    out: dict[int, list[tuple[int, int, Optional[dict]]]] = {}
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
    author: dict[int, list[tuple[int, int, Optional[dict]]]],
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


def email_strip_label(msg: dict[str, Any], pos: int) -> str:
    return f"{pos} · {sender_name(msg.get('from'))}"


def tone_of(by_position: dict[int, dict[str, Any]], pos: int) -> str:
    social = (by_position.get(pos) or {}).get("social_dynamics")
    return _as_text(social.get("tone_label")) if isinstance(social, dict) else ""


# ---------------------------------------------------------------------------
# Sections
# ---------------------------------------------------------------------------


_RE_PREFIX = re.compile(r"^\s*(re|fw|fwd)\s*:\s*", re.IGNORECASE)


def same_subject(a: Any, b: Any) -> bool:
    """True when two subject lines name the same thread (``Re:`` and ``Fwd:``
    prefixes ignored)."""
    def norm(value: Any) -> str:
        text = str(value or "").strip()
        while True:
            stripped = _RE_PREFIX.sub("", text)
            if stripped == text:
                return text.strip().lower()
            text = stripped
    return norm(a) == norm(b) and bool(norm(a))


def _render_email(msg: dict[str, Any], pos: int, n: int, highlights: list[Highlight], thread_subject: Any = None) -> None:
    subject = msg.get("subject") or "(no subject)"
    if not same_subject(subject, thread_subject):
        st.markdown(f"#### {escape(subject)}", unsafe_allow_html=True)
    to_name = sender_name(msg.get("to")) if msg.get("to") else ""
    route = f"{sender_name(msg.get('from'))} to {to_name}" if to_name else sender_name(msg.get("from"))
    st.markdown(
        f'<div class="sm-reading-note">Email {pos} of {n} &middot; {escape(msg.get("date", ""))} &middot; {escape(route)}</div>',
        unsafe_allow_html=True,
    )
    st.markdown(f'<div class="sm-email-body">{body_html(msg.get("body", "") or "", highlights)}</div>', unsafe_allow_html=True)


def _render_notes(
    highlights: list[Highlight],
    messages: list[dict[str, Any]],
    pos: int,
    by_position: dict[int, dict[str, Any]],
) -> None:
    """Beside the email: the earlier wording the author paired with a
    highlighted span, the reply gap, the thread so far, then the way in to
    the replies. On a narrow screen the columns stack and the thread-so-far
    moves below the button (``ui/styles.py``), so the order there reads:
    key wording, earlier wording, Compare replies, the rest of the thread,
    then the full analysis."""
    paired = [h for h in highlights if h.contrast]
    if paired:
        st.markdown("**Earlier wording in this thread**")
        st.caption(
            "Pairs listed in the scenario notes, each quote matched verbatim against the emails; "
            "dotted underlines in the email are the model's own quotes."
        )
        opened: set[int] = set()
        for i, h in enumerate(paired):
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
                    on_click=set_selected_email, args=(target,),
                )

    gap = reply_gap_days(messages, pos)
    if gap is not None:
        before, after = messages[pos - 2], messages[pos - 1]
        same_sender = sender_name(before.get("from")) == sender_name(after.get("from"))
        verb = "Sent" if same_sender else "Replied"
        st.markdown(
            f'{verb} **{gap} day{"s" if gap != 1 else ""}** after email {pos - 1} '
            f'({escape(short_date(before.get("date")))} → {escape(short_date(after.get("date")))})'
        )

    if pos > 1:
        label = f"Earlier in this thread ({pos - 1} of {len(messages)} emails)"
        # keyed so the narrow layout can move it below the button (ui/styles.py)
        with st.container(key="sm-casebook-history"), st.expander(label):
            for p in range(1, pos):
                m = messages[p - 1]
                tone = tone_of(by_position, p)
                tone_html = f"&nbsp;{tone_pill(tone)}" if tone else ""
                st.markdown(
                    f'<div class="sm-reading-note">{p} &middot; {escape(short_date(m.get("date")))} &middot; '
                    f'{escape(sender_name(m.get("from")))}{tone_html}</div>',
                    unsafe_allow_html=True,
                )
    st.button("Compare replies →", key="reader_compare_replies_top", type="primary", on_click=go_to_reader_page("replies"))


def _render_interpretation(analysis: dict[str, Any], pos: int, highlights: list[Highlight]) -> None:
    pragmatic = analysis.get("pragmatic_inference")
    pragmatic = pragmatic if isinstance(pragmatic, dict) else {}
    social = analysis.get("social_dynamics")
    social = social if isinstance(social, dict) else {}
    risk = _as_text(analysis.get("risk_level"))

    header = "**Model interpretation**"
    if risk:
        header += f"&nbsp;&nbsp;{risk_pill(risk)}"
    st.markdown(header, unsafe_allow_html=True)
    st.caption(f"What the precomputed analysis read into email {pos}; quoted wording is marked where it appears in the email above.")

    st.markdown(_as_text(analysis.get("literal_content")) or UNKNOWN_LABEL)
    st.markdown(f"*May mean:* {_as_text(pragmatic.get('implicature')) or UNKNOWN_LABEL}")

    violations = [v for v in _as_list(pragmatic.get("gricean_violations")) if v]
    acts = [a for a in _as_list(pragmatic.get("indirect_speech_acts")) if _as_text(a)]
    if violations or acts:
        st.markdown("**Signals in the wording**")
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
        for a in acts:
            st.markdown(f"- *Indirect speech act* — {sentence_html(_as_text(a), highlights)}", unsafe_allow_html=True)

    strategy = _as_text(social.get("politeness_strategy")).lower()
    strategy_label = POLITENESS_LABELS.get(strategy, _as_text(social.get("politeness_strategy")) or UNKNOWN_LABEL)
    tone = _as_text(social.get("tone_label"))
    st.markdown("**Relationship and face**")
    st.markdown(f"Power: {_as_text(social.get('power_relationship')) or UNKNOWN_LABEL}")
    st.markdown(f"Face at stake: {_as_text(social.get('face_threats')) or UNKNOWN_LABEL}")
    tone_html = f"&nbsp;{tone_pill(tone)}" if tone else ""
    st.markdown(f"Politeness: {escape(strategy_label)} &middot; Tone:{tone_html}", unsafe_allow_html=True)


def _render_thread_level(thread_level: Any, n: int, by_position: dict[int, dict[str, Any]]) -> None:
    thread_level = thread_level if isinstance(thread_level, dict) else {}
    with st.expander("Thread-level read (model)"):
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
    with st.expander("Scenario notes · written by the dataset author, not model output"):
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


def _write_email() -> None:
    set_selected_email(st.session_state["reader_email"])


def render_casebook(thread_data: dict) -> None:
    """The Casebook page for one case: the selected email first, its wording
    annotated, then the model's reading of that email."""
    messages = thread_data.get("messages", [])
    n = len(messages)
    pos = selected_email(n)

    synced("reader_email", pos)
    st.radio(
        "Email",
        list(range(1, n + 1)),
        index=pos - 1,
        format_func=lambda p: email_strip_label(messages[p - 1], p),
        horizontal=True,
        label_visibility="collapsed",
        key="reader_email",
        on_change=_write_email,
    )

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
    author = author_highlights(thread_data)
    highlights = highlights_for(msg, pos, thread_data, by_position.get(pos), author)

    with st.container(key="sm-casebook"):
        email_col, notes_col = st.columns([3, 2])
        with email_col:
            _render_email(msg, pos, n, highlights, thread_data.get("subject") or (messages[0].get("subject") if messages else None))
        with notes_col:
            _render_notes(highlights, messages, pos, by_position)

    st.divider()
    analysis = by_position.get(pos)
    if raw is None:
        st.info(NOT_PRECOMPUTED)
    elif result is None:
        pass  # already warned above
    elif analysis is not None:
        _render_interpretation(analysis, pos, highlights)
    else:
        st.markdown(f"**Model interpretation** · email {pos}")
        st.caption("No analysis entry for this email in the precomputed result.")
    if unmatched:
        with st.expander(f"Analysis entries without a matching email ({len(unmatched)})"):
            for entry in unmatched:
                st.code(entry["_raw"] if "_raw" in entry else entry, language="json")

    if result is not None:
        _render_thread_level(result.get("thread_level"), n, by_position)
    _render_scenario_notes(thread_data)

    st.divider()
    col_replies, col_detail = st.columns([1, 1])
    with col_replies:
        st.button("Compare replies", key="reader_compare_replies", on_click=go_to_reader_page("replies"), use_container_width=True)
    with col_detail:
        st.button("Thread detail", key="reader_thread_detail", on_click=go_to_reader_page("detail"), use_container_width=True)
