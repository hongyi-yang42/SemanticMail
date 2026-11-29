"""English display labels for the demo scenarios.

The thread ``title`` is part of every user prompt and therefore part of every
cache key, so it must never change. These labels are for the UI only; the
sidebar shows the label and resolves it back to the original title before
anything is sent to a prompt formatter.
"""

from __future__ import annotations

from typing import Optional

SCENARIO_LABELS: dict[str, str] = {
    "Thread A: 师生推荐信": "Thread A · Recommendation Letter",
    "Thread B: 实习跟进": "Thread B · Internship Follow-Up",
    "Thread C: 跨文化合作": "Thread C · Cross-Cultural Collaboration",
    "Thread D: 模糊请求": "Thread D · Ambiguous Request",
    "Thread E: 公开表扬": "Thread E · Public Praise",
    "Thread F: 同事催办": "Thread F · Colleague Follow-Up",
    "Thread G: 抄送升级": "Thread G · CC Escalation",
    "Thread H: 过度敬语": "Thread H · Excessive Politeness",
    "Thread I: 简短回复": "Thread I · Terse Replies",
    "Thread J: 道歉推诿": "Thread J · Apology and Deflection",
    "Thread K: 跨部门协作": "Thread K · Cross-Department Request",
    "Thread L: 好消息背后": "Thread L · Good News Framing",
    "Thread M: 战略性沉默": "Thread M · Strategic Silence",
    "Thread N: 称呼转变": "Thread N · Address-Form Shift",
    "Thread O: 纯信息交换": "Thread O · Information Exchange",
}

_LABEL_TO_TITLE: dict[str, str] = {label: title for title, label in SCENARIO_LABELS.items()}


def scenario_label(title: str) -> str:
    """Display label for a thread title (the title itself when unmapped,
    e.g. for a pasted email)."""
    return SCENARIO_LABELS.get(title, title)


def thread_title_for_label(label: str) -> Optional[str]:
    """Inverse of :func:`scenario_label`; ``None`` for unknown labels."""
    return _LABEL_TO_TITLE.get(label)
