"""Reusable UI components for SemanticMail."""

from __future__ import annotations

import hashlib
import html
import json
import re
from typing import Any, Callable, Optional, TypeVar

import streamlit as st

T = TypeVar("T")

# ---------------------------------------------------------------------------
# Label vocabularies — one badge map per prompt vocabulary
# ---------------------------------------------------------------------------

#: PIC ``risk_level`` / ``overall_risk`` (prompts/subtext.py, prompts/ablation.py)
RISK_LEVELS: tuple[str, ...] = ("safe", "caution", "warning", "critical")
_RISK_BADGE_MAP: dict[str, str] = {
    "safe": "Safe",
    "caution": "Caution",
    "warning": "Warning",
    "critical": "Critical",
}
_RISK_COLORS: dict[str, str] = {
    "safe": "#2e9e5b",
    "caution": "#c99700",
    "warning": "#e07b1a",
    "critical": "#c8373d",
    "unknown": "#8a8f98",
}

#: classify ``urgency`` (prompts/classify.py) — a different scale from risk
_URGENCY_BADGE_MAP: dict[str, str] = {
    "low": "Low",
    "medium": "Medium",
    "high": "High",
    "critical": "Critical",
}

#: PIC ``tone_label`` (prompts/subtext.py)
_TONE_COLORS: dict[str, str] = {
    "enthusiastic": "#2e9e5b",
    "warm": "#7cb342",
    "neutral": "#8a8f98",
    "cool": "#4a90d2",
    "evasive": "#e0a01a",
    "hostile": "#c8373d",
}

#: PIC ``politeness_strategy`` (prompts/subtext.py)
POLITENESS_LABELS: dict[str, str] = {
    "bald_on_record": "Bald on record",
    "positive_politeness": "Positive politeness",
    "negative_politeness": "Negative politeness",
    "off_record": "Off record",
    "avoidance": "Avoidance",
}

#: simulate ``risk_assessment`` (prompts/simulate.py)
_STRATEGY_RISK_COLORS: dict[str, str] = {
    "low_risk": "#2e9e5b",
    "medium_risk": "#c99700",
    "high_risk": "#c8373d",
}

UNKNOWN_LABEL = "Not available"


def escape(value: Any) -> str:
    """HTML-escape any value before it goes into an ``unsafe_allow_html``
    string. Model output and email text are untrusted markup."""
    return html.escape(str(value), quote=True)


_MD_SPECIALS = re.compile(r"([\\`*_\[\]<>~])")


def md_escape(value: Any) -> str:
    """Escape Markdown syntax for text that goes into a label Streamlit renders
    as Markdown (button labels): email text stays literal, never bold, a link
    or a list."""
    return _MD_SPECIALS.sub(r"\\\1", str(value if value is not None else ""))


# ---------------------------------------------------------------------------
# Kind of material — the one place the three sources are told apart
# ---------------------------------------------------------------------------

#: Which kind of material a block shows. ``source`` is the email as sent,
#: ``model`` the precomputed analysis or drafts, ``author`` the notes written
#: with the dataset, ``checked`` a note verified against the emails by hand.
KIND_LABELS = {
    "source": "Original email",
    "model": "Model interpretation",
    "author": "Author notes",
    "checked": "Verified note",
}


def kind_label(kind: str, detail: str = "") -> str:
    """The label above a block, saying which kind of material follows; ``detail``
    narrows it ("email 4", "not model output", "checked against emails 1–5").
    Rendered with ``unsafe_allow_html``; styled by ``ui/styles.py``."""
    text = KIND_LABELS.get(kind, kind)
    if detail:
        text = f"{text} · {detail}"
    return f'<div class="sm-kind sm-kind-{escape(kind)}">{escape(text)}</div>'


def risk_label(level: Any) -> str:
    """Canonical display label for a risk level; unknown values stay visible
    as-is instead of silently reading ``safe``."""
    key = str(level or "").strip().lower()
    return _RISK_BADGE_MAP.get(key, UNKNOWN_LABEL if not key else str(level))


def risk_color(level: Any) -> str:
    return _RISK_COLORS.get(str(level or "").strip().lower(), _RISK_COLORS["unknown"])


def pill_text_color(bg_hex: str) -> str:
    """Readable text colour for a saturated ``#rrggbb`` background: dark on
    the amber/orange family (white on those fails 3:1), white elsewhere."""
    try:
        r, g, b = (int(bg_hex[i:i + 2], 16) / 255 for i in (1, 3, 5))
    except (ValueError, IndexError):
        return "#fff"

    def lin(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    luminance = 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)
    return "#111" if luminance > 0.28 else "#fff"


