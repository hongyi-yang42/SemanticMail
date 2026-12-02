"""Runtime-guard tests for the SemanticMail cost-containment layer.

Mocks at the ``call_llm`` / ``call_baseline_llm`` function boundary — not at
the OpenAI ``_client`` singleton — so tests stay robust to changes in client
construction (e.g. after the DeepSeek key is revoked and ``_client`` would be
built with ``api_key=None``).
"""

from __future__ import annotations

import json
import os
import re

import pytest

from llm.cache import (
    RUNTIME_CLI_WARMER,
    RUNTIME_LOCAL_DEV,
    RUNTIME_PUBLIC_DEMO,
    LiveCallBlockedError,
    _cache_key,
    _cache_path,
    cached_call_baseline_llm,
    cached_call_llm,
    peek_cached,
)
from tests.conftest import click_nav, find, open_full_thread

SYS = "sys"
USR = "usr"


# ---------------------------------------------------------------------------
# Unit-level: cache hit / miss authorization
# ---------------------------------------------------------------------------


def test_cache_hit_never_calls_network(tmp_cache_dir, mock_network, monkeypatch):
    """Cache hit path must never reach the network, regardless of runtime."""
    monkeypatch.setenv("SEMANTICMAIL_RUNTIME", RUNTIME_PUBLIC_DEMO)
    from tests.conftest import seed_cache
    seed_cache(tmp_cache_dir, SYS, USR, 0.3, "deepseek-chat", '{"cached": true}')

    result = cached_call_llm(SYS, USR)
    assert json.loads(result) == {"cached": True}
    assert mock_network["deepseek"] == 0


def test_public_demo_blocks_on_miss(tmp_cache_dir, mock_network, monkeypatch):
    """public_demo mode must refuse cache misses without touching the network."""
    monkeypatch.setenv("SEMANTICMAIL_RUNTIME", RUNTIME_PUBLIC_DEMO)
    with pytest.raises(LiveCallBlockedError):
        cached_call_llm(SYS, USR)
    assert mock_network["deepseek"] == 0


def test_unset_runtime_blocks(tmp_cache_dir, mock_network, monkeypatch):
    """Fail closed: an unset SEMANTICMAIL_RUNTIME behaves like public_demo."""
    monkeypatch.delenv("SEMANTICMAIL_RUNTIME", raising=False)
    with pytest.raises(LiveCallBlockedError):
        cached_call_llm(SYS, USR)
    assert mock_network["deepseek"] == 0


def test_unknown_runtime_blocks(tmp_cache_dir, mock_network, monkeypatch):
    """Fail closed: an unknown SEMANTICMAIL_RUNTIME value blocks live calls."""
    monkeypatch.setenv("SEMANTICMAIL_RUNTIME", "production_but_misspelled")
    with pytest.raises(LiveCallBlockedError):
        cached_call_llm(SYS, USR)
    assert mock_network["deepseek"] == 0


def test_local_dev_calls_network_once(tmp_cache_dir, mock_network, monkeypatch):
    """local_dev allows a live call on miss; second call hits the cache."""
    monkeypatch.setenv("SEMANTICMAIL_RUNTIME", RUNTIME_LOCAL_DEV)

    first = cached_call_llm(SYS, USR)
    second = cached_call_llm(SYS, USR)

    assert first == second  # deterministic mock output
    assert mock_network["deepseek"] == 1  # only the miss fired


def test_cli_warmer_calls_network(tmp_cache_dir, mock_network, monkeypatch):
    """cli_warmer allows live calls with no rate-limit attempt."""
    monkeypatch.setenv("SEMANTICMAIL_RUNTIME", RUNTIME_CLI_WARMER)
    result = cached_call_llm(SYS, USR)
    assert json.loads(result) == {"fake": "deepseek_response"}
    assert mock_network["deepseek"] == 1


