"""Canonical request construction for the precomputed demo.

Every LLM request the demo UI can issue is built here, once, so that the UI,
the cache warmer and the coverage check look up exactly the same cache keys.
Changing a prompt, temperature or model in this module is the only way to
change what the UI asks for — and the coverage check will flag the resulting
cache misses.

Request order inside :func:`demo_requests` is the order the UI sections need
them: Overview (classify → decompose → summarize), PIC analysis, reply
strategies, reply comparison (GPT-OSS baseline, then the two-draft request,
which consumes the cached PIC response), and the two ablation conditions
(condition A *is* the PIC request).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Optional

from prompts.ablation import (
    ABLATION_SYSTEM_PROMPT,
    NO_ANALYSIS_SYSTEM_PROMPT,
    format_ablation_user_prompt,
    format_no_analysis_user_prompt,
)
from prompts.baseline_gptoss import (
    BASELINE_GPTOSS_SYSTEM_PROMPT,
    format_baseline_gptoss_user_prompt,
)
from prompts.classify import CLASSIFY_SYSTEM_PROMPT, CLASSIFY_USER_PROMPT_TEMPLATE
from prompts.decompose import DECOMPOSE_SYSTEM_PROMPT, DECOMPOSE_USER_PROMPT_TEMPLATE
from prompts.draft import DRAFT_SYSTEM_PROMPT, format_draft_user_prompt
from prompts.simulate import SIMULATE_SYSTEM_PROMPT, format_simulate_user_prompt
from prompts.subtext import SUBTEXT_SYSTEM_PROMPT, format_subtext_user_prompt
from prompts.summarize import SUMMARIZE_SYSTEM_PROMPT, SUMMARIZE_USER_PROMPT_TEMPLATE

DEEPSEEK_MODEL = "deepseek-chat"
GPTOSS_MODEL = "baseline-gptoss"

# Temperatures used by the UI. The draft request runs hotter than the
# analysis requests (see ui/draft_tab.py history); keep them as-is so the
# existing cache stays valid.
ANALYSIS_TEMPERATURE = 0.3
DRAFT_TEMPERATURE = 0.5


@dataclass(frozen=True)
class Request:
    """One cache-keyed LLM request: everything ``_cache_key`` hashes."""

    name: str
    system_prompt: str
    user_prompt: str
    temperature: float
    model: str = DEEPSEEK_MODEL
    #: Name of the request whose cached response was spliced into
    #: ``user_prompt`` (the draft request consumes the PIC response).
    depends_on: Optional[str] = None

    @property
    def is_structured(self) -> bool:
        """True when the response is expected to be a JSON object."""
        return self.name != "baseline_gptoss"


# ---------------------------------------------------------------------------
# Overview — the three modules share one message rendering
# ---------------------------------------------------------------------------


def format_overview_messages(messages: list[dict[str, Any]]) -> str:
    """Render messages for the Overview prompt templates."""
    parts: list[str] = []
    for i, msg in enumerate(messages):
        parts.append(
            f"[Email {i + 1}] From: {msg['from']}\n"
            f"To: {msg['to']}\n"
            f"Date: {msg['date']}\n"
            f"Subject: {msg['subject']}\n\n"
            f"{msg['body']}"
        )
    return "\n\n---\n\n".join(parts)


def _overview_subject(thread: dict[str, Any]) -> str:
    messages = thread.get("messages", [])
    return messages[0].get("subject", "") if messages else ""


def overview_requests(thread: dict[str, Any]) -> list[Request]:
    subject = _overview_subject(thread)
    messages_text = format_overview_messages(thread.get("messages", []))
    return [
        Request(
            "classify",
            CLASSIFY_SYSTEM_PROMPT,
            CLASSIFY_USER_PROMPT_TEMPLATE.format(subject=subject, messages=messages_text),
            ANALYSIS_TEMPERATURE,
        ),
        Request(
            "decompose",
            DECOMPOSE_SYSTEM_PROMPT,
            DECOMPOSE_USER_PROMPT_TEMPLATE.format(subject=subject, messages=messages_text),
            ANALYSIS_TEMPERATURE,
        ),
        Request(
            "summarize",
            SUMMARIZE_SYSTEM_PROMPT,
            SUMMARIZE_USER_PROMPT_TEMPLATE.format(subject=subject, messages=messages_text),
            ANALYSIS_TEMPERATURE,
        ),
    ]


# ---------------------------------------------------------------------------
# Individual requests
# ---------------------------------------------------------------------------


def pic_request(thread: dict[str, Any]) -> Request:
    """4-layer Pragmatic Inference Chain analysis (ablation condition A)."""
    return Request(
        "subtext",
        SUBTEXT_SYSTEM_PROMPT,
        format_subtext_user_prompt(thread),
        ANALYSIS_TEMPERATURE,
    )


def strategies_request(thread: dict[str, Any]) -> Request:
    return Request(
        "simulate",
        SIMULATE_SYSTEM_PROMPT,
        format_simulate_user_prompt(thread),
        ANALYSIS_TEMPERATURE,
    )


def baseline_request(thread: dict[str, Any]) -> Request:
    return Request(
        "baseline_gptoss",
        BASELINE_GPTOSS_SYSTEM_PROMPT,
        format_baseline_gptoss_user_prompt(thread),
        ANALYSIS_TEMPERATURE,
        model=GPTOSS_MODEL,
    )


def draft_request(thread: dict[str, Any], pic_response: str, temperature: float = DRAFT_TEMPERATURE) -> Request:
    """Both replies (literal-only + pragmatics-aware) from one request.
    With ``pic_response`` the request is PIC-conditioned; without it the
    model only sees the scenario's author-listed signals."""
    return Request(
        "draft",
        DRAFT_SYSTEM_PROMPT,
        format_draft_user_prompt(thread, pic_response),
        temperature,
        depends_on="subtext" if pic_response else None,
    )


