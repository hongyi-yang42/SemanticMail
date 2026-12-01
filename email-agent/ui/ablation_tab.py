"""Section — Ablation (three prompting conditions side by side).

A: Full PIC (Grice + Brown & Levinson + Spencer-Oatey)
B: Generic subtext analysis, no theoretical framing
C: No analysis framing ("review this thread")

All three share one JSON schema. This section reports what each condition
returned; it does not argue that one condition is better.
"""

from __future__ import annotations

import json
from typing import Any, Optional

import streamlit as st

from prompts.requests import ablation_requests, pic_request
from ui.components import UNKNOWN_LABEL, cached_text, escape, risk_pill

CONDITION_LABELS = {
    "subtext": "A · Full PIC",
    "ablation_B_generic": "B · Generic",
    "ablation_C_no_analysis": "C · No framing",
}

CONDITION_NOTES = {
    "subtext": "Structured 4-layer prompt naming Grice, Brown & Levinson and Spencer-Oatey.",
    "ablation_B_generic": "Asked to analyse subtext and social dynamics without the frameworks.",
    "ablation_C_no_analysis": "Asked only to review the thread; same JSON schema demanded.",
}

_RISK_ORDER = {"safe": 0, "caution": 1, "warning": 2, "critical": 3}


# ---------------------------------------------------------------------------
# Loading / extraction
# ---------------------------------------------------------------------------


def _load(request) -> tuple[Optional[str], Optional[dict[str, Any]], bool]:
    """Return ``(raw_text, parsed, is_malformed)`` for one condition.

    ``raw_text`` is ``None`` when nothing is cached; ``parsed`` is ``None``
    when the cached text is not a JSON object (``is_malformed`` then True).
    """
    raw = cached_text(request)
    if raw is None:
        return None, None, False
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return raw, None, True
    if not isinstance(parsed, dict):
        return raw, None, True
    return raw, parsed, False


def _count_signals(per_email: Any) -> Optional[int]:
    """Number of Gricean violations + indirect speech acts across the thread.
    ``None`` when the response carries no per-email list at all, so an
    unavailable count never displays as zero."""
    if not isinstance(per_email, list):
        return None
    total = 0
    for email in per_email:
        if not isinstance(email, dict):
            continue
        pi = email.get("pragmatic_inference")
        pi = pi if isinstance(pi, dict) else {}
        violations = pi.get("gricean_violations")
        acts = pi.get("indirect_speech_acts")
        total += len(violations if isinstance(violations, list) else [])
        total += len(acts if isinstance(acts, list) else [])
    return total


def _extract(analysis: Optional[dict[str, Any]]) -> dict[str, Any]:
    """Fields shown in the comparison grid for one condition."""
    if not analysis:
        return {
            "risk": None,
            "signals": None,
            "tones": [],
            "key_observation": None,
            "per_email": [],
        }

    thread_level = analysis.get("thread_level")
    thread_level = thread_level if isinstance(thread_level, dict) else {}
    per_email = analysis.get("per_email_analysis")
    per_email = per_email if isinstance(per_email, list) else []
    tones = thread_level.get("tone_trajectory")
    tones = [str(t) for t in tones] if isinstance(tones, list) else []

    risk = thread_level.get("overall_risk")
    risk = str(risk) if risk is not None else None

    # Pick the implicature from the email with the most signals; fall back to
    # the dominant politeness strategy or the thread recommendation.
    best_observation = ""
    best_count = -1
    for email in per_email:
        if not isinstance(email, dict):
            continue
        pi = email.get("pragmatic_inference")
        pi = pi if isinstance(pi, dict) else {}
        count = len(pi.get("gricean_violations") or []) + len(pi.get("indirect_speech_acts") or [])
        imp = str(pi.get("implicature") or "").strip()
        if imp and count > best_count:
            best_count = count
            best_observation = imp
    if not best_observation:
        strategies = [
            str(email.get("social_dynamics", {}).get("politeness_strategy"))
            for email in per_email
            if isinstance(email, dict) and isinstance(email.get("social_dynamics"), dict)
            and email["social_dynamics"].get("politeness_strategy")
        ]
        if strategies:
            best_observation = f"Dominant strategy: {max(set(strategies), key=strategies.count)}"
        elif thread_level.get("recommended_strategy"):
            best_observation = str(thread_level["recommended_strategy"])[:160]

    return {
        "risk": risk,
        "signals": _count_signals(per_email),
        "tones": tones,
        "key_observation": best_observation or None,
        "per_email": per_email,
    }


# ---------------------------------------------------------------------------
# Divergence note — descriptive only
# ---------------------------------------------------------------------------


