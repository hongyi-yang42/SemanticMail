"""Section — Thread Overview: scenario, emails, then three precomputed modules
(intent & urgency, task extraction, summary)."""

from __future__ import annotations

import json
from typing import Any, Optional

import streamlit as st

from prompts.requests import overview_requests
from ui.components import (
    NOT_PRECOMPUTED,
    email_card,
    load_or_generate,
    render_action_items,
    render_classification_result,
    render_summary,
)


def parse_json_object(raw: str) -> Optional[dict[str, Any]]:
    try:
        result = json.loads(raw)
    except (TypeError, ValueError):
        return None
    return result if isinstance(result, dict) else None


def _render_module(title: str, request, thread_data: dict, renderer) -> None:
    """Load one Overview module from cache (or generate in local_dev) and
    render it; a missing or malformed result is stated, not faked."""
    st.markdown(f"#### {title}")
    raw = load_or_generate(
        request,
        feature=f"overview_{request.name}",
        thread_data=thread_data,
        button_label=f"Generate {title.lower()}",
        generate_fn=lambda: _call_cached(request),
    )
    if raw is None:
        st.info(NOT_PRECOMPUTED)
        return
    result = parse_json_object(raw)
    if result is None:
        st.warning(f"The precomputed {title.lower()} response is not valid JSON.")
        with st.expander("Raw response"):
            st.code(raw, language="json")
        return
    renderer(result)


def _call_cached(request) -> str:
    from llm.cache import cached_call_llm

    return cached_call_llm(
        request.system_prompt, request.user_prompt, temperature=request.temperature, model=request.model
    )


def render_overview_modules(thread_data: dict[str, Any]) -> None:
    """The three precomputed summary modules on their own (shared with the
    Reader layout, which shows the scenario and the emails elsewhere)."""
    classify, decompose, summarize = overview_requests(thread_data)
    _render_module("Intent and urgency", classify, thread_data, render_classification_result)
    st.divider()
    _render_module("Task extraction", decompose, thread_data, render_action_items)
    st.divider()
    _render_module("Thread summary", summarize, thread_data, render_summary)


def render_overview_tab(thread_data: dict[str, Any]) -> None:
    """Render the Thread Overview section for a given thread."""
    st.markdown("## Thread Overview")
    st.caption("Scenario, the full email thread, and three precomputed summary modules.")

    # --- Author-provided context ---
    with st.container(border=True):
        st.markdown("**Scenario notes** · written by the dataset author, not model output")
        st.write(thread_data.get("scenario") or "")
        st.write(thread_data.get("description") or "")
        signals = thread_data.get("pragmatic_signals")
        if isinstance(signals, list) and signals:
            st.markdown("Signals the scenario was written to exhibit:")
            for s in signals:
                st.markdown(f"- {s}")

    st.divider()

    # --- Email messages ---
    st.markdown("### Email thread")
    for i, msg in enumerate(thread_data.get("messages", [])):
        email_card(msg, i)

    st.divider()

    render_overview_modules(thread_data)