def test_baseline_blocked_in_public_demo(tmp_cache_dir, mock_network, monkeypatch):
    """Baseline client goes through the same guard."""
    monkeypatch.setenv("SEMANTICMAIL_RUNTIME", RUNTIME_PUBLIC_DEMO)
    with pytest.raises(LiveCallBlockedError):
        cached_call_baseline_llm(SYS, USR)
    assert mock_network["openrouter"] == 0


# ---------------------------------------------------------------------------
# Unit-level: read-only lookup and malformed cache files
# ---------------------------------------------------------------------------


def test_peek_cached_is_read_only(tmp_cache_dir, mock_network, monkeypatch):
    """peek_cached returns a hit and returns None on a miss — never raising,
    never writing, never touching the network, in every runtime mode."""
    from tests.conftest import seed_cache
    seed_cache(tmp_cache_dir, SYS, USR, 0.3, "deepseek-chat", '{"cached": true}')
    for mode in (RUNTIME_PUBLIC_DEMO, RUNTIME_LOCAL_DEV, RUNTIME_CLI_WARMER, ""):
        monkeypatch.setenv("SEMANTICMAIL_RUNTIME", mode)
        assert peek_cached(SYS, USR) == '{"cached": true}'
        assert peek_cached(SYS, "other", 0.3, "deepseek-chat") is None
    assert mock_network["deepseek"] == 0
    assert sorted(p.name for p in tmp_cache_dir.iterdir()) == [
        f"{_cache_key(SYS, USR, 0.3, 'deepseek-chat')}.json"
    ]


@pytest.mark.parametrize(
    "payload",
    [
        "{not json",
        json.dumps({"no_response_key": 1}),
        json.dumps({"response": ""}),
        json.dumps({"response": "   "}),
        json.dumps({"response": 42}),
        "[1, 2, 3]",
    ],
)
def test_malformed_cache_file_is_a_miss(tmp_cache_dir, mock_network, monkeypatch, payload):
    """A cache file that is unreadable as a response never surfaces as a
    result: peek_cached returns None and cached_call_llm treats it as a miss
    (blocked in public_demo, regenerated in local_dev)."""
    path = _cache_path(_cache_key(SYS, USR, 0.3, "deepseek-chat"))
    with open(path, "w", encoding="utf-8") as f:
        f.write(payload)

    assert peek_cached(SYS, USR) is None

    monkeypatch.setenv("SEMANTICMAIL_RUNTIME", RUNTIME_PUBLIC_DEMO)
    with pytest.raises(LiveCallBlockedError):
        cached_call_llm(SYS, USR)
    assert mock_network["deepseek"] == 0

    monkeypatch.setenv("SEMANTICMAIL_RUNTIME", RUNTIME_LOCAL_DEV)
    assert cached_call_llm(SYS, USR) == '{"fake": "deepseek_response"}'
    assert mock_network["deepseek"] == 1
    assert peek_cached(SYS, USR) == '{"fake": "deepseek_response"}'  # file was repaired


# ---------------------------------------------------------------------------
# Unit-level: rate limit (per-session runaway)
# ---------------------------------------------------------------------------


def test_rate_limit_blocks_after_cap(tmp_cache_dir, mock_network, monkeypatch):
    """When the per-session counter is at or above the cap, RateLimitError
    fires and the network is never touched.

    Loads a tiny AppTest fixture script that pre-loads the session counter
    to the cap and then attempts a live call. The fixture app is a sibling
    file so that AppTest's script context is fully bootstrapped."""
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("SEMANTICMAIL_RUNTIME", RUNTIME_LOCAL_DEV)
    fixture = os.path.join(os.path.dirname(__file__), "_rate_limit_app.py")
    at = AppTest.from_file(fixture, default_timeout=30).run()

    rendered = " ".join((t.value or "") for t in at.text)
    assert "BLOCKED" in rendered, f"Expected BLOCKED in output, got: {rendered!r}"
    assert mock_network["deepseek"] == 0


