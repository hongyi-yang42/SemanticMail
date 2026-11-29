"""Section — PIC Analysis (4-layer Pragmatic Inference Chain).

Each email is shown side by side with its own analysis, aligned by the
``email_index`` the model returned. Scenario notes written by the dataset
author are shown separately and labelled as such, so they are never read
as model output.
"""

from __future__ import annotations

import json
from typing import Any, Optional

import streamlit as st

from prompts.requests import pic_request
from ui.components import (
    NOT_PRECOMPUTED,
    POLITENESS_LABELS,
    UNKNOWN_LABEL,
    email_card,
    escape,
    load_or_generate,
    risk_pill,
    tone_pill,
)

# ---------------------------------------------------------------------------
# Parsing helpers — tolerant of the shapes models actually return
# ---------------------------------------------------------------------------


def _as_text(value: Any) -> str:
    """Strings pass through; lists become '; '-joined items; anything
    else becomes its str(). ``None``/empty → ''."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (list, tuple)):
        return "; ".join(_as_text(v) for v in value if _as_text(v))
    return str(value)


def _as_list(value: Any) -> list[Any]:
    if isinstance(value, list):
        return value
    if value is None:
        return []
    return [value]


def parse_pic(raw: str) -> Optional[dict[str, Any]]:
    """Parse a PIC response; ``None`` when it is not a JSON object."""
    try:
        result = json.loads(raw)
    except (TypeError, ValueError):
        return None
    return result if isinstance(result, dict) else None


def align_by_email_index(
    per_email: Any, n_messages: int
) -> tuple[dict[int, dict[str, Any]], list[dict[str, Any]]]:
    """Map analyses to 1-based message positions using ``email_index``.

    Returns ``(by_position, unmatched)``. Analyses with a missing, non-integer,
    out-of-range or duplicate index go to ``unmatched`` so they are still
    shown rather than silently dropped.
    """
    by_position: dict[int, dict[str, Any]] = {}
    unmatched: list[dict[str, Any]] = []
    for analysis in _as_list(per_email):
        if not isinstance(analysis, dict):
            unmatched.append({"_raw": analysis})
            continue
        idx = analysis.get("email_index")
        try:
            pos = int(idx)
        except (TypeError, ValueError):
            pos = -1
        if 1 <= pos <= n_messages and pos not in by_position:
            by_position[pos] = analysis
        else:
            unmatched.append(analysis)
    return by_position, unmatched


# ---------------------------------------------------------------------------
# Renderers
# ---------------------------------------------------------------------------


def _render_scenario_notes(thread_data: dict) -> None:
    """Author-provided annotation that ships with the dataset."""
    with st.container(border=True):
        st.markdown("**Scenario notes** · written by the dataset author, not model output")
        st.write(thread_data.get("description") or "")
        signals = _as_list(thread_data.get("pragmatic_signals"))
        if signals:
            st.markdown("Signals the scenario was written to exhibit:")
            for s in signals:
                st.markdown(f"- {s}")


def _render_violations(violations: Any) -> None:
    items = [v for v in _as_list(violations) if v]
    if not items:
        st.markdown("Gricean violations: none detected.")
        return
    st.markdown("Gricean violations:")
    for v in items:
        if isinstance(v, dict):
            maxim = _as_text(v.get("maxim")).capitalize() or "Unspecified maxim"
            desc = _as_text(v.get("description"))
            signal = _as_text(v.get("signal"))
            line = f"- **{maxim}** — {desc}" if desc else f"- **{maxim}**"
            if signal:
                line += f"  \n  &nbsp;&nbsp;*Signal:* {signal}"
            st.markdown(line)
        else:
            st.markdown(f"- {v}")


def _render_analysis_card(analysis: dict[str, Any], position: Any) -> None:
    """One email's PIC chain. ``position`` is the 1-based email number the
    analysis was aligned to (never trust ``from`` for alignment), or a
    display string for entries that could not be aligned."""
    pragmatic = analysis.get("pragmatic_inference")
    pragmatic = pragmatic if isinstance(pragmatic, dict) else {}
    social = analysis.get("social_dynamics")
    social = social if isinstance(social, dict) else {}

    risk = _as_text(analysis.get("risk_level"))
    header = f"**Analysis · Email {escape(position)}**"
    if risk:
        header += f"&nbsp;&nbsp;{risk_pill(risk)}"
    tone = _as_text(social.get("tone_label"))

    with st.container(border=True):
        st.markdown(header, unsafe_allow_html=True)
        st.markdown("**1 · Literal content**")
        st.write(_as_text(analysis.get("literal_content")) or UNKNOWN_LABEL)

        st.markdown("**2 · Pragmatic inference**")
        _render_violations(pragmatic.get("gricean_violations"))
        acts = [a for a in _as_list(pragmatic.get("indirect_speech_acts")) if _as_text(a)]
        if acts:
            st.markdown("Indirect speech acts:")
            for a in acts:
                st.markdown(f"- {_as_text(a)}")
        else:
            st.markdown("Indirect speech acts: none detected.")
        implicature = _as_text(pragmatic.get("implicature"))
        st.markdown(f"Implicature: {_as_text(implicature) or UNKNOWN_LABEL}")

        st.markdown("**3 · Social dynamics**")
        st.markdown(f"Power relationship: {_as_text(social.get('power_relationship')) or UNKNOWN_LABEL}")
        st.markdown(f"Face threats: {_as_text(social.get('face_threats')) or UNKNOWN_LABEL}")
        strategy = _as_text(social.get("politeness_strategy")).lower()
        strategy_label = POLITENESS_LABELS.get(strategy, _as_text(social.get("politeness_strategy")) or UNKNOWN_LABEL)
        tone_html = f"&nbsp;&nbsp;{tone_pill(tone)}" if tone else f"&nbsp;&nbsp;{escape(UNKNOWN_LABEL)}"
        st.markdown(f"Politeness strategy: {escape(strategy_label)}", unsafe_allow_html=False)
        st.markdown(f"Tone:{tone_html}", unsafe_allow_html=True)

        st.markdown("**4 · Risk**")
        st.markdown(risk_pill(risk) if risk else escape(UNKNOWN_LABEL), unsafe_allow_html=True)


def _render_thread_level(thread_level: Any) -> None:
    thread_level = thread_level if isinstance(thread_level, dict) else {}
    with st.container(border=True):
        st.markdown("**Thread-level** · model-generated")
        trajectory = [t for t in _as_list(thread_level.get("tone_trajectory")) if _as_text(t)]
        if trajectory:
            chips = "&nbsp;<span style='opacity:0.6'>→</span>&nbsp;".join(tone_pill(t) for t in trajectory)
            st.markdown(f"Tone trajectory:&nbsp; {chips}", unsafe_allow_html=True)
        else:
            st.markdown(f"Tone trajectory: {UNKNOWN_LABEL}")
        overall = _as_text(thread_level.get("overall_risk"))
        st.markdown(
            f"Overall risk:&nbsp; {risk_pill(overall) if overall else escape(UNKNOWN_LABEL)}",
            unsafe_allow_html=True,
        )
        st.markdown("**Recommended strategy**")
        st.write(_as_text(thread_level.get("recommended_strategy")) or UNKNOWN_LABEL)
        mistakes = [m for m in _as_list(thread_level.get("common_mistakes")) if _as_text(m)]
        if mistakes:
            st.markdown("**Common mistakes a naive reply would make**")
            for m in mistakes:
                st.markdown(f"- {_as_text(m)}")


# ---------------------------------------------------------------------------
# Main render function
# ---------------------------------------------------------------------------


def render_subtext_tab(thread_data: dict) -> None:
    """Render the PIC Analysis section for a thread."""
    st.markdown("## PIC Analysis")
    st.caption(
        "4-layer Pragmatic Inference Chain per email — literal content → pragmatic "
        "inference (Grice) → social dynamics (Brown & Levinson, Spencer-Oatey) → risk."
    )

    _render_scenario_notes(thread_data)
    st.divider()

    request = pic_request(thread_data)
    raw = load_or_generate(
        request,
        feature="pic",
        thread_data=thread_data,
        button_label="Run PIC analysis",
        generate_fn=lambda: _call_cached(request),
    )
    if raw is None:
        st.info(NOT_PRECOMPUTED)
        return

    result = parse_pic(raw)
    if result is None:
        st.warning("The precomputed PIC response is not valid JSON.")
        with st.expander("Raw response"):
            st.code(raw, language="json")
        return

    messages = thread_data.get("messages", [])
    per_email = result.get("per_email_analysis")
    by_position, unmatched = align_by_email_index(per_email, len(messages))
    if not by_position and not unmatched:
        st.warning("The precomputed PIC response contains no per-email analysis.")
        return

    st.markdown("### Email by email")
    st.caption("Left: the email as sent. Right: the model's analysis of that email.")
    for i, msg in enumerate(messages, start=1):
        left, right = st.columns([1, 1])
        with left:
            email_card(msg, i - 1)
        with right:
            analysis = by_position.get(i)
            if analysis is not None:
                _render_analysis_card(analysis, i)
            else:
                with st.container(border=True):
                    st.markdown(f"**Analysis · Email {i}**")
                    st.caption("No analysis entry for this email in the precomputed result.")

    if unmatched:
        st.markdown("### Analysis entries without a matching email")
        st.caption("These entries carry an email_index that does not match any message; shown for completeness.")
        for analysis in unmatched:
            if "_raw" in analysis:
                st.code(json.dumps(analysis["_raw"], ensure_ascii=False, indent=2))
            else:
                _render_analysis_card(analysis, f"? (email_index={analysis.get('email_index')!r})")

    st.divider()
    _render_thread_level(result.get("thread_level"))


def _call_cached(request) -> str:
    from llm.cache import cached_call_llm

    return cached_call_llm(
        request.system_prompt, request.user_prompt, temperature=request.temperature, model=request.model
    )
