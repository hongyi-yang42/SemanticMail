"""Reader — Replies: the two drafts one model wrote, in one request, to the
last email of the case — shown at the same level, with the generation
conditions stated from what the cache actually holds (``resolve_draft``).
The page names the email the drafts answer and quotes a line of it, so a
reader who came from email 3 knows the drafts are for email 5 and can open
it. Nothing here ranks the drafts; the reader judges. Where a draft makes a
claim that the emails do not support, a verified note beside it says so —
only for the cases that were checked by hand, and only while the claim is
still in the cached text."""

from __future__ import annotations

import re
from typing import Any

import streamlit as st

from prompts.requests import DRAFT_TIER_DESCRIPTIONS, baseline_request, resolve_draft
from ui.components import (
    NOT_PRECOMPUTED,
    cached_text,
    email_body,
    escape,
    gated_call,
    kind_label,
    sender_name,
)
from ui.draft_tab import (
    _PROMPT_VERSION,
    _awareness,
    _draft_text,
    _generate_comparison,
    parse_draft_result,
)
from ui.reader_casebook import (
    _mark,
    _render_interpretation,
    _render_scenario_notes,
    _render_thread_level,
    address_names,
    locate,
    reply_target,
    short_date,
    strip_subject_prefix,
)
from ui.styles import replies_one_at_a_time_css
from ui.subtext_tab import align_by_email_index, parse_pic
from ui.view_state import (
    READER_CASE,
    go_to_reader_page,
    set_reader_page,
    set_selected_email,
    synced,
)

TIER_LABELS = {
    "pic_conditioned": "PIC-conditioned",
    "signal_list_only": "Signal-list only",
}
LAYOUT_BOTH = "both"
LAYOUT_ONE = "one"
LAYOUT_OPTIONS = (LAYOUT_BOTH, LAYOUT_ONE)
LAYOUT_LABELS = {LAYOUT_BOTH: "Both drafts", LAYOUT_ONE: "One at a time"}
DRAFT_TITLES = ("Literal reading", "Context-aware reading")

# ---------------------------------------------------------------------------
# Verified notes — draft claims checked against the emails by hand
# ---------------------------------------------------------------------------

#: Keyed by thread title (the stable id of a case), then by draft. A claim is
#: shown only while its ``quote`` occurs verbatim in the cached draft text, so
#: a regenerated draft never carries a note about wording it no longer has.
#: ``against`` cites the original wording it was checked against.
VERIFIED_NOTES: dict[str, dict[str, Any]] = {
    "Thread M: 战略性沉默": {
        "basis": "checked against emails 1–5 of this case",
        "smart_draft": [
            {
                "quote": "I have prepared a detailed budget justification and a timeline",
                "against": 'Email 3 offers only to prepare one — "Happy to prepare a formal budget justification if needed." '
                           "No timeline is mentioned anywhere in the thread.",
            },
            {
                "quote": "a decision will be made by early April",
                "against": 'No date appears in the thread. Email 5 says only "Let\'s discuss when the semester starts."',
            },
        ],
    },
    "Thread A: 师生推荐信": {
        "basis": "checked against emails 1–4 of this case",
        "smart_draft": [
            {
                "quote": "I have prepared a bullet-point summary of my key achievements",
                "against": "Email 3 lists the key points inside the email itself and attaches a CV and transcript; "
                           "it does not say a separate summary exists.",
            },
        ],
    },
}


def verified_claims(thread_data: dict[str, Any], draft_key: str, draft_text: str) -> list[dict[str, str]]:
    """The checked claims about one draft that still occur verbatim in it."""
    notes = VERIFIED_NOTES.get(str(thread_data.get("title") or ""), {})
    return [c for c in notes.get(draft_key, []) if isinstance(c, dict) and c.get("quote") and locate(c["quote"], draft_text)]


def verified_basis(thread_data: dict[str, Any]) -> str:
    return str(VERIFIED_NOTES.get(str(thread_data.get("title") or ""), {}).get("basis") or "checked against the emails")


def draft_html(text: str, claims: list[dict[str, str]]) -> str:
    """The draft as written, with the sentences a verified note is about marked
    (verbatim spans only; a claim the draft no longer contains is simply not
    in ``claims``)."""
    spans = sorted({locate(c["quote"], text) for c in claims} - {None})
    out: list[str] = []
    last = 0
    for start, end in spans:
        if start < last:
            continue
        out.append(escape(text[last:start]))
        out.append(_mark(text[start:end]))
        last = end
    out.append(escape(text[last:]))
    return "".join(out)


# ---------------------------------------------------------------------------
# Session-only preferences: the wide-screen layout choice and which of the two
# drafts the switcher has open (neither is a reading position)
# ---------------------------------------------------------------------------


def _layout() -> str:
    return st.session_state.get("nav_replies_layout", LAYOUT_BOTH)


def _write_layout() -> None:
    st.session_state["nav_replies_layout"] = st.session_state["reader_replies_layout"]