def pill(text: Any, color: str) -> str:
    """A small coloured label. Used for risk, tone and strategy-risk only."""
    return (
        f'<span style="display:inline-block;background:{color};color:{pill_text_color(color)};'
        f'padding:1px 8px;border-radius:10px;font-size:0.78em;font-weight:600;'
        f'vertical-align:middle;white-space:nowrap">{escape(text)}</span>'
    )


def risk_pill(level: Any) -> str:
    return pill(risk_label(level).upper(), risk_color(level))


def risk_badge(risk_level: str) -> str:
    """Plain-text risk badge for markdown contexts."""
    return _RISK_BADGE_MAP.get(str(risk_level or "").lower(), UNKNOWN_LABEL)


def urgency_badge(urgency: str) -> str:
    """Plain-text urgency badge (``low|medium|high|critical``)."""
    return _URGENCY_BADGE_MAP.get(str(urgency or "").lower(), UNKNOWN_LABEL)


def tone_label(tone: Any) -> str:
    key = str(tone or "").strip().lower()
    return key.replace("_", " ").capitalize() if key else UNKNOWN_LABEL


def tone_pill(tone: Any) -> str:
    key = str(tone or "").strip().lower()
    return pill(tone_label(key), _TONE_COLORS.get(key, _RISK_COLORS["unknown"]))


def strategy_risk_pill(level: Any) -> str:
    key = str(level or "").strip().lower()
    if key not in _STRATEGY_RISK_COLORS:
        return escape(UNKNOWN_LABEL)
    return pill(key.replace("_", " ").capitalize(), _STRATEGY_RISK_COLORS[key])


def sender_name(from_field: Any) -> str:
    """Display name part of ``Name <addr>``."""
    return str(from_field or "Unknown").split("<")[0].strip() or "Unknown"


# ---------------------------------------------------------------------------
# Email rendering
# ---------------------------------------------------------------------------


def email_body(text: Any) -> None:
    """Render email text literally (no markdown) with wrapping."""
    st.markdown(
        f'<div class="sm-email-body">{escape(text or "")}</div>',
        unsafe_allow_html=True,
    )


def email_header(msg: dict[str, Any]) -> None:
    """From / To / CC / Date / Subject lines, skipping absent fields."""
    rows = [
        ("From", msg.get("from")),
        ("To", msg.get("to")),
        ("CC", msg.get("cc")),
        ("Date", msg.get("date")),
        ("Subject", msg.get("subject")),
    ]
    lines = [
        f'<div class="sm-email-meta"><span class="sm-email-meta-key">{escape(k)}</span> {escape(v)}</div>'
        for k, v in rows
        if v
    ]
    st.markdown("".join(lines), unsafe_allow_html=True)


def email_card(msg: dict[str, Any], index: int, show_header: bool = True) -> None:
    """Render one email inside a bordered container.

    Args:
        msg: Dict with ``from``, ``to``, optional ``cc``, ``date``, ``subject``, ``body``.
        index: Zero-based position in the thread.
        show_header: Render the From/To/… block (callers that show it
            themselves can skip it).
    """
    with st.container(border=True):
        st.markdown(f"**Email {index + 1}** · {escape(sender_name(msg.get('from')))}")
        if show_header:
            email_header(msg)
        email_body(msg.get("body", ""))


def thread_display(messages: list[dict[str, Any]]) -> None:
    """Render all email messages in a thread."""
    for i, msg in enumerate(messages):
        email_card(msg, i)


# ---------------------------------------------------------------------------
# Result renderers (Overview)
# ---------------------------------------------------------------------------


def render_classification_result(result: dict[str, Any]) -> None:
    """Render classification results with formatting."""
    urgency = result.get("urgency")
    c1, c2, c3 = st.columns(3)
    c1.metric("Intent", str(result.get("intent") or UNKNOWN_LABEL))
    c2.metric("Urgency", urgency_badge(urgency) if urgency else UNKNOWN_LABEL)
    confidence = result.get("confidence")
    c3.metric("Confidence", f"{confidence:.0%}" if isinstance(confidence, (int, float)) else UNKNOWN_LABEL)

    signals = result.get("urgency_signals")
    if isinstance(signals, list) and signals:
        st.markdown("**Urgency signals**")
        for signal in signals:
            st.markdown(f"- {signal}")


