"""The public demo must be fully interactive from precomputed results.

These tests read the real ``data/cache`` directory (not a tmp dir) with the
network mocked, and assert that every scenario × section renders without a
"not precomputed" state and without a single call reaching ``call_llm``.
They double as the pytest mirror of ``python warm_cache.py --check``.
"""

from __future__ import annotations

import os

import pytest

from data.scenario_labels import SCENARIO_LABELS, scenario_label
from data.threads import THREAD_MAP
from prompts.requests import (
    ALL_MODULE_NAMES,
    ablation_requests,
    baseline_request,
    overview_requests,
    pic_request,
    resolve_draft,
    strategies_request,
)
from warm_cache import (
    MANDATORY_MODULES,
    OPTIONAL_MODULES,
    coverage,
    select_threads,
    validate_cache_dir,
)


def _lookup(request):
    from llm.cache import peek_cached

    return peek_cached(request.system_prompt, request.user_prompt, request.temperature, request.model)


# ---------------------------------------------------------------------------
# Request-list level (fast)
# ---------------------------------------------------------------------------


def test_every_scenario_label_maps_to_a_thread():
    assert set(SCENARIO_LABELS) == set(THREAD_MAP)
    for title, label in SCENARIO_LABELS.items():
        assert label.startswith(title[:8])  # "Thread X" prefix preserved
        assert scenario_label(title) == label
    assert scenario_label("✍️ Pasted Email (abc)") == "✍️ Pasted Email (abc)"


def test_mandatory_requests_cached_for_all_threads():
    gaps = []
    for title, thread in THREAD_MAP.items():
        requests = overview_requests(thread) + [
            pic_request(thread), strategies_request(thread), *ablation_requests(thread),
        ]
        for r in requests:
            if _lookup(r) is None:
                gaps.append(f"{title}/{r.name}")
        if resolve_draft(thread, _lookup) is None:
            gaps.append(f"{title}/draft")
    assert not gaps, f"missing cache entries: {gaps}"


def test_optional_baseline_coverage_is_reported_not_required():
    hits = sum(1 for t in THREAD_MAP.values() if _lookup(baseline_request(t)) is not None)
    assert "baseline_gptoss" in OPTIONAL_MODULES
    assert "baseline_gptoss" not in MANDATORY_MODULES
    # Current state: 3 of 15 scenarios have the GPT-OSS reply precomputed.
    assert hits == 3


def test_coverage_tool_reports_complete_and_matches_module_list():
    result = coverage(select_threads(None))
    assert result["mandatory_complete"] is True
    assert set(result["totals"]) == set(ALL_MODULE_NAMES)
    assert result["totals"]["draft"]["missing"] == 0
    assert result["draft_tiers"]["pic_conditioned"]["hit"] + result["draft_tiers"]["signal_list_only"]["hit"] == 15


def test_coverage_tool_detects_gaps(monkeypatch):
    import warm_cache

    real = warm_cache._lookup
    monkeypatch.setattr(warm_cache, "_lookup", lambda r: None if r.name == "simulate" else real(r))
    result = coverage(select_threads("Thread A"))
    assert result["mandatory_complete"] is False
    assert result["totals"]["simulate"] == {"hit": 0, "missing": 1}


def test_select_threads_filters_by_fragment():
    assert len(select_threads(None)) == 15
    assert set(select_threads("Thread A,Thread B")) == {
        "Thread A: 师生推荐信", "Thread B: 实习跟进"
    }


def test_validate_cache_dir_finds_no_unusable_files():
    assert validate_cache_dir() == []


# ---------------------------------------------------------------------------
# App level — every scenario × every section, network mocked
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("label", list(SCENARIO_LABELS.values()))
def test_every_scenario_every_section_renders_from_cache(monkeypatch, mock_network, tmp_path, label):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("SEMANTICMAIL_RUNTIME", "public_demo")
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    app_path = os.path.join(os.path.dirname(__file__), "..", "app.py")
    at = AppTest.from_file(app_path, default_timeout=30).run()

    at.selectbox[0].set_value(label).run()
    for section in ("pic", "compare", "strategies", "overview", "ablation"):
        at.radio[0].set_value(section).run()
        assert not at.exception, f"{label}/{section}: {at.exception}"
        assert not any("Generate" in (b.label or "") for b in at.button), f"{label}/{section}: generate control shown"
        infos = " ".join((i.value or "") for i in at.info).lower()
        warnings = " ".join((w.value or "") for w in at.warning).lower()
        assert "not precomputed" not in infos, f"{label}/{section}: {infos!r}"
        assert "no ablation results" not in infos, f"{label}/{section}: {infos!r}"
        assert "not valid json" not in warnings and "no draft text" not in warnings and "no strategies" not in warnings, (
            f"{label}/{section}: {warnings!r}"
        )

    assert mock_network["deepseek"] == 0
    assert mock_network["openrouter"] == 0
