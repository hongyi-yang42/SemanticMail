"""Unit tests for presentation-layer parsing and label mapping."""

from __future__ import annotations

import json

import pytest

from data.scenario_labels import scenario_label, thread_title_for_label
from prompts.requests import (
    DRAFT_TEMPERATURE,
    DRAFT_TIERS,
    draft_request,
    pic_request,
    resolve_draft,
)
from ui.components import (
    POLITENESS_LABELS,
    RISK_LEVELS,
    _RISK_COLORS,
    _STRATEGY_RISK_COLORS,
    _TONE_COLORS,
    escape,
    pill_text_color,
    risk_badge,
    risk_color,
    risk_label,
    sender_name,
    strategy_risk_pill,
    tone_label,
    urgency_badge,
)
from ui.draft_tab import parse_draft_result
from ui.simulator_tab import parse_strategies, strategy_name
from ui.subtext_tab import align_by_email_index, parse_pic

# ---------------------------------------------------------------------------
# Label vocabularies
# ---------------------------------------------------------------------------


def test_risk_badge_uses_pic_vocabulary():
    """safe/caution/warning/critical must all map — none may read Unknown."""
    for level in RISK_LEVELS:
        assert risk_badge(level) == level.capitalize()
        assert risk_label(level) == level.capitalize()
    assert risk_badge("safe") == "Safe"
    assert risk_badge("SAFE") == "Safe"
    assert risk_badge("unknown-word") == "Not available"
    assert risk_badge(None) == "Not available"
    assert risk_badge("") == "Not available"
    assert risk_color(None) == risk_color("nonsense")  # both the unknown grey


def test_urgency_badge_is_a_separate_scale():
    """Urgency (low/medium/high/critical) is not risk (safe/caution/…)."""
    for level in ("low", "medium", "high", "critical"):
        assert urgency_badge(level) == level.capitalize()
    assert urgency_badge("safe") == "Not available"
    assert risk_badge("low") == "Not available"


def test_tone_and_politeness_labels():
    assert tone_label("bald_on_record") == "Bald on record"
    assert tone_label(None) == "Not available"
    assert set(POLITENESS_LABELS) == {
        "bald_on_record", "positive_politeness", "negative_politeness", "off_record", "avoidance",
    }


def test_strategy_risk_pill_rejects_unknown():
    assert "Medium" in strategy_risk_pill("medium_risk")
    assert "Not available" in strategy_risk_pill("safe")  # PIC vocabulary is wrong here
    assert "Not available" in strategy_risk_pill(None)


def test_pill_text_is_dark_on_amber_and_white_elsewhere():
    """White on the amber/orange family is below 3:1; those get dark text."""
    assert pill_text_color("#c99700") == "#111"  # caution
    assert pill_text_color("#e07b1a") == "#111"  # warning
    assert pill_text_color("#2e9e5b") == "#fff"  # safe
    assert pill_text_color("#c8373d") == "#fff"  # critical
    assert pill_text_color("not-a-color") == "#fff"
    for group in (_RISK_COLORS, _TONE_COLORS, _STRATEGY_RISK_COLORS):
        for color in group.values():
            assert pill_text_color(color) in ("#111", "#fff")


def test_escape_and_sender_name():
    assert escape("<b>a & b</b>") == "&lt;b&gt;a &amp; b&lt;/b&gt;"
    assert escape(None) == "None"
    assert sender_name("Li Wei <liwei@university.edu>") == "Li Wei"
    assert sender_name("") == "Unknown"
    assert sender_name(None) == "Unknown"


# ---------------------------------------------------------------------------
# Scenario labels never touch thread data
# ---------------------------------------------------------------------------


def test_scenario_labels_are_display_only():
    from data.threads import THREAD_MAP

    for title, thread in THREAD_MAP.items():
        assert thread["title"] == title  # untouched
        assert thread_title_for_label(scenario_label(title)) == title
    assert thread_title_for_label("nonsense") is None


# ---------------------------------------------------------------------------
# PIC parsing and alignment
# ---------------------------------------------------------------------------


def _pic(entries, n_traj=0):
    return json.dumps({
        "per_email_analysis": entries,
        "thread_level": {"tone_trajectory": ["warm"] * n_traj, "overall_risk": "caution"},
    })


def test_parse_pic_rejects_non_object():
    assert parse_pic("not json") is None
    assert parse_pic("[1, 2]") is None
    assert parse_pic(None) is None
    assert parse_pic("{}") == {}


def test_align_by_email_index_matches_positions():
    entries = [
        {"email_index": 2, "from": "B"},
        {"email_index": 1, "from": "A"},
        {"email_index": 3, "from": "C"},
    ]
    by_pos, unmatched = align_by_email_index(entries, 3)
    assert [by_pos[i]["from"] for i in (1, 2, 3)] == ["A", "B", "C"]
    assert unmatched == []


