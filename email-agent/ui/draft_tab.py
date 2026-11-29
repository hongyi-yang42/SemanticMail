"""Section — Reply Comparison.

Primary view: the two drafts one model produced in a single request — a
literal-only draft and a pragmatics-aware draft. The GPT-OSS reply, when
precomputed, is an additional baseline shown separately. Nothing here
ranks the drafts; the generation conditions are stated so the reader can.
"""

from __future__ import annotations

import json
import sys
from typing import Any, Optional

import streamlit as st

from prompts.requests import (
    DRAFT_TIER_DESCRIPTIONS,
    DRAFT_TIERS,
    baseline_request,
    draft_request,
    pic_request,
    resolve_draft,
)
from ui.components import NOT_PRECOMPUTED, cached_text, email_body, gated_call

# Bump when any prompt or temperature behind this section changes.
_PROMPT_VERSION = "draft_v2"

BASELINE_NOTE = (
    "One request to `openai/gpt-oss-20b` (OpenRouter, temperature 0.3) with the "
    "thread only and the instruction to write a professional reply to the latest "
    "email. It is a different model under a different prompt, so differences "
    "from the two drafts above are not attributable to pragmatics alone."
)

CONTRAST_NOTE = (
    "The two drafts are a controlled contrast inside one model and one request — "
    "not a comparison between models."
)


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------


def parse_draft_result(raw: str) -> Optional[dict[str, dict[str, Any]]]:
    """Return ``{"naive_draft": {...}, "smart_draft": {...}}`` with both values
    dicts, or ``None`` when the response is not a usable JSON object."""
    try:
        result = json.loads(raw)
    except (TypeError, ValueError):
        return None
    if not isinstance(result, dict):
        return None
    out: dict[str, dict[str, Any]] = {}
    for key in ("naive_draft", "smart_draft"):
        value = result.get(key)
        out[key] = value if isinstance(value, dict) else {}
    return out


def _draft_text(draft: dict[str, Any]) -> str:
    value = draft.get("draft_text")
    return value.strip() if isinstance(value, str) else ""


def _awareness(draft: dict[str, Any]) -> list[str]:
    value = draft.get("pragmatic_awareness")
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    return [str(v).strip() for v in value if str(v).strip()]


# ---------------------------------------------------------------------------
# Renderers
# ---------------------------------------------------------------------------


def _render_draft(label: str, draft: dict[str, Any], signals_heading: str) -> None:
    with st.container(border=True):
        st.markdown(f"**{label}**")
        approach = draft.get("approach_description")
        if isinstance(approach, str) and approach.strip():
            st.caption(approach.strip())
        text = _draft_text(draft)
        if text:
            email_body(text)
        else:
            st.caption("No draft text in the precomputed result.")
        signals = _awareness(draft)
        if signals:
            st.markdown(f"**{signals_heading}**")
            for s in signals:
                st.markdown(f"- {s}")


def _render_generation_conditions(tier: str) -> None:
    with st.container(border=True):
        st.markdown("**Generation conditions**")
        st.caption(DRAFT_TIER_DESCRIPTIONS.get(tier, ""))
        st.caption(CONTRAST_NOTE)


# ---------------------------------------------------------------------------
# Local development: populate the cache on request
# ---------------------------------------------------------------------------


def _generate_comparison(thread_data: dict) -> bool:
    """Run the PIC request (cache-first), then the PIC-conditioned draft and,
    optionally, the GPT-OSS baseline. The next rerun reads them from cache."""
    from llm.cache import cached_call_baseline_llm, cached_call_llm

    pic = pic_request(thread_data)
    pic_raw = cached_call_llm(pic.system_prompt, pic.user_prompt, pic.temperature, pic.model)
    draft = draft_request(thread_data, pic_raw, DRAFT_TIERS["pic_conditioned"])
    cached_call_llm(draft.system_prompt, draft.user_prompt, draft.temperature, draft.model)
    baseline = baseline_request(thread_data)
    try:
        cached_call_baseline_llm(baseline.system_prompt, baseline.user_prompt, baseline.temperature, baseline.model)
    except Exception as exc:  # the baseline is optional; log and keep the drafts
        print(f"[reply_comparison] GPT-OSS baseline not generated: {type(exc).__name__}: {exc}", file=sys.stderr)
    return True


# ---------------------------------------------------------------------------
# Main section renderer
# ---------------------------------------------------------------------------


def render_draft_tab(thread_data: dict) -> None:
    """Render the Reply Comparison section."""
    st.markdown("## Reply Comparison")
    st.caption(
        "Two replies to the last email, produced together by one model: one answers "
        "only the literal content, the other acts on pragmatic signals."
    )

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
        draft_result = parse_draft_result(cached_text(resolved.request) or "")
        if draft_result is None:
            st.warning("The precomputed draft response is not a usable JSON object.")
            with st.expander("Raw response"):
                st.code(cached_text(resolved.request) or "", language="json")
        elif not _draft_text(draft_result["naive_draft"]) and not _draft_text(draft_result["smart_draft"]):
            st.warning("The precomputed draft response contains no draft text.")
        else:
            col_naive, col_smart = st.columns(2)
            with col_naive:
                _render_draft("Literal-only draft", draft_result["naive_draft"], "Signals it ignores")
            with col_smart:
                _render_draft("Pragmatics-aware draft", draft_result["smart_draft"], "Signals it addresses")
    else:
        st.info("The two-draft comparison is not precomputed for this scenario.")

    st.divider()
    if baseline_text:
        with st.expander("Additional baseline — GPT-OSS 20B (minimal prompt, separate model)"):
            st.caption(BASELINE_NOTE)
            email_body(baseline_text)
    else:
        st.caption("GPT-OSS baseline not precomputed for this scenario.")