def _write_pick() -> None:
    st.session_state["nav_replies_pick"] = st.session_state["reader_replies_pick"]


# ---------------------------------------------------------------------------
# The email the drafts answer
# ---------------------------------------------------------------------------


def first_sentence(body: Any) -> str:
    """A line of the email a reader can find again in it: the first line of
    at least twenty characters, cut at its first full stop. Empty when the
    body has no such line."""
    for line in str(body or "").splitlines():
        line = line.strip()
        if len(line) < 20:
            continue
        m = re.search(r"^(.{20,}?[.!?])(\s|$)", line)
        return (m.group(1) if m else line[:120]).strip()
    return ""


def _open_email(pos: int) -> None:
    set_selected_email(pos)
    set_reader_page(READER_CASE)


def _render_target(thread_data: dict[str, Any]) -> int:
    """Who the drafts answer, the subject, and one line of the original; the
    button opens that email in the Casebook."""
    messages = thread_data.get("messages", [])
    target = reply_target(messages)
    msg = messages[target - 1] if messages else {}
    subject = strip_subject_prefix(msg.get("subject")) or "(no subject)"
    to = address_names(msg.get("to"))
    route = f"{escape(sender_name(msg.get('from')))} → {escape(to)}" if to else escape(sender_name(msg.get("from")))
    quote = first_sentence(msg.get("body"))
    quoted = quote and locate(quote, msg.get("body", "") or "")
    head, open_col = st.columns([5, 1], vertical_alignment="center")
    with head:
        st.markdown(f"#### Replies to email {target} · {escape(subject)}")
        st.markdown(
            f'<div class="sm-reading-note">{route} &middot; {escape(short_date(msg.get("date")))}'
            + (f'<br>“{escape(quote)}”' if quoted else "")
            + "</div>",
            unsafe_allow_html=True,
        )
    with open_col:
        st.button(f"View email {target}", key="reader_view_target", type="secondary", use_container_width=True,
                  on_click=_open_email, args=(target,))
    return target


# ---------------------------------------------------------------------------
# Renderers
# ---------------------------------------------------------------------------


def _render_draft(title: str, draft: dict[str, Any], signals_heading: str, claims: list[dict[str, str]], basis: str) -> None:
    st.markdown(f"#### {title}")
    text = _draft_text(draft)
    if text:
        st.markdown(f'<div class="sm-email-body">{draft_html(text, claims)}</div>', unsafe_allow_html=True)
    else:
        st.caption("No draft text in the precomputed result.")
    approach = draft.get("approach_description")
    if isinstance(approach, str) and approach.strip():
        st.caption(approach.strip())
    if claims:
        st.markdown(kind_label("checked", basis), unsafe_allow_html=True)
        for c in claims:
            st.markdown(f"- “{escape(c['quote'])}” — {escape(c['against'])}")
    signals = _awareness(draft)
    if signals:
        with st.expander(f"{signals_heading} ({len(signals)})"):
            for s in signals:
                st.markdown(f"- {escape(s)}")


#: One line per tier, shown above the drafts; the full wording sits behind
#: "Generation details" so the drafts start high on the page.
TIER_SHORT = {
    "pic_conditioned": "Generated together in one DeepSeek request using the thread and its PIC analysis.",
    "signal_list_only": "Generated together in one DeepSeek request using the thread and its author-listed signals (no PIC analysis).",
}


def _render_generation_conditions(tier: str) -> None:
    """One line above the drafts; the full wording on demand below them."""
    st.caption(TIER_SHORT.get(tier, DRAFT_TIER_DESCRIPTIONS.get(tier, "")))


def _render_generation_details(tier: str) -> None:
    with st.expander("Generation details"):
        st.markdown(f"**Generation conditions** · {TIER_LABELS.get(tier, tier)}")
        st.caption(DRAFT_TIER_DESCRIPTIONS.get(tier, ""))
        st.caption(
            "Both drafts come from that one request — a controlled contrast inside one model, "
            "not a comparison between models. Shown as written; neither is ranked."
        )


def _render_model_analysis(thread_data: dict[str, Any], target: int) -> None:
    """The full analysis of the email the drafts answer, and the author's
    notes, on demand."""
    from prompts.requests import pic_request

    raw = cached_text(pic_request(thread_data))
    st.markdown(kind_label("model", f"what the drafts were told about email {target}"), unsafe_allow_html=True)
    if raw is None:
        st.info(NOT_PRECOMPUTED)
        return
    result = parse_pic(raw)
    if result is None:
        st.warning("The precomputed PIC response is not valid JSON.")
        return
    by_position, _ = align_by_email_index(result.get("per_email_analysis"), len(thread_data.get("messages", [])))
    analysis = by_position.get(target)
    if analysis is None:
        st.caption("No analysis entry for this email in the precomputed result.")
    else:
        with st.expander(f"Full analysis for email {target}"):
            _render_interpretation(analysis, target, [])
    _render_thread_level(result.get("thread_level"), len(thread_data.get("messages", [])), by_position)