# ---------------------------------------------------------------------------
# App-level: layout dispatch and Scenario Explorer sections (via AppTest)
# ---------------------------------------------------------------------------


def _make_app_test(monkeypatch, runtime: str, view: str | None = None):
    """Helper: build an AppTest for app.py with the given runtime mode and
    (optionally) the ``view`` query parameter of the shared links."""
    from streamlit.testing.v1 import AppTest
    monkeypatch.setenv("SEMANTICMAIL_RUNTIME", runtime)
    app_path = os.path.join(os.path.dirname(__file__), "..", "app.py")
    at = AppTest.from_file(app_path, default_timeout=30)
    if view is not None:
        at.query_params["view"] = view
    return at


def _all_text(at) -> str:
    """Everything visible as plain text (markdown emphasis and HTML tags
    stripped), for presence/absence checks."""
    parts = []
    for attr in ("markdown", "caption", "info", "warning", "error", "success", "text", "header", "subheader", "metric"):
        for el in getattr(at, attr, []):
            parts.append(re.sub(r"<[^>]+>", "", str(getattr(el, "value", "") or "")).replace("**", ""))
    for attr in ("expander", "button", "selectbox", "radio", "text_input", "tabs"):
        for el in getattr(at, attr, []):
            parts.append(str(getattr(el, "label", "") or ""))
    return "\n".join(parts)


def _no_generate(at) -> None:
    assert not any("Generate" in (b.label or "") or "Run PIC" in (b.label or "") for b in at.button), [
        b.label for b in at.button
    ]


def test_app_default_load_is_reader_casebook_from_real_cache(monkeypatch, mock_network):
    """Default load is the Reader layout (Scenario A, its last email) rendered
    from the real cache, with zero LLM calls in public_demo — the deployed
    demo's landing page, opening into the full Casebook via View full thread."""
    at = _make_app_test(monkeypatch, RUNTIME_PUBLIC_DEMO).run()

    assert at.session_state["nav_reader_page"] == "case"
    assert at.session_state["nav_email"] == 0  # the case's last email (0 = last)
    assert find(at, "button", key="reader_view_switch").label == "Use classic view"
    assert not any(k == "classic_section" for k in (r.key for r in at.radio))  # only one layout renders
    assert not any(k.startswith("reader_nav_") is False and k.startswith("classic_") for k in (b.key or "" for b in at.button))

    open_full_thread(at)
    text = _all_text(at)
    assert "Original email · 4 of 4" in text
    assert "Model interpretation" in text
    assert "I will review when I get a chance" in text
    assert "Sure, happy to help!" in text
    assert "5 days" in text
    assert "Request for Recommendation Letter" in text and "Jan 18, 2026" in text
    assert "not precomputed" not in text.lower()
    _no_generate(at)

    assert mock_network["deepseek"] == 0
    assert mock_network["openrouter"] == 0


def test_classic_load_is_pic_from_real_cache(monkeypatch, mock_network):
    """``?view=classic`` lands on the Scenario Explorer's PIC Analysis for the
    first scenario, from cache, zero calls."""
    at = _make_app_test(monkeypatch, RUNTIME_PUBLIC_DEMO, view="classic").run()

    assert find(at, "radio", key="classic_section").value == "pic"
    assert find(at, "radio", key="classic_mode").value == "scenario"
    assert find(at, "button", key="classic_view_switch").label == "Use reader view"

    text = _all_text(at)
    assert "PIC Analysis" in text
    assert "Analysis · Email 1" in text and "Analysis · Email 4" in text
    assert "Scenario notes" in text
    assert "not precomputed" not in text.lower()
    _no_generate(at)

    assert mock_network["deepseek"] == 0
    assert mock_network["openrouter"] == 0