# The two draft generation conditions the demo knows about, in preference
# order. ``pic_conditioned`` is what the UI asks for first; the
# ``signal_list_only`` tier recovers the drafts warmed before the PIC
# response was being injected, so no new calls are needed to show them.
DRAFT_TIERS: dict[str, float] = {
    "pic_conditioned": DRAFT_TEMPERATURE,
    "signal_list_only": ANALYSIS_TEMPERATURE,
}

DRAFT_TIER_DESCRIPTIONS: dict[str, str] = {
    "pic_conditioned": (
        "One DeepSeek request (temperature 0.5) that received the thread and the "
        "PIC analysis of this scenario. The literal-only draft is the same model "
        "instructed to answer only the explicit content; the pragmatics-aware draft "
        "is the same model instructed to act on the PIC analysis."
    ),
    "signal_list_only": (
        "One DeepSeek request (temperature 0.3) that received the thread and the "
        "scenario's author-listed pragmatic signals, but no PIC analysis. The "
        "literal-only draft is the same model instructed to answer only the explicit "
        "content; the pragmatics-aware draft is the same model instructed to act on "
        "the listed signals."
    ),
}


@dataclass(frozen=True)
class DraftResolution:
    """Which cached draft request a thread's comparison uses."""

    request: Request
    tier: str


def resolve_draft(thread: dict[str, Any], lookup: Callable[[Request], Optional[str]]) -> Optional[DraftResolution]:
    """Return the first draft request (in ``DRAFT_TIERS`` order) that has a
    cached response, or ``None`` when neither tier is cached.

    ``lookup`` must be read-only (e.g. :func:`llm.cache.peek_cached`).
    """
    pic_response = lookup(pic_request(thread))
    if pic_response:
        primary = draft_request(thread, pic_response, DRAFT_TIERS["pic_conditioned"])
        if lookup(primary) is not None:
            return DraftResolution(primary, "pic_conditioned")
    fallback = draft_request(thread, "", DRAFT_TIERS["signal_list_only"])
    if lookup(fallback) is not None:
        return DraftResolution(fallback, "signal_list_only")
    return None


def ablation_requests(thread: dict[str, Any]) -> list[Request]:
    return [
        Request(
            "ablation_B_generic",
            ABLATION_SYSTEM_PROMPT,
            format_ablation_user_prompt(thread),
            ANALYSIS_TEMPERATURE,
        ),
        Request(
            "ablation_C_no_analysis",
            NO_ANALYSIS_SYSTEM_PROMPT,
            format_no_analysis_user_prompt(thread),
            ANALYSIS_TEMPERATURE,
        ),
    ]


# ---------------------------------------------------------------------------
# Full demo request list
# ---------------------------------------------------------------------------


def comparison_requests(thread: dict[str, Any], lookup: Callable[[Request], Optional[str]]) -> list[Request]:
    """Requests behind the Reply Comparison section: the GPT-OSS baseline and
    whichever draft request :func:`resolve_draft` found in the cache (the
    draft is omitted when neither tier is cached)."""
    requests = [baseline_request(thread)]
    resolved = resolve_draft(thread, lookup)
    if resolved is not None:
        requests.append(resolved.request)
    return requests


def demo_requests(thread: dict[str, Any], lookup: Callable[[Request], Optional[str]] = lambda _r: None) -> list[Request]:
    """Every request the demo UI issues for ``thread``.

    ``lookup`` returns the cached response text for a request (or ``None``).
    It is consulted for the PIC response the draft request embeds and for
    the draft tiers; with the default (always-``None``) lookup the draft
    request is left out.
    """
    requests = overview_requests(thread)
    requests.append(pic_request(thread))
    requests.append(strategies_request(thread))
    requests.extend(comparison_requests(thread, lookup))
    requests.extend(ablation_requests(thread))
    return requests


ALL_MODULE_NAMES = (
    "classify",
    "decompose",
    "summarize",
    "subtext",
    "simulate",
    "baseline_gptoss",
    "draft",
    "ablation_B_generic",
    "ablation_C_no_analysis",
)