def render_action_items(result: dict[str, Any]) -> None:
    """Render extracted action items."""
    items = result.get("action_items")
    if not isinstance(items, list) or not items:
        st.caption("No action items in the precomputed result.")
        return

    status_label = {
        "pending": "Pending",
        "completed": "Completed",
        "blocked": "Blocked",
        "unclear": "Unclear",
    }
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            st.markdown(f"- {item}")
            continue
        status = status_label.get(str(item.get("status", "unclear")).lower(), "Unclear")
        with st.expander(f"Task {i + 1}: {item.get('task', 'Untitled')}"):
            st.markdown(f"**Owner:** {item.get('owner', 'Unassigned')}")
            st.markdown(f"**Deadline:** {item.get('deadline', 'Not specified')}")
            st.markdown(f"**Status:** {status}")
            st.markdown(f"**Source:** {item.get('source_email', 'Unknown')}")


def render_summary(result: dict[str, Any]) -> None:
    """Render thread summary."""
    st.markdown("#### Summary")
    st.write(result.get("summary") or "No summary in the precomputed result.")

    for key, heading in (
        ("key_decisions", "Key decisions"),
        ("open_questions", "Open questions"),
    ):
        items = result.get(key)
        if isinstance(items, list) and items:
            st.markdown(f"**{heading}**")
            for it in items:
                st.markdown(f"- {it}")

    participants = result.get("participants")
    if isinstance(participants, list) and participants:
        st.markdown(f"**Participants:** {', '.join(str(p) for p in participants)}")


# ---------------------------------------------------------------------------
# LLM call gating (local development only)
# ---------------------------------------------------------------------------


NOT_PRECOMPUTED = "This result is not precomputed for this scenario."


def cached_text(request: Any) -> Optional[str]:
    """Read-only lookup of a :class:`prompts.requests.Request`."""
    from llm.cache import peek_cached

    return peek_cached(request.system_prompt, request.user_prompt, request.temperature, request.model)


def load_or_generate(
    request: Any,
    *,
    feature: str,
    thread_data: dict,
    button_label: str,
    generate_fn: Callable[[], str],
) -> Optional[str]:
    """Return the cached response for ``request``.

    On a miss this returns ``None`` in the public demo (callers render the
    "not precomputed" note) and offers a generate button in ``local_dev``
    only. The public demo never shows a generate control because nothing
    there can generate anything.
    """
    from llm.cache import RUNTIME_LOCAL_DEV, _runtime

    cached = cached_text(request)
    if cached is not None:
        return cached
    if _runtime() != RUNTIME_LOCAL_DEV:
        return None
    return gated_call(
        feature=feature,
        thread_data=thread_data,
        prompt_version=f"{request.name}|{request.temperature}",
        model=request.model,
        button_label=button_label,
        placeholder="Not cached yet. Live calls are enabled in local development.",
        generate_fn=generate_fn,
    )


def _gated_session_key(feature: str, thread_data: dict, prompt_version: str, model: str) -> str:
    """Build a session_state key that captures everything that would change the
    LLM output. Prompt or model bumps invalidate stale entries automatically."""
    digest = hashlib.md5(
        json.dumps(thread_data, sort_keys=True, default=str).encode()
    ).hexdigest()[:12]
    return f"{feature}|{digest}|{prompt_version}|{model}"


def gated_call(
    *,
    feature: str,
    thread_data: dict,
    prompt_version: str,
    model: str,
    button_label: str,
    placeholder: str,
    generate_fn: Callable[[], T],
) -> Optional[T]:
    """Render a placeholder + button; cache only successful results.

    Only reached in ``local_dev``: the public demo renders cached results
    directly and never shows a generate control. The session key is derived
    from ``feature``, a hash of ``thread_data``, ``prompt_version`` and
    ``model`` so prompt or model bumps invalidate stale entries.

    Returns:
        The cached/generated result, or ``None`` if the user hasn't clicked
        the button yet (or the call was blocked).
    """
    from llm.cache import LiveCallBlockedError, RateLimitError

    key = _gated_session_key(feature, thread_data, prompt_version, model)

    cached = st.session_state.get(key)
    if cached is not None:
        return cached  # type: ignore[no-any-return]

    st.caption(placeholder)
    if st.button(button_label, key=f"btn|{key}"):
        try:
            result = generate_fn()
        except LiveCallBlockedError as exc:
            st.error(str(exc))
            return None
        except RateLimitError as exc:
            st.error(str(exc))
            return None
        # Cache only on success
        st.session_state[key] = result
        st.rerun()
    return None