def test_public_demo_sections_render_from_cache_without_generate(monkeypatch, mock_network):
    """Switching to Reply Strategies and Reply Comparison in public_demo
    renders the cached result directly — no Generate button, zero calls."""
    at = _make_app_test(monkeypatch, RUNTIME_PUBLIC_DEMO, view="classic").run()

    find(at, "radio", key="classic_section").set_value("strategies").run()
    _no_generate(at)
    assert "At a glance" in _all_text(at)
    assert "Direct" in _all_text(at) and "Diplomatic" in _all_text(at)

    find(at, "radio", key="classic_section").set_value("compare").run()
    _no_generate(at)
    text = _all_text(at)
    assert "Literal-only draft" in text and "Pragmatics-aware draft" in text
    assert "Generation conditions" in text
    assert "Additional baseline" in text  # Thread A has the GPT-OSS reply cached

    assert mock_network["deepseek"] == 0
    assert mock_network["openrouter"] == 0


def test_local_dev_offers_generate_only_on_cache_miss(tmp_cache_dir, mock_network, monkeypatch):
    """With an empty cache, local_dev shows a generate control for the
    sections that need one, and nothing fires until it is clicked."""
    at = _make_app_test(monkeypatch, RUNTIME_LOCAL_DEV, view="classic").run()
    find(at, "radio", key="classic_section").set_value("strategies").run()
    labels = [b.label or "" for b in at.button]
    assert any("Generate reply strategies" in lab for lab in labels), labels
    assert mock_network["deepseek"] == 0

    find(at, "radio", key="classic_section").set_value("compare").run()
    labels = [b.label or "" for b in at.button]
    assert any("Generate comparison" in lab for lab in labels), labels
    assert mock_network["deepseek"] == 0
    assert mock_network["openrouter"] == 0

    # The Reader's Casebook offers the same PIC generation through the same helper.
    at = _make_app_test(monkeypatch, RUNTIME_LOCAL_DEV).run()
    labels = [b.label or "" for b in at.button]
    assert any("Run PIC analysis" in lab for lab in labels), labels
    assert mock_network["deepseek"] == 0


def test_public_demo_cache_miss_states_not_precomputed(tmp_cache_dir, mock_network, monkeypatch):
    """With an empty cache, public_demo states the result is not precomputed
    and never shows a generate control."""
    at = _make_app_test(monkeypatch, RUNTIME_PUBLIC_DEMO, view="classic").run()
    for value in ("pic", "compare", "strategies", "overview", "ablation"):
        find(at, "radio", key="classic_section").set_value(value).run()
        _no_generate(at)
        assert "precomputed" in _all_text(at).lower(), value
    assert mock_network["deepseek"] == 0
    assert mock_network["openrouter"] == 0

    # Same in the Reader: the email still shows, the reading is stated as absent.
    at = _make_app_test(monkeypatch, RUNTIME_PUBLIC_DEMO).run()
    open_full_thread(at)
    for value in ("case", "replies", "detail", "methods"):
        click_nav(at, value)
        _no_generate(at)
        text = _all_text(at).lower()
        assert "precomputed" in text, value
    click_nav(at, "case")
    text = _all_text(at)
    assert "I will review when I get a chance" in text  # the email itself needs no cache
    assert mock_network["deepseek"] == 0
    assert mock_network["openrouter"] == 0


def test_paste_mode_hidden_in_public_demo(monkeypatch, mock_network):
    """Paste-your-own is a local_dev-only option, in both layouts."""
    at = _make_app_test(monkeypatch, RUNTIME_PUBLIC_DEMO).run()
    options = list(find(at, "selectbox", key="reader_case").options)
    assert not any("Paste" in o for o in options)
    assert len(options) == 15
    assert all(o.startswith("Thread ") for o in options)  # English labels

    at = _make_app_test(monkeypatch, RUNTIME_PUBLIC_DEMO, view="classic").run()
    assert not any("Paste" in o for o in find(at, "selectbox", key="classic_scenario").options)
