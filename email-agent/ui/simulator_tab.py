"""Section — Reply Strategies (three alternative replies for the last recipient)."""

from __future__ import annotations

import json
from typing import Any, Optional

import streamlit as st

from prompts.requests import strategies_request
from ui.components import (
    NOT_PRECOMPUTED,
    UNKNOWN_LABEL,
    email_body,
    escape,
    load_or_generate,
    strategy_risk_pill,
)

# ---------------------------------------------------------------------------
# Parsing — tolerant of empty or malformed responses
# ---------------------------------------------------------------------------


def parse_strategies(raw: str) -> Optional[dict[str, Any]]:
    """Normalise a strategies response.

    Returns ``{"strategies": [dict, ...], "recommended": int | None,
    "reasoning": str}``, or ``None`` when the response is not a JSON object.
    Non-dict strategy entries are dropped; an out-of-range or non-integer
    ``recommended`` becomes ``None``.
    """
    try:
        result = json.loads(raw)
    except (TypeError, ValueError):
        return None
    if not isinstance(result, dict):
        return None

    raw_strategies = result.get("strategies")
    if isinstance(raw_strategies, dict):
        raw_strategies = [raw_strategies]
    strategies = [s for s in (raw_strategies if isinstance(raw_strategies, list) else []) if isinstance(s, dict)]

    rec = result.get("recommended")
    recommended: Optional[int] = None
    if isinstance(rec, int) and not isinstance(rec, bool) and 0 <= rec < len(strategies):
        recommended = rec

    reasoning = result.get("reasoning")
    return {
        "strategies": strategies,
        "recommended": recommended,
        "reasoning": reasoning.strip() if isinstance(reasoning, str) else "",
    }


def _text(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    if value is None:
        return ""
    return str(value)


def _items(value: Any) -> list[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    return [_text(v) for v in value if _text(v)]


def strategy_name(strategy: dict[str, Any], index: int) -> str:
    name = _text(strategy.get("strategy_name"))
    return name.replace("_", " ").capitalize() if name else f"Strategy {index + 1}"


# ---------------------------------------------------------------------------
# Renderers
# ---------------------------------------------------------------------------


def _render_summary_table(strategies: list[dict[str, Any]], recommended: Optional[int]) -> None:
    rows = ["| Strategy | Risk | Tone |", "|---|---|---|"]
    for i, s in enumerate(strategies):
        name = strategy_name(s, i)
        if i == recommended:
            name += " (recommended)"
        risk = _text(s.get("risk_assessment")).replace("_", " ").capitalize() or UNKNOWN_LABEL
        tone = _text(s.get("tone")) or UNKNOWN_LABEL
        rows.append(f"| {escape(name)} | {escape(risk)} | {escape(tone)} |")
    st.markdown("\n".join(rows))


def _render_strategy_card(strategy: dict[str, Any], index: int, is_recommended: bool) -> None:
    with st.container(border=True):
        st.markdown(f"**{escape(strategy_name(strategy, index))}**")
        badges = strategy_risk_pill(strategy.get("risk_assessment"))
        if is_recommended:
            badges += '&nbsp;&nbsp;<span style="display:inline-block;border:1px solid currentColor;' \
                      'padding:1px 8px;border-radius:10px;font-size:0.78em;font-weight:600;' \
                      'vertical-align:middle">Recommended</span>'
        st.markdown(badges, unsafe_allow_html=True)

        st.markdown("**Reply draft**")
        draft = _text(strategy.get("reply_draft"))
        if draft:
            email_body(draft)
        else:
            st.caption("No draft text in the precomputed result.")

        tone = _text(strategy.get("tone"))
        if tone:
            st.markdown(f"**Tone** · {escape(tone)}")
        reaction = _text(strategy.get("predicted_reaction"))
        if reaction:
            st.markdown(f"**Predicted reaction** · {escape(reaction)}")

        for key, heading in (("pros", "Pros"), ("cons", "Cons")):
            items = _items(strategy.get(key))
            if items:
                st.markdown(f"**{heading}**")
                for it in items:
                    st.markdown(f"- {it}")


def _render_recommendation(strategies: list[dict[str, Any]], recommended: Optional[int], reasoning: str) -> None:
    with st.container(border=True):
        if recommended is not None:
            st.markdown(f"**Recommended · {escape(strategy_name(strategies[recommended], recommended))}**")
        else:
            st.markdown("**Recommendation**")
        if reasoning:
            st.write(reasoning)
        elif recommended is None:
            st.caption("The precomputed response names no valid recommendation.")


# ---------------------------------------------------------------------------
# Main section renderer
# ---------------------------------------------------------------------------


def _call_cached(request) -> str:
    from llm.cache import cached_call_llm

    return cached_call_llm(
        request.system_prompt, request.user_prompt, temperature=request.temperature, model=request.model
    )


def render_strategies(thread_data: dict, heading_level: str = "###") -> None:
    """The three alternative replies on their own (shared with the Reader
    layout, which supplies its own heading and a lower heading level)."""
    request = strategies_request(thread_data)
    raw = load_or_generate(
        request,
        feature="strategies",
        thread_data=thread_data,
        button_label="Generate reply strategies",
        generate_fn=lambda: _call_cached(request),
    )
    if raw is None:
        st.info(NOT_PRECOMPUTED)
        return

    parsed = parse_strategies(raw)
    if parsed is None:
        st.warning("The precomputed strategies response is not valid JSON.")
        with st.expander("Raw response"):
            st.code(raw, language="json")
        return

    strategies: list[dict[str, Any]] = parsed["strategies"]
    recommended: Optional[int] = parsed["recommended"]
    if not strategies:
        st.warning("The precomputed strategies response contains no strategies.")
        return
    if len(strategies) < 3:
        st.caption(f"The precomputed response contains {len(strategies)} strateg{'y' if len(strategies) == 1 else 'ies'} instead of 3.")

    st.markdown(f"{heading_level} At a glance")
    _render_summary_table(strategies, recommended)

    st.markdown(f"{heading_level} Side by side")
    cols = st.columns(len(strategies))
    for i, (col, strategy) in enumerate(zip(cols, strategies)):
        with col:
            _render_strategy_card(strategy, i, is_recommended=(i == recommended))

    st.divider()
    _render_recommendation(strategies, recommended, parsed["reasoning"])


def render_simulator_tab(thread_data: dict) -> None:
    """Render the Reply Strategies section."""
    st.markdown("## Reply Strategies")
    st.caption(
        "Three alternative replies the last recipient could send — direct, "
        "diplomatic, strategic concession — each with a risk assessment, a "
        "predicted reaction and its trade-offs."
    )
    render_strategies(thread_data)