def _divergence_summary(
    extracts: dict[str, dict[str, Any]], labels: dict[str, str]
) -> Optional[str]:
    """Describe how the risk labels differ across loaded conditions, or
    ``None`` when fewer than two loaded conditions carry a risk label.
    ``labels`` maps request names to the display labels shown above each
    column, so the note reads the same way the grid does."""
    risks = {labels.get(key, key): ext["risk"] for key, ext in extracts.items() if ext["risk"]}
    if len(risks) < 2:
        return None
    if len(set(risks.values())) <= 1:
        return None
    ordered = sorted(risks.items(), key=lambda kv: _RISK_ORDER.get(str(kv[1]).lower(), -1), reverse=True)
    highest_label, highest = ordered[0]
    lowest_label, lowest = ordered[-1]
    return (
        f"Risk labels differ: {escape(highest_label)} = **{escape(highest)}**, "
        f"{escape(lowest_label)} = **{escape(lowest)}**. Single runs at temperature 0.3; "
        f"treat the difference as an observation, not a measured effect."
    )


# ---------------------------------------------------------------------------
# Renderers
# ---------------------------------------------------------------------------


def _render_condition(label: str, note: str, raw: Optional[str], analysis: Optional[dict[str, Any]], ext: dict[str, Any]) -> None:
    with st.container(border=True):
        st.markdown(f"**{escape(label)}**")
        st.caption(note)

        if raw is None:
            st.caption("Not precomputed for this scenario.")
            return
        if analysis is None:
            st.caption("The precomputed response is not valid JSON.")
            with st.expander("Raw response"):
                st.code(raw, language="json")
            return

        st.markdown(
            f"Risk level:&nbsp; {risk_pill(ext['risk']) if ext['risk'] else escape(UNKNOWN_LABEL)}",
            unsafe_allow_html=True,
        )
        signals = ext["signals"]
        st.metric("Pragmatic signals", str(signals) if signals is not None else UNKNOWN_LABEL)
        st.caption("Gricean violations + indirect speech acts across the thread")

        st.markdown("**Tone trajectory**")
        tones = ext["tones"]
        if tones:
            st.markdown(" → ".join(escape(t) for t in tones))
        else:
            st.caption(UNKNOWN_LABEL)

        st.markdown("**Key observation**")
        if ext["key_observation"]:
            st.write(ext["key_observation"])
        else:
            st.caption(UNKNOWN_LABEL)

        if ext["per_email"]:
            with st.expander("Per-email detail"):
                for email in ext["per_email"]:
                    if not isinstance(email, dict):
                        continue
                    pos = email.get("email_index", "?")
                    risk = str(email.get("risk_level") or UNKNOWN_LABEL)
                    st.markdown(f"**Email {escape(pos)} · {escape(email.get('from', 'Unknown'))}** · {escape(risk)}")
                    pi = email.get("pragmatic_inference")
                    pi = pi if isinstance(pi, dict) else {}
                    imp = str(pi.get("implicature") or "").strip()
                    if imp:
                        st.markdown(f"*Implicature:* {imp}")
                    for v in pi.get("gricean_violations") or []:
                        if isinstance(v, dict):
                            st.markdown(f"- {escape(str(v.get('maxim', '?')).capitalize())}: {v.get('description', '')}")
                        else:
                            st.markdown(f"- {v}")
                    st.markdown("")


def render_ablation(thread_data: dict) -> None:
    """The three-condition comparison on its own (shared with the Reader
    layout, which supplies its own heading)."""
    pic = pic_request(thread_data)
    requests = {"subtext": pic, "ablation_B_generic": None, "ablation_C_no_analysis": None}
    b, c = ablation_requests(thread_data)
    requests["ablation_B_generic"] = b
    requests["ablation_C_no_analysis"] = c

    raws: dict[str, Optional[str]] = {}
    analyses: dict[str, Optional[dict[str, Any]]] = {}
    extracts: dict[str, dict[str, Any]] = {}
    for key, request in requests.items():
        raw, analysis, _ = _load(request)
        raws[key] = raw
        analyses[key] = analysis
        extracts[key] = _extract(analysis)

    if all(raw is None for raw in raws.values()):
        st.info("No ablation results are precomputed for this scenario.")
        return

    div_note = _divergence_summary(extracts, CONDITION_LABELS)
    if div_note:
        st.markdown(div_note)

    cols = st.columns(len(requests))
    for col, (key, label) in zip(cols, CONDITION_LABELS.items()):
        with col:
            _render_condition(label, CONDITION_NOTES[key], raws[key], analyses[key], extracts[key])


def render_ablation_tab(thread_data: dict) -> None:
    """Render the Ablation section."""
    st.markdown("## Ablation")
    st.caption(
        "The same thread analysed under three prompting conditions with the same "
        "JSON schema enforced. One precomputed run per condition."
    )
    render_ablation(thread_data)