# ---------------------------------------------------------------------------
# Page
# ---------------------------------------------------------------------------


def render_reader_replies(thread_data: dict[str, Any]) -> None:
    """The Replies page for one case."""
    target = _render_target(thread_data)

    resolved = resolve_draft(thread_data, cached_text)
    baseline_text = cached_text(baseline_request(thread_data))

    if resolved is None and baseline_text is None:
        from llm.cache import RUNTIME_LOCAL_DEV, _runtime

        if _runtime() != RUNTIME_LOCAL_DEV:
            st.info(NOT_PRECOMPUTED)
            return
        gated_call(
            feature="reply_comparison",
            thread_data=thread_data,
            prompt_version=_PROMPT_VERSION,
            model="deepseek-chat",
            button_label="Generate comparison",
            placeholder="Not cached yet. Live calls are enabled in local development.",
            generate_fn=lambda: _generate_comparison(thread_data),
        )
        _render_model_analysis(thread_data, target)
        _render_scenario_notes(thread_data)
        st.button("Back to the email", key="reader_back_to_case", on_click=go_to_reader_page(READER_CASE))
        return

    if resolved is not None:
        st.markdown(kind_label("model", "both drafts from one request"), unsafe_allow_html=True)
        _render_generation_conditions(resolved.tier)
        raw = cached_text(resolved.request) or ""
        draft_result = parse_draft_result(raw)
        if draft_result is None:
            st.warning("The precomputed draft response is not a usable JSON object.")
            with st.expander("Raw response"):
                st.code(raw, language="json")
        elif not _draft_text(draft_result["naive_draft"]) and not _draft_text(draft_result["smart_draft"]):
            st.warning("The precomputed draft response contains no draft text.")
        else:
            basis = verified_basis(thread_data)
            drafts = (
                (DRAFT_TITLES[0], draft_result["naive_draft"], "Signals it ignores",
                 verified_claims(thread_data, "naive_draft", _draft_text(draft_result["naive_draft"]))),
                (DRAFT_TITLES[1], draft_result["smart_draft"], "Signals it addresses",
                 verified_claims(thread_data, "smart_draft", _draft_text(draft_result["smart_draft"]))),
            )
            # The screen width picks what shows (ui/styles.py). Wide: the
            # layout choice and both drafts side by side — or, if the reader
            # picks "One at a time", the switcher and the chosen draft (the
            # override below). Narrow: nothing to choose first; the switcher
            # and the chosen draft. Every block is rendered from this one
            # resolution and the ones that do not apply are display:none —
            # no blank space, not in the Tab order.
            synced("reader_replies_layout", _layout())
            with st.container(key="sm-replies-layout"):
                st.radio(
                    "Draft layout",
                    LAYOUT_OPTIONS,
                    format_func=lambda o: LAYOUT_LABELS[o],
                    horizontal=True,
                    key="reader_replies_layout",
                    on_change=_write_layout,
                    help="Both drafts side by side, or one at a time. A narrow screen shows one at a time by itself.",
                )
            with st.container(key="sm-replies-wide"):
                cols = st.columns(2)
                for col, (title, draft, heading, claims) in zip(cols, drafts):
                    with col:
                        _render_draft(title, draft, heading, claims, basis)
            with st.container(key="sm-replies-narrow"):
                pick = st.session_state.get("nav_replies_pick", 0)
                if pick not in (0, 1):
                    pick = 0
                synced("reader_replies_pick", pick)
                st.radio(
                    "Draft",
                    [0, 1],
                    format_func=lambda i: DRAFT_TITLES[i],
                    horizontal=True,
                    label_visibility="collapsed",
                    key="reader_replies_pick",
                    on_change=_write_pick,
                )
                title, draft, heading, claims = drafts[pick]
                _render_draft(title, draft, heading, claims, basis)
            if _layout() == LAYOUT_ONE:
                with st.container(key="sm-replies-override"):  # holds nothing but a <style>; hidden by ui/styles.py
                    st.markdown(replies_one_at_a_time_css(), unsafe_allow_html=True)
    else:
        st.info("The two-draft comparison is not precomputed for this scenario.")

    if resolved is not None:
        _render_generation_details(resolved.tier)
    st.divider()
    if baseline_text:
        with st.expander("Baseline from another model — GPT-OSS 20B (separate request, different prompt)"):
            st.caption(
                "One request to `openai/gpt-oss-20b` (OpenRouter, temperature 0.3) with the "
                "thread only and the instruction to write a professional reply to the latest "
                "email. It is a different model under a different prompt, so differences "
                "from the two drafts above are not attributable to pragmatics alone."
            )
            email_body(baseline_text)
    else:
        st.caption("No independent baseline is precomputed for this scenario.")

    _render_model_analysis(thread_data, target)
    _render_scenario_notes(thread_data)

    st.divider()
    st.button("Back to the email", key="reader_back_to_case", on_click=go_to_reader_page(READER_CASE))
