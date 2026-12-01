"""Reader — Replies: the two drafts one model wrote, in one request, to the
last email of the case — shown at the same level, with the generation
conditions stated from what the cache actually holds (``resolve_draft``).
Nothing here ranks the drafts; the reader judges."""

from __future__ import annotations

from typing import Any

import streamlit as st

from prompts.requests import DRAFT_TIER_DESCRIPTIONS, baseline_request, resolve_draft
from ui.components import NOT_PRECOMPUTED, cached_text, email_body, escape, gated_call, sender_name
from ui.draft_tab import (
    _PROMPT_VERSION,
    _awareness,
    _draft_text,
    _generate_comparison,
    parse_draft_result,
)
from ui.styles import replies_one_at_a_time_css
from ui.view_state import READER_CASE, go_to_reader_page, synced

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
# Renderers
# ---------------------------------------------------------------------------


def _render_draft(title: str, draft: dict[str, Any], signals_heading: str) -> None:
    st.markdown(f"#### {title}")
    text = _draft_text(draft)
    if text:
        email_body(text)
    else:
        st.caption("No draft text in the precomputed result.")
    approach = draft.get("approach_description")
    if isinstance(approach, str) and approach.strip():
        st.caption(approach.strip())
    signals = _awareness(draft)
    if signals:
        with st.expander(f"{signals_heading} ({len(signals)})"):
            for s in signals:
                st.markdown(f"- {s}")


#: One line per tier, shown above the drafts; the full wording sits behind
#: "Generation details" so the drafts start high on the page.
TIER_SHORT = {
    "pic_conditioned": "Generated together in one DeepSeek request using the thread and its PIC analysis.",
    "signal_list_only": "Generated together in one DeepSeek request using the thread and its author-listed signals (no PIC analysis).",
}


def _render_generation_conditions(tier: str) -> None:
    st.caption(TIER_SHORT.get(tier, DRAFT_TIER_DESCRIPTIONS.get(tier, "")))
    with st.expander("Generation details"):
        st.markdown(f"**Generation conditions** · {TIER_LABELS.get(tier, tier)}")
        st.caption(DRAFT_TIER_DESCRIPTIONS.get(tier, ""))
        st.caption(
            "Both drafts come from that one request — a controlled contrast inside one model, "
            "not a comparison between models. Shown as written; neither is ranked."
        )


# ---------------------------------------------------------------------------
# Page
# ---------------------------------------------------------------------------


def render_reader_replies(thread_data: dict) -> None:
    """The Replies page for one case."""
    messages = thread_data.get("messages", [])
    last = messages[-1] if messages else {}
    st.markdown(f"#### Replies to email {len(messages)} · {escape(sender_name(last.get('from')))}")
    st.caption("Two replies to it, written together by one model: one answers only the literal content, the other acts on pragmatic signals.")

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
        return

    if resolved is not None:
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
            drafts = (
                (DRAFT_TITLES[0], draft_result["naive_draft"], "Signals it ignores"),
                (DRAFT_TITLES[1], draft_result["smart_draft"], "Signals it addresses"),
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
                    index=LAYOUT_OPTIONS.index(_layout()),
                    format_func=lambda o: LAYOUT_LABELS[o],
                    horizontal=True,
                    key="reader_replies_layout",
                    on_change=_write_layout,
                    help="Both drafts side by side, or one at a time. A narrow screen shows one at a time by itself.",
                )
            with st.container(key="sm-replies-wide"):
                cols = st.columns(2)
                for col, (title, draft, heading) in zip(cols, drafts):
                    with col:
                        _render_draft(title, draft, heading)
            with st.container(key="sm-replies-narrow"):
                pick = st.session_state.get("nav_replies_pick", 0)
                if pick not in (0, 1):
                    pick = 0
                synced("reader_replies_pick", pick)
                st.radio(
                    "Draft",
                    [0, 1],
                    index=pick,
                    format_func=lambda i: DRAFT_TITLES[i],
                    horizontal=True,
                    label_visibility="collapsed",
                    key="reader_replies_pick",
                    on_change=_write_pick,
                )
                title, draft, heading = drafts[pick]
                _render_draft(title, draft, heading)
            if _layout() == LAYOUT_ONE:
                with st.container(key="sm-replies-override"):  # holds nothing but a <style>; hidden by ui/styles.py
                    st.markdown(replies_one_at_a_time_css(), unsafe_allow_html=True)
    else:
        st.info("The two-draft comparison is not precomputed for this scenario.")

    st.divider()
    if baseline_text:
        with st.expander("Additional baseline — GPT-OSS 20B (separate model, minimal prompt)"):
            st.caption(
                "One request to `openai/gpt-oss-20b` (OpenRouter, temperature 0.3) with the "
                "thread only and the instruction to write a professional reply to the latest "
                "email. It is a different model under a different prompt, so differences "
                "from the two drafts above are not attributable to pragmatics alone."
            )
            email_body(baseline_text)
    else:
        st.caption("No independent baseline is precomputed for this scenario.")

    st.button("Back to the email", key="reader_back_to_case", on_click=go_to_reader_page(READER_CASE))