def test_align_by_email_index_quarantines_bad_indices():
    entries = [
        {"email_index": 1, "from": "ok"},
        {"email_index": "2", "from": "string index is coerced"},
        {"email_index": 9, "from": "out of range"},
        {"from": "missing index"},
        {"email_index": 1, "from": "duplicate"},
        "not a dict",
    ]
    by_pos, unmatched = align_by_email_index(entries, 3)
    assert set(by_pos) == {1, 2}
    assert by_pos[1]["from"] == "ok"
    assert len(unmatched) == 4
    assert unmatched[-1] == {"_raw": "not a dict"}


def test_align_with_no_analysis_list():
    by_pos, unmatched = align_by_email_index(None, 3)
    assert by_pos == {} and unmatched == []


# ---------------------------------------------------------------------------
# Strategies parsing — empty and malformed responses
# ---------------------------------------------------------------------------


def test_parse_strategies_happy_path():
    raw = json.dumps({
        "strategies": [{"strategy_name": "direct", "risk_assessment": "high_risk"},
                       {"strategy_name": "diplomatic"},
                       {"strategy_name": "strategic_concession"}],
        "recommended": 1,
        "reasoning": " because ",
    })
    parsed = parse_strategies(raw)
    assert parsed["recommended"] == 1
    assert parsed["reasoning"] == "because"
    assert strategy_name(parsed["strategies"][0], 0) == "Direct"
    assert strategy_name({}, 4) == "Strategy 5"


@pytest.mark.parametrize(
    "raw",
    [
        "", "not json", "null", "[]", '"string"',
        json.dumps({}),
        json.dumps({"strategies": []}),
        json.dumps({"strategies": "oops"}),
        json.dumps({"strategies": [1, "x", None]}),
    ],
)
def test_parse_strategies_empty_or_malformed(raw):
    """Nothing raises; the result always has a list of dict strategies."""
    parsed = parse_strategies(raw)
    if parsed is None:
        assert raw in ("", "not json", "null", "[]", '"string"')
        return
    assert parsed["strategies"] == []
    assert parsed["recommended"] is None
    assert parsed["reasoning"] == ""


@pytest.mark.parametrize("rec", [-1, 3, 99, "1", 1.0, True, None])
def test_parse_strategies_rejects_bad_recommended(rec):
    raw = json.dumps({"strategies": [{}, {}, {}], "recommended": rec})
    assert parse_strategies(raw)["recommended"] is None


def test_parse_strategies_accepts_dict_as_single_strategy():
    parsed = parse_strategies(json.dumps({"strategies": {"strategy_name": "direct"}, "recommended": 0}))
    assert len(parsed["strategies"]) == 1
    assert parsed["recommended"] == 0


# ---------------------------------------------------------------------------
# Draft parsing
# ---------------------------------------------------------------------------


def test_parse_draft_result_tolerates_shapes():
    assert parse_draft_result("nope") is None
    assert parse_draft_result("[]") is None
    parsed = parse_draft_result(json.dumps({"naive_draft": "text not dict", "smart_draft": {"draft_text": "hi"}}))
    assert parsed == {"naive_draft": {}, "smart_draft": {"draft_text": "hi"}}
    assert parse_draft_result(json.dumps({})) == {"naive_draft": {}, "smart_draft": {}}


# ---------------------------------------------------------------------------
# Draft resolution — primary tier first, signal-list tier as recovery
# ---------------------------------------------------------------------------


class _FakeCache:
    def __init__(self, responses):
        self.responses = responses  # request -> text

    def __call__(self, request):
        return self.responses.get(request)


def _thread():
    return {"title": "T", "messages": [{"from": "a", "to": "b", "date": "d", "subject": "s", "body": "x"}]}


def test_resolve_draft_prefers_pic_conditioned_tier():
    thread = _thread()
    pic = pic_request(thread)
    primary = draft_request(thread, "PIC TEXT", DRAFT_TIERS["pic_conditioned"])
    fallback = draft_request(thread, "", DRAFT_TIERS["signal_list_only"])
    assert primary.temperature == DRAFT_TEMPERATURE == 0.5
    assert "PIC TEXT" in primary.user_prompt
    assert fallback.temperature == 0.3 and fallback.depends_on is None

    both = _FakeCache({pic: "PIC TEXT", primary: "drafts", fallback: "drafts"})
    assert resolve_draft(thread, both).tier == "pic_conditioned"
    only_fallback = _FakeCache({pic: "PIC TEXT", fallback: "drafts"})
    assert resolve_draft(thread, only_fallback).tier == "signal_list_only"
    nothing = _FakeCache({pic: "PIC TEXT"})
    assert resolve_draft(thread, nothing) is None
    assert resolve_draft(thread, _FakeCache({})) is None
