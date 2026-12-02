"""Shared pytest fixtures for SemanticMail runtime-guard tests."""

from __future__ import annotations

import json
import os
import sys
from typing import Any

import pytest

# Make sure email-agent/ is on sys.path so `import llm.cache` etc. work when
# pytest is invoked from the repo root or from inside email-agent/.
_AGENT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _AGENT_DIR not in sys.path:
    sys.path.insert(0, _AGENT_DIR)


@pytest.fixture(autouse=True)
def isolated_runtime_env(monkeypatch):
    """Force a clean SEMANTICMAIL_RUNTIME before each test."""
    monkeypatch.delenv("SEMANTICMAIL_RUNTIME", raising=False)
    yield


@pytest.fixture
def tmp_cache_dir(tmp_path, monkeypatch):
    """Redirect llm.cache.CACHE_DIR to a per-test tmp directory."""
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    import llm.cache as cache_mod
    monkeypatch.setattr(cache_mod, "CACHE_DIR", str(cache_dir))
    return cache_dir


@pytest.fixture
def mock_network(monkeypatch):
    """Patch the bound names `call_llm` and `call_baseline_llm` inside
    `llm.cache` — NOT the underlying `_client`. This keeps tests robust to
    changes in how the OpenAI client is constructed (e.g. after the
    DeepSeek key is revoked)."""
    calls = {"deepseek": 0, "openrouter": 0, "with_usage": 0}

    def fake_call_llm(system_prompt, user_prompt, temperature=0.3, model="deepseek-chat"):
        calls["deepseek"] += 1
        return '{"fake": "deepseek_response"}'

    def fake_call_baseline_llm(system_prompt, user_prompt, temperature=0.3):
        calls["openrouter"] += 1
        return "fake_baseline_response"

    def fake_call_with_usage(system_prompt, user_prompt, temperature=0.3, model="deepseek-chat"):
        calls["with_usage"] += 1
        return '{"fake": "with_usage"}', {
            "prompt_tokens": 10,
            "completion_tokens": 5,
            "total_tokens": 15,
        }

    import llm.cache as cache_mod
    monkeypatch.setattr(cache_mod, "call_llm", fake_call_llm)
    # cached_call_baseline_llm does `from llm.baseline_client import call_baseline_llm`
    # at call time, so patch the source module.
    import llm.baseline_client as baseline_mod
    monkeypatch.setattr(baseline_mod, "call_baseline_llm", fake_call_baseline_llm)
    # cached_call_llm_with_usage does `from llm.client import call_llm_with_usage`
    # at call time.
    import llm.client as client_mod
    monkeypatch.setattr(client_mod, "call_llm_with_usage", fake_call_with_usage)
    return calls


@pytest.fixture
def strict_network(monkeypatch):
    """Fail the test the moment any model client is reached. Used on the
    read-only paths (public_demo walk over every page) where a call must
    never happen at all — stricter than counting calls afterwards."""
    def _refuse(*_args, **_kwargs):
        raise AssertionError("model client was called on a read-only path")

    import llm.baseline_client as baseline_mod
    import llm.cache as cache_mod
    import llm.client as client_mod
    monkeypatch.setattr(cache_mod, "call_llm", _refuse)
    monkeypatch.setattr(baseline_mod, "call_baseline_llm", _refuse)
    monkeypatch.setattr(client_mod, "call_llm_with_usage", _refuse)


@pytest.fixture
def public_demo(monkeypatch):
    """The deployment's runtime: public_demo, no model keys in the environment."""
    monkeypatch.setenv("SEMANTICMAIL_RUNTIME", "public_demo")
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)


def find(at, kind: str, *, key=None, label=None):
    """First AppTest element of ``kind`` (``radio``, ``selectbox``, ``button``,
    ``text_input``, …) whose key or label matches."""
    for el in getattr(at, kind):
        if key is not None and el.key == key:
            return el
        if label is not None and el.label == label:
            return el
    raise AssertionError(f"no {kind} with key={key!r} label={label!r}: "
                         f"{[(e.key, getattr(e, 'label', None)) for e in getattr(at, kind)]}")


def click_nav(at, page: str) -> None:
    """Open a Reader page through its navigation button and rerun."""
    find(at, "button", key=f"reader_nav_{page}").click().run()


def click_methods_tab(at, tab: str) -> None:
    """Open a Data & methods sub-page through its button and rerun."""
    find(at, "button", key=f"reader_methods_tab_{tab}").click().run()


def open_email(at, pos: int) -> None:
    """Open email ``pos`` (1-based) of the case through its thread row and rerun."""
    find(at, "button", key=f"reader_email_row_{pos}").click().run()


def open_full_thread(at) -> None:
    """From the first-visit page (the default case in public_demo, before its
    full Casebook was opened) open the full Casebook through "View full thread"
    and rerun; a no-op on every other page, so a test can call it before
    reaching for the page navigation, the thread rows or the casebook's
    buttons."""
    button = next((b for b in at.button if b.key == "reader_first_full_thread"), None)
    if button is not None:
        button.click().run()


def block_for(at, key: str):
    """The innermost AppTest block whose direct children include the element
    with widget ``key``. A keyed ``st.container`` is not addressable by its key
    in the element tree, so a container is found through what it holds."""
    from streamlit.testing.v1.element_tree import Block

    found = None
    for node in at.main:  # depth-first: the last match is the innermost
        if isinstance(node, Block) and any(getattr(c, "key", None) == key for c in node.children.values()):
            found = node
    assert found is not None, f"no block directly containing key={key!r}"
    return found


def direct(block) -> list:
    """A block's direct children, in render order."""
    return [block.children[i] for i in sorted(block.children)]


def seed_cache(cache_dir, system_prompt: str, user_prompt: str, temperature: float,
               model: str, response: Any) -> None:
    """Write a fake cache entry that matches the given call signature."""
    import hashlib
    raw = f"{system_prompt}||{user_prompt}||{temperature}||{model}"
    key = hashlib.md5(raw.encode("utf-8")).hexdigest()
    path = cache_dir / f"{key}.json"
    path.write_text(json.dumps({"response": response}))
