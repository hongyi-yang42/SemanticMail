"""The two layouts (Reader / Classic): URL rules, shared reading position,
the Casebook's data-driven highlights, the Replies page's generation
conditions, and the Enron inbox's row → email mapping and integrity states.

Pure helpers are tested directly; the pages through AppTest with the real
cache and local snapshot and any model client forbidden (``strict_network``).
"""

from __future__ import annotations

import html
import os
import re
from datetime import date

import pytest
from streamlit.testing.v1.element_tree import Block

from data.threads import THREAD_MAP
from prompts.requests import resolve_draft
from tests.conftest import block_for, direct, find
from ui.components import cached_text
from ui.draft_tab import _draft_text, parse_draft_result
from ui.inbox_simulator import (
    DRAFT_AVAILABLE,
    DRAFT_MISSING,
    DRAFT_SKIPPED_SAFE,
    draft_state,
    load_inbox,
    mailbox_summary,
    resolve_triage,
)
from ui.reader import _participants, case_title
from ui.reader_casebook import (
    author_highlights,
    body_html,
    highlights_for,
    locate,
    parse_date,
    quoted_spans,
    reply_gap_days,
    same_subject,
)
from ui.reader_inbox import (
    MAX_ROWS,
    RISK_ANY,
    SORT_NEWEST,
    SORT_OLDEST,
    SORT_RISK,
    SORT_SUBJECT,
    build_rows,
    detail_states,
    display_date,
    filter_rows,
    row_label,
)
from ui.view_state import (
    CLASSIC,
    READER,
    READER_CASE,
    READER_DETAIL,
    READER_INBOX,
    READER_METHODS,
    READER_REPLIES,
    methods_tab_from_classic,
    parse_view,
    reader_page_from_classic,
)

THREAD_A = THREAD_MAP["Thread A: 师生推荐信"]
THREAD_O = THREAD_MAP["Thread O: 纯信息交换"]
LABEL_A = "Thread A · Recommendation Letter"
LABEL_O = "Thread O · Information Exchange"


def _app(monkeypatch, view=None, runtime="public_demo"):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("SEMANTICMAIL_RUNTIME", runtime)
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    at = AppTest.from_file(os.path.join(os.path.dirname(__file__), "..", "app.py"), default_timeout=30)
    if view is not None:
        at.query_params["view"] = view
    return at


def _plain(value: str) -> str:
    """Markdown/HTML stripped, so assertions can be written as plain text."""
    value = re.sub(r"<[^>]+>", "", str(value or ""))
    return value.replace("**", "").replace("&nbsp;", " ").replace("&middot;", "·")


def _text(at) -> str:
    parts = []
    for attr in ("markdown", "caption", "info", "warning", "error", "text", "header", "subheader", "metric"):
        for el in getattr(at, attr, []):
            parts.append(_plain(getattr(el, "value", "") or ""))
    for attr in ("expander", "button", "selectbox", "radio", "tabs"):
        for el in getattr(at, attr, []):
            parts.append(str(getattr(el, "label", "") or ""))
    return "\n".join(parts)


# ---------------------------------------------------------------------------
# URL rules
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "values, expected",
    [
        ([], READER),
        (["reader"], READER),
        (["classic"], CLASSIC),
        (["classic", "reader"], CLASSIC),  # first value wins
        (["bogus"], READER),
        ([""], READER),
        (["READER"], READER),
        ([None], READER),
    ],
)
def test_parse_view(values, expected):
    assert parse_view(values) == expected


@pytest.mark.parametrize(
    "mode, section, page",
    [
        ("scenario", "pic", READER_CASE),
        ("scenario", "compare", READER_REPLIES),
        ("scenario", "strategies", READER_DETAIL),
        ("scenario", "overview", READER_DETAIL),
        ("scenario", "ablation", READER_METHODS),
        ("inbox", "pic", READER_INBOX),
        ("data", "pic", READER_METHODS),
    ],
)
def test_reader_page_from_classic(mode, section, page):
    assert reader_page_from_classic(mode, section) == page


@pytest.mark.parametrize(
    "mode, section, tab",
    [
        ("scenario", "ablation", "conditions"),  # the Scenario Explorer's Ablation → Three prompting conditions
        ("data", "pic", "mailbox"),  # the Real Data Dashboard → Mailbox data (the section is irrelevant in that mode)
        ("data", "ablation", "mailbox"),
        ("inbox", "pic", None),
        ("scenario", "pic", None),
        ("scenario", "compare", None),
    ],
)
def test_methods_tab_from_classic(mode, section, tab):
    assert methods_tab_from_classic(mode, section) == tab


def test_data_and_methods_sub_pages_map_both_ways_from_what_is_open_now(monkeypatch, strict_network):
    """Reader "Mailbox data" ↔ Classic Real Data Dashboard; Reader "Three
    prompting conditions" ↔ Classic Scenario Explorer / Ablation. Each hop
    starts from the opposite state left in the other layout, so a mapping that
    remembered the other layout's last position instead of the current page
    would fail every assertion here."""
    at = _app(monkeypatch).run()
    find(at, "radio", key="reader_page").set_value("methods").run()
    find(at, "radio", key="reader_methods_tab").set_value("mailbox").run()
    assert "Mailbox data" in _text(at) and "Dataset Overview" in _text(at)

    # Mailbox data → the dashboard, although Classic was last on the Scenario Explorer (its default)
    find(at, "button", key="reader_view_switch").click().run()
    assert find(at, "radio", key="classic_mode").value == "data"
    assert "Dataset Overview" in _text(at)
    # Classic moves on to Ablation: back in the Reader it must be the conditions, not the mailbox tab left there
    find(at, "radio", key="classic_mode").set_value("scenario").run()
    find(at, "radio", key="classic_section").set_value("ablation").run()
    find(at, "button", key="classic_view_switch").click().run()
    assert find(at, "radio", key="reader_page").value == "methods"
    assert find(at, "radio", key="reader_methods_tab").value == "conditions"
    assert "Three prompting conditions" in _text(at)
    # …and that tab, carried back, lands on Ablation
    find(at, "button", key="reader_view_switch").click().run()
    assert find(at, "radio", key="classic_mode").value == "scenario"
    assert find(at, "radio", key="classic_section").value == "ablation"

    # Classic moves on to the dashboard: back in the Reader it must be the mailbox tab, not the conditions tab left there
    find(at, "radio", key="classic_mode").set_value("data").run()
    find(at, "button", key="classic_view_switch").click().run()
    assert find(at, "radio", key="reader_page").value == "methods"
    assert find(at, "radio", key="reader_methods_tab").value == "mailbox"
    assert "Mailbox data" in _text(at)
    # The reader picks the conditions while Classic still shows the dashboard: that is what must be carried back
    find(at, "radio", key="reader_methods_tab").set_value("conditions").run()
    find(at, "button", key="reader_view_switch").click().run()
    assert find(at, "radio", key="classic_mode").value == "scenario"
    assert find(at, "radio", key="classic_section").value == "ablation"
    # …and the dashboard → Mailbox data → dashboard, round and round
    find(at, "radio", key="classic_mode").set_value("data").run()
    find(at, "button", key="classic_view_switch").click().run()
    assert find(at, "radio", key="reader_methods_tab").value == "mailbox"
    find(at, "button", key="reader_view_switch").click().run()
    assert find(at, "radio", key="classic_mode").value == "data"


def test_default_layout_is_reader_and_classic_is_opt_in(monkeypatch, strict_network):
    at = _app(monkeypatch).run()
    assert find(at, "button", key="reader_view_switch").label == "Use classic view"
    assert find(at, "radio", key="reader_page").value == "case"

    at = _app(monkeypatch, view="classic").run()
    assert find(at, "button", key="classic_view_switch").label == "Use reader view"
    assert find(at, "radio", key="classic_section").value == "pic"

    for bogus in ("bogus", "", "READer "):
        at = _app(monkeypatch, view=bogus).run()
        assert find(at, "button", key="reader_view_switch").label == "Use classic view", bogus


def test_switch_buttons_change_only_the_view_parameter(monkeypatch, strict_network):
    at = _app(monkeypatch)
    at.query_params["foo"] = "bar"
    at.run()
    find(at, "button", key="reader_view_switch").click().run()
    assert dict(at.query_params.items())["foo"] == ["bar"]
    assert at.query_params["view"] == ["classic"]
    assert find(at, "button", key="classic_view_switch").label == "Use reader view"  # same run already renders Classic

    find(at, "button", key="classic_view_switch").click().run()
    assert dict(at.query_params.items())["foo"] == ["bar"]
    assert at.query_params["view"] == ["reader"]
    assert find(at, "button", key="reader_view_switch").label == "Use classic view"


def test_reading_position_travels_across_layouts(monkeypatch, strict_network):
    """Case O → Replies → Classic Reply Comparison → Reader, all on O; the
    Classic section chosen there is what the Reader comes back to."""
    at = _app(monkeypatch).run()
    find(at, "selectbox", key="reader_case").select(LABEL_O).run()
    find(at, "radio", key="reader_page").set_value("replies").run()
    assert "Replies to email 2" in _text(at)
    assert "Li Mei" in _text(at)

    find(at, "button", key="reader_view_switch").click().run()
    assert find(at, "selectbox", key="classic_scenario").value == LABEL_O
    assert find(at, "radio", key="classic_section").value == "compare"
    assert "Literal-only draft" in _text(at)

    find(at, "radio", key="classic_section").set_value("strategies").run()
    find(at, "button", key="classic_view_switch").click().run()
    assert find(at, "selectbox", key="reader_case").value == LABEL_O
    assert find(at, "radio", key="reader_page").value == "detail"
    assert "Reply strategies" in _text(at)

    find(at, "button", key="reader_view_switch").click().run()
    assert find(at, "radio", key="classic_section").value == "strategies"

    # Back to A in the Classic layout: the professor's letter is what PIC Analysis shows; the Reader follows.
    find(at, "selectbox", key="classic_scenario").select(LABEL_A).run()
    find(at, "radio", key="classic_section").set_value("pic").run()
    assert "Sure, happy to help!" in _text(at)
    find(at, "button", key="classic_view_switch").click().run()
    assert find(at, "selectbox", key="reader_case").value == LABEL_A
    assert find(at, "radio", key="reader_page").value == "case"
    assert find(at, "radio", key="reader_email").value == 4  # a new case opens on its last email
    text = _text(at)
    assert "I will review when I get a chance" in text and "Sure, happy to help!" in text


def test_email_position_travels_across_layouts(monkeypatch, strict_network):
    at = _app(monkeypatch).run()
    find(at, "radio", key="reader_email").set_value(2).run()
    assert "Sure, happy to help!" in _text(at) and "Hi Li Wei!" in _text(at)
    find(at, "button", key="reader_view_switch").click().run()
    find(at, "button", key="classic_view_switch").click().run()
    assert find(at, "radio", key="reader_email").value == 2


# ---------------------------------------------------------------------------
# Casebook — highlights are verbatim and data-driven
# ---------------------------------------------------------------------------


def test_quoted_spans_ignore_apostrophes_and_pair_quotes():
    text = "It's Zhang's ('Dear Prof. Zhang', 'I hope this email finds you well') and 'when I get a chance'."
    assert quoted_spans(text) == ["Dear Prof. Zhang", "I hope this email finds you well", "when I get a chance"]
    assert quoted_spans("no quotes here") == []
    assert quoted_spans(None) == []


def test_locate_is_verbatim_and_whitespace_tolerant():
    body = "Hi Li Wei!\n\nSure, happy to help!\nIt's great that you're applying"
    i = body.find("Sure, happy to help!")
    assert locate("Sure, happy to help!", body) == (i, i + len("Sure, happy to help!"))
    j = body.find("help!")
    assert locate("help!\nIt's great", body) == (j, j + len("help!\nIt's great"))
    assert locate("help! It's great", body) == (j, j + len("help! It's great"))  # line break tolerated
    assert locate("happy to help!!", body) is None
    assert locate("Sure, happy to help!", "") is None
    assert locate("", body) is None


def test_parse_date_and_reply_gap():
    assert parse_date("Jan 18, 2026") == date(2026, 1, 18)
    assert parse_date("Fri, 31 Aug 2001 16:51:25 -0700 (PDT)") == date(2001, 8, 31)
    assert parse_date("2001-10-10") == date(2001, 10, 10)
    assert parse_date("(unknown date)") is None
    assert parse_date(None) is None
    assert reply_gap_days(THREAD_A["messages"], 4) == 5  # Jan 13 → Jan 18
    assert reply_gap_days(THREAD_A["messages"], 3) == 7  # Jan 6 → Jan 13
    assert reply_gap_days(THREAD_A["messages"], 1) is None
    assert reply_gap_days(THREAD_A["messages"], 2) is None  # same day


def test_author_highlights_pair_before_and_after_wording():
    author = author_highlights(THREAD_A)
    # The greeting shift and the enthusiasm drop both land on email 4, with email 2 as the earlier wording
    texts_4 = [THREAD_A["messages"][3]["body"][s:e] for s, e, _ in author[4]]
    assert "Li Wei" in texts_4 and "I will review when I get a chance" in texts_4
    contrasts = {THREAD_A["messages"][3]["body"][s:e]: c["text"] for s, e, c in author[4]}
    assert contrasts["I will review when I get a chance"] == "Sure, happy to help!"
    assert contrasts["Li Wei"] == "Hi Li Wei"
    assert all(c["pos"] == 2 for _, _, c in author[4])
    assert author_highlights(THREAD_O) == {}  # a case without quoted signals gets no highlights


def test_highlights_for_email_4_of_thread_a():
    from llm.cache import peek_cached
    from prompts.requests import pic_request
    from ui.subtext_tab import align_by_email_index, parse_pic

    raw = peek_cached(pic_request(THREAD_A).system_prompt, pic_request(THREAD_A).user_prompt, 0.3)
    by_pos, _ = align_by_email_index(parse_pic(raw).get("per_email_analysis"), 4)
    msg = THREAD_A["messages"][3]
    hs = highlights_for(msg, 4, THREAD_A, by_pos[4], author_highlights(THREAD_A))
    by_text = {h.text: h for h in hs}
    body = msg["body"]
    assert all(body[h.start:h.end] == h.text for h in hs)  # every highlight is verbatim
    assert by_text["I will review when I get a chance"].sources == {"model", "author"}
    assert by_text["I will review when I get a chance"].contrast["text"] == "Sure, happy to help!"
    assert by_text["several deadlines"].sources == {"model"}
    assert by_text["I need to prioritize accordingly"].context  # the model sentence that quotes it
    assert "Li Wei" in by_text
    assert by_text["I will review when I get a chance"].primary and by_text["Li Wei"].primary
    assert not by_text["several deadlines"].primary and not by_text["I need to prioritize accordingly"].primary
    html = body_html(body, hs)
    assert '<mark class="sm-hl">I will review when I get a chance</mark>' in html  # the paired sentence: full mark
    assert '<mark class="sm-hl-soft">several deadlines</mark>' in html  # model-only quote: underline
    # no overlaps
    ordered = sorted(hs, key=lambda h: h.start)
    assert all(a.end <= b.start for a, b in zip(ordered, ordered[1:]))


def test_casebook_renders_from_cache_and_follows_the_email_strip(monkeypatch, strict_network):
    at = _app(monkeypatch).run()
    text = _text(at)
    assert "Request for Recommendation Letter" in text and "Jan 18, 2026" in text
    assert "Li Wei and Prof. Zhang · 4 messages · Power Asymmetry + Tone Cooling" in text
    assert "Email 4 of 4" in text
    assert "Replied 5 days after email 3" in text
    assert "Model interpretation" in text and "Scenario notes" in text
    assert "Open email 2" in text
    # the primary entry to the replies sits in the notes column, next to the email
    assert find(at, "button", key="reader_compare_replies_top").label == "Compare replies →"

    find(at, "button", key="reader_open_email_4_2").click().run()
    assert find(at, "radio", key="reader_email").value == 2
    text = _text(at)
    assert "Email 2 of 4" in text and "Jan 6, 2026" in text
    assert "Sure, happy to help!" in text
    assert "Earlier in this thread (1 of 4 emails)" in text

    # Thread O: no quotes to highlight, but the full email and its reading are there
    find(at, "selectbox", key="reader_case").select(LABEL_O).run()
    assert find(at, "radio", key="reader_email").value == 2
    text = _text(at)
    assert "vpn-staging.nextera-tech.com" in text and "Model interpretation" in text
    assert "Replied" not in text  # same-day exchange: no gap line
    assert not any(b.label.startswith("Open email") for b in at.button)


def test_compare_replies_button_opens_both_drafts_and_back(monkeypatch, strict_network):
    at = _app(monkeypatch).run()
    find(at, "button", key="reader_compare_replies_top").click().run()
    assert find(at, "radio", key="reader_page").value == "replies"
    text = _text(at)
    assert "Literal reading" in text and "Context-aware reading" in text
    assert "Generated together in one DeepSeek request using the thread and its PIC analysis." in text
    assert "Generation conditions · PIC-conditioned" in text  # behind "Generation details"
    assert "I have prepared a bullet-point summary" in text  # kept as written, for the reader to judge
    assert "Additional baseline — GPT-OSS 20B" in text
    find(at, "button", key="reader_back_to_case").click().run()
    assert find(at, "radio", key="reader_page").value == "case"


@pytest.mark.parametrize(
    "label, tier, baseline",
    [
        (LABEL_A, "PIC-conditioned", True),
        (LABEL_O, "PIC-conditioned", True),
        ("Thread B · Internship Follow-Up", "Signal-list only", False),
        ("Thread M · Strategic Silence", "PIC-conditioned", True),
        ("Thread N · Address-Form Shift", "Signal-list only", False),
    ],
)
def test_replies_state_the_generation_condition_actually_cached(monkeypatch, strict_network, label, tier, baseline):
    at = _app(monkeypatch).run()
    find(at, "selectbox", key="reader_case").select(label).run()
    find(at, "radio", key="reader_page").set_value("replies").run()
    text = _text(at)
    assert f"Generation conditions · {tier}" in text
    if tier == "PIC-conditioned":
        assert "Generated together in one DeepSeek request using the thread and its PIC analysis." in text
        assert "temperature 0.5" in text and "PIC analysis" in text
    else:
        assert "temperature 0.3" in text and "author-listed pragmatic signals" in text and "no PIC analysis" in text
    assert ("Additional baseline — GPT-OSS 20B" in text) is baseline
    assert ("No independent baseline is precomputed" in text) is not baseline
    assert "Literal reading" in text and "Context-aware reading" in text


_BODY_OPEN = '<div class="sm-email-body">'


def _draft_shown(block) -> tuple[list[str], str]:
    """The draft titles directly under ``block`` and the body that follows the
    first of them, as plain text."""
    nodes = direct(block)
    i = next(i for i, n in enumerate(nodes) if n.type == "markdown" and n.value.startswith("#### "))
    titles = [n.value[len("#### "):] for n in nodes if n.type == "markdown" and n.value.startswith("#### ")]
    body = nodes[i + 1].value
    assert body.startswith(_BODY_OPEN) and body.endswith("</div>"), body
    return titles, html.unescape(body[len(_BODY_OPEN):-len("</div>")])


def _titles(block) -> list[str]:
    return [n.value[len("#### "):] for n in block if n.type == "markdown" and n.value.startswith("#### ")]


def _override_sheets(at) -> list[str]:
    """The page-local <style> blocks of the "One at a time" override (the global
    sheet never carries its comment)."""
    return [m.value for m in at.markdown if "<style>" in m.value and '"One at a time" on a wide screen' in m.value]


def test_replies_narrow_switcher_shows_the_chosen_draft_under_its_title(monkeypatch, strict_network):
    """The screen width picks what shows (``ui/styles.py``); everything is
    rendered from one resolution, so AppTest sees all of it. The wide-screen
    layout choice sits alone in its block (a narrow screen hides it); the
    narrow block holds the switcher and only the chosen draft, under its own
    title; the wide block both drafts side by side. "One at a time" adds the
    override that shows the narrow block on a wide screen. The generation
    conditions are stated once."""
    resolved = resolve_draft(THREAD_A, cached_text)
    parsed = parse_draft_result(cached_text(resolved.request))
    bodies = [_draft_text(parsed["naive_draft"]), _draft_text(parsed["smart_draft"])]

    at = _app(monkeypatch).run()
    find(at, "radio", key="reader_page").set_value("replies").run()
    layout = find(at, "radio", key="reader_replies_layout")
    assert layout.options == ["Both drafts", "One at a time"] and layout.value == "both"
    assert [n.type for n in direct(block_for(at, "reader_replies_layout"))] == ["radio"]
    assert _override_sheets(at) == []
    pick = find(at, "radio", key="reader_replies_pick")
    assert pick.options == ["Literal reading", "Context-aware reading"]
    assert sum("Generated together in one DeepSeek request" in c.value for c in at.caption) == 1
    assert [e.label for e in at.expander if e.label == "Generation details"] == ["Generation details"]
    assert _draft_shown(block_for(at, "reader_replies_pick")) == (["Literal reading"], bodies[0])
    draft_columns = [col for col in at.columns if _titles(col)]
    assert [_titles(col) for col in draft_columns] == [["Literal reading"], ["Context-aware reading"]]

    find(at, "radio", key="reader_replies_pick").set_value(1).run()
    assert _draft_shown(block_for(at, "reader_replies_pick")) == (["Context-aware reading"], bodies[1])

    # "One at a time" on a wide screen: the override swaps the two blocks, the chosen draft is kept
    find(at, "radio", key="reader_replies_layout").set_value("one").run()
    (sheet,) = _override_sheets(at)
    assert "@media (min-width: 752px)" in sheet and ".st-key-sm-replies-wide" in sheet and ".st-key-sm-replies-narrow" in sheet
    assert ':has(.st-key-sm-replies-wide)' in sheet and "stVerticalBlockBorderWrapper" in sheet  # the box goes with the block (1.44's border wrapper, 1.56's layout wrapper), or it leaves a gap
    assert find(at, "radio", key="reader_replies_layout").value == "one"
    assert _draft_shown(block_for(at, "reader_replies_pick")) == (["Context-aware reading"], bodies[1])

    # both choices survive a layout round trip (session state, not URL parameters)
    find(at, "button", key="reader_view_switch").click().run()
    find(at, "button", key="classic_view_switch").click().run()
    assert find(at, "radio", key="reader_replies_layout").value == "one"
    assert find(at, "radio", key="reader_replies_pick").value == 1
    assert _draft_shown(block_for(at, "reader_replies_pick")) == (["Context-aware reading"], bodies[1])
    assert not {"replies_layout", "replies_pick"} & set(at.query_params.keys())

    find(at, "radio", key="reader_replies_layout").set_value("both").run()
    assert _override_sheets(at) == []


def test_casebook_thread_so_far_is_its_own_block_right_before_the_compare_button(monkeypatch, strict_network):
    """The narrow layout moves the thread-so-far below the Compare replies
    button with a CSS ``order`` on the block that holds it (``ui/styles.py``);
    the render order stays the one the desktop shows, and the history sits in
    a block of its own directly before the button."""
    at = _app(monkeypatch).run()
    notes = direct(block_for(at, "reader_compare_replies_top"))
    i = next(i for i, n in enumerate(notes) if getattr(n, "key", None) == "reader_compare_replies_top")
    assert notes[i].type == "button"
    holder = notes[i - 1]
    assert isinstance(holder, Block) and len(holder.children) == 1  # a container: "vertical" in Streamlit 1.44, "flex_container" in 1.56
    (expander,) = direct(holder)
    assert expander.type == "expander" and expander.label == "Earlier in this thread (3 of 4 emails)"
    before = notes[:i - 1]
    assert "Open email 2" in [b.label for b in before if b.type == "button"]  # the paired wording stays above
    assert not any(n.type == "expander" for n in before)


def test_detail_and_methods_pages(monkeypatch, strict_network):
    at = _app(monkeypatch).run()
    find(at, "radio", key="reader_page").set_value("detail").run()
    text = _text(at)
    assert "Thread overview" in text and "Reply strategies" in text and "At a glance" in text
    find(at, "button", key="reader_detail_back").click().run()
    assert find(at, "radio", key="reader_page").value == "case"

    find(at, "radio", key="reader_page").set_value("methods").run()
    assert find(at, "radio", key="reader_methods_tab").value == "conditions"
    assert "Three prompting conditions" in _text(at) and "A · Full PIC" in _text(at)
    find(at, "radio", key="reader_methods_tab").set_value("mailbox").run()
    text = _text(at)
    assert "Mailbox data" in text and "Dataset Overview" in text and "Contact Hall of Fame" in text
    find(at, "button", key="reader_methods_back").click().run()
    assert find(at, "radio", key="reader_page").value == "case"
    # Classic's Ablation and Dashboard land on the corresponding Reader page and back
    find(at, "button", key="reader_view_switch").click().run()
    find(at, "radio", key="classic_section").set_value("ablation").run()
    find(at, "button", key="classic_view_switch").click().run()
    assert find(at, "radio", key="reader_page").value == "methods"
    find(at, "button", key="reader_view_switch").click().run()
    assert find(at, "radio", key="classic_section").value == "ablation"
    find(at, "radio", key="classic_mode").set_value("data").run()
    find(at, "button", key="classic_view_switch").click().run()
    assert find(at, "radio", key="reader_page").value == "methods"
    find(at, "button", key="reader_view_switch").click().run()
    assert find(at, "radio", key="classic_mode").value == "data"


# ---------------------------------------------------------------------------
# Enron inbox — mapping and integrity states
# ---------------------------------------------------------------------------


def _rows(n=6):
    emails = [
        {"message_id": f"<m{i}>", "subject": s, "date_iso": d, "from": f"Person {i} <p{i}@x>", "body": "b"}
        for i, (s, d) in enumerate(
            [("Negative CTC Issues", "2001-10-10T15:32:03+00:00"), ("RE: Negative CTC Issues", "2001-10-10T18:20:26+00:00"),
             ("SCE Negative CTC Complaint", "2001-10-17T19:26:50+00:00"), ("SCE Negative CTC Claim", "2001-10-17T20:30:59+00:00"),
             ("Other", "2001-09-01T00:00:00+00:00"), ("Zebra", "2001-09-02T00:00:00+00:00")]
        )
    ]
    triage_map = {i: {"risk_level": r} for i, r in enumerate(["warning", "caution", "safe", "caution", "safe", "critical"])}
    sim_cache = {str(i): {"triage": triage_map[i]} for i in range(n) if i != 2}  # email 2 has no simulator entry
    return emails, triage_map, sim_cache


def test_build_rows_uses_the_triage_fallback_and_carries_the_original_index():
    emails, triage_map, sim_cache = _rows()
    rows = build_rows(emails, triage_map, sim_cache)
    assert [r["_idx"] for r in rows] == list(range(6))
    assert rows[2]["Risk"] == "safe"  # from triage_results, no simulator entry
    assert rows[2]["Email"] == "#2" and rows[2]["From"] == "Person 2"
    assert rows[5]["_message_id"] == "<m5>"


def test_filter_rows_search_risk_and_sort():
    emails, triage_map, sim_cache = _rows()
    rows = build_rows(emails, triage_map, sim_cache)
    assert [r["_idx"] for r in filter_rows(rows, "negative ctc", RISK_ANY, SORT_NEWEST)] == [3, 2, 1, 0]
    assert [r["_idx"] for r in filter_rows(rows, "Negative CTC", RISK_ANY, SORT_OLDEST)] == [0, 1, 2, 3]
    assert [r["_idx"] for r in filter_rows(rows, "Negative CTC", RISK_ANY, SORT_SUBJECT)] == [0, 1, 3, 2]  # Claim < Complaint
    assert [r["_idx"] for r in filter_rows(rows, "Negative CTC", RISK_ANY, SORT_RISK)] == [0, 1, 3, 2]
    assert [r["_idx"] for r in filter_rows(rows, "Negative CTC", "safe", SORT_NEWEST)] == [2]
    assert filter_rows(rows, "zzz", RISK_ANY, SORT_NEWEST) == []
    assert [r["_idx"] for r in filter_rows(rows, "", RISK_ANY, SORT_SUBJECT)] == [0, 4, 1, 3, 2, 5]


def test_row_label_names_the_open_email_and_its_original_index():
    row = {"Subject": "SCE Negative CTC Claim", "From": "Williams, Robert C.", "Risk": "caution", "Email": "#397"}
    assert row_label(row, "2001-10-17T20:30:59+00:00", False) == (
        "SCE Negative CTC Claim  ·  Williams, Robert C.  ·  17 Oct 2001  ·  caution  ·  #397"
    )
    assert row_label(row, "2001-10-17T20:30:59+00:00", True).startswith("▶ ")
    assert display_date("not a date") == "not a date"
    assert display_date("") == ""
    assert MAX_ROWS == 60


def test_case_header_uses_the_thread_subject_as_title():
    assert case_title(THREAD_A, "Thread A · Recommendation Letter") == "Request for Recommendation Letter"
    assert case_title({"messages": [{"subject": ""}]}, "label") == "label"
    assert case_title(None, "label") == "label"
    assert _participants(THREAD_A["messages"]) == "Li Wei and Prof. Zhang"
    assert _participants([{"from": "A <a@x>"}, {"from": "B <b@x>"}, {"from": "C <c@x>"}, {"from": "A <a@x>"}]) == "A, B and C"
    assert _participants([]) == ""
    assert same_subject("Re: Request for Recommendation Letter", "Request for Recommendation Letter")
    assert same_subject("FW: Fwd: x", "x")
    assert not same_subject("VPN server address?", "Other")
    assert not same_subject("", "")


def test_detail_states_distinguish_available_skipped_and_missing():
    triage_safe = {"risk_level": "safe"}
    triage_warn = {"risk_level": "warning"}
    pic = {"per_email_analysis": [{"email_index": 1}]}
    assert detail_states({"pic": pic, "cold_draft": {"draft_text": "x"}, "recalled": []}, triage_warn) == {
        "pic": "available", "drafts": DRAFT_AVAILABLE, "memory": "empty",
    }
    assert detail_states({"pic": pic}, triage_safe)["drafts"] == DRAFT_SKIPPED_SAFE
    assert detail_states({"pic": pic}, triage_warn)["drafts"] == DRAFT_MISSING
    assert detail_states({"pic": pic}, triage_warn)["memory"] == "missing"  # no "recalled" key at all
    assert detail_states(None, triage_safe) == {"pic": "missing", "drafts": DRAFT_SKIPPED_SAFE, "memory": "missing"}
    assert draft_state({"cold_draft": {"draft_text": "x"}}, triage_safe)[0] == DRAFT_AVAILABLE  # a safe email that has drafts shows them


def test_real_snapshot_negative_ctc_and_triage_only_record():
    emails, triage_map, sim_cache = load_inbox()
    rows = build_rows(emails, triage_map, sim_cache)
    hits = filter_rows(rows, "Negative CTC", RISK_ANY, SORT_NEWEST)
    assert [(r["_idx"], r["Subject"], r["From"], r["Risk"]) for r in hits] == [
        (397, "SCE Negative CTC Claim", "Williams, Robert C.", "caution"),
        (395, "SCE Negative CTC Complaint", "Cooley, Jan", "safe"),
        (335, "RE: Negative CTC Issues", "Steffes, James D.", "caution"),
        (331, "Negative CTC Issues", "Williams, Robert C.", "warning"),
    ]
    # Two of them against the raw records
    assert emails[331]["message_id"] == "<21065297.1075851655777.JavaMail.evans@thyme>"
    assert "retroactive determination" in emails[331]["body"]
    assert resolve_triage(sim_cache.get("331"), triage_map, 331)["open_asks"][0].startswith("How to fight")
    assert emails[395]["message_id"] == "<1545936.1075851658385.JavaMail.evans@thyme>"
    assert resolve_triage(sim_cache.get("395"), triage_map, 395)["risk_level"] == "safe"
    # #365 has a triage result but no simulator entry: the same record feeds the header and the triage tab
    assert "365" not in sim_cache
    assert resolve_triage(None, triage_map, 365) == triage_map[365]
    states = detail_states(None, resolve_triage(None, triage_map, 365))
    assert states == {"pic": "missing", "drafts": DRAFT_SKIPPED_SAFE, "memory": "missing"}
    # Every index resolves to one triage record for both the list dots and the detail
    for i in range(len(emails)):
        assert resolve_triage(sim_cache.get(str(i)), triage_map, i) in (sim_cache.get(str(i), {}).get("triage"), triage_map.get(i))
    summary = mailbox_summary(emails)
    assert summary == {"count": len(emails), "first": "2001-08-31", "last": "2001-10-22"}


def test_reader_inbox_search_select_and_layout_round_trip(monkeypatch, strict_network):
    at = _app(monkeypatch).run()
    find(at, "radio", key="reader_page").set_value("inbox").run()
    assert "401 emails, 31 Aug 2001 to 22 Oct 2001" in _text(at)
    assert "Email #400" in _text(at)  # newest by default
    assert "Showing the first 60 of 401" in _text(at)  # the unfiltered list is capped, a search is not

    find(at, "text_input", key="reader_inbox_q").set_value("Negative CTC").run()
    assert "4 of 401 emails matching" in _text(at)
    rows = {b.key: b.label for b in at.button if (b.key or "").startswith("reader_inbox_row_")}
    assert sorted(rows) == [f"reader_inbox_row_{i}" for i in (331, 335, 395, 397)]
    assert rows["reader_inbox_row_397"].endswith("#397") and rows["reader_inbox_row_331"].endswith("#331")
    assert "Opened before this search" in _text(at)  # #400 is not among the four rows: stated, not silently swapped
    assert not any(b.label.startswith("▶") for b in at.button)  # and no row pretends to be the open one

    # A row is opened by its button; the marker then follows that email through a re-sort.
    find(at, "button", key="reader_inbox_row_335").click().run()
    assert "Email #335" in _text(at)
    assert find(at, "button", key="reader_inbox_row_335").label.startswith("▶ ")
    find(at, "selectbox", key="reader_inbox_sort").set_value("oldest").run()
    assert "Email #335" in _text(at)
    assert find(at, "button", key="reader_inbox_row_335").label.startswith("▶ ")  # same email, new position
    assert not find(at, "button", key="reader_inbox_row_331").label.startswith("▶ ")
    find(at, "button", key="reader_inbox_row_331").click().run()
    assert "Email #331" in _text(at) and "Triage: warning" in _text(at)

    find(at, "selectbox", key="reader_inbox_sort").set_value("subject").run()
    find(at, "text_input", key="reader_inbox_q").set_value("zzz").run()
    assert "No email in the snapshot matches this search." in _text(at)
    find(at, "button", key="reader_inbox_clear").click().run()
    assert "401 of 401 emails" in _text(at)
    assert find(at, "text_input", key="reader_inbox_q").value == ""

    # The selection is shared with the Classic replay: #331 pulls the window back and says so.
    at.session_state["nav_inbox_idx"] = 331
    find(at, "button", key="reader_inbox_classic").click().run()
    assert find(at, "radio", key="classic_mode").value == "inbox"
    assert "moved back to show email #331" in _text(at)
    assert any(b.label.startswith("▶") and "Negative CTC Issues" in b.label for b in at.button)
    assert at.session_state.filtered_state["inbox_cursor"] == 331
    find(at, "button", key="classic_view_switch").click().run()
    assert find(at, "radio", key="reader_page").value == "inbox"
    assert "Email #331" in _text(at)
    assert "Triage: warning" in _text(at)


def test_reader_inbox_shows_triage_only_record_from_fallback(monkeypatch, strict_network):
    at = _app(monkeypatch)
    at.session_state["nav_inbox_idx"] = 365
    at.run()
    find(at, "radio", key="reader_page").set_value("inbox").run()
    text = _text(at)
    assert "Email #365" in text
    assert "Triage: safe" in text and "Deep analysis: not in the precomputed results" in text
    assert "none — triaged safe, no reply drafted by rule" in text
    assert "information_sharing" in text  # from triage_results.json, the only record for #365
    # and the same record drives the Classic reader header and its triage tab
    find(at, "button", key="reader_view_switch").click().run()
    assert "RE: CA question on PX Credit" in _text(at)
    assert "information_sharing" in _text(at)


def test_classic_inbox_still_replays_and_restores_its_window(monkeypatch, strict_network):
    at = _app(monkeypatch, view="classic").run()
    find(at, "radio", key="classic_mode").set_value("inbox").run()
    assert any(b.label.startswith("Receive Next Email") for b in at.button)
    assert not any("Review My Draft" in (b.label or "") for b in at.button)  # critique stays local_dev-only
    assert at.session_state.filtered_state["inbox_cursor"] == 381

    find(at, "button", label="Receive Next Email (20 shown)").click().run()
    assert at.session_state.filtered_state["inbox_cursor"] == 380
    assert at.session_state.filtered_state["nav_inbox_idx"] == 380
    assert find(at, "button", key="email_380").label.startswith("▶")

    # An email selected in the Reader that lies before the window: the window moves back, and can be restored.
    at = _app(monkeypatch, view="classic")
    at.session_state["nav_inbox_idx"] = 331
    at.run()
    find(at, "radio", key="classic_mode").set_value("inbox").run()
    assert at.session_state.filtered_state["inbox_cursor"] == 331
    assert "moved back to show email #331" in _text(at)
    assert any(b.label.startswith("▶") for b in at.button)
    find(at, "button", key="restore_replay_position").click().run()
    assert at.session_state.filtered_state["inbox_cursor"] == 381
    assert at.session_state.filtered_state["nav_inbox_idx"] == 400
    assert not any(b.label.startswith("▶") and "Negative CTC Issues" in b.label for b in at.button)


# ---------------------------------------------------------------------------
# local_dev paste mode — the original flow, available from both layouts
# ---------------------------------------------------------------------------

RAW_EMAIL = (
    "From: Dana <dana@example.com>\nTo: Li Wei <liwei@example.com>\n"
    "Subject: Quick favour\nDate: Tue, 3 Feb 2026 09:00:00 +0000\n\n"
    "Hi Li Wei,\n\nCould you send me the slides when you get a moment? No rush.\n\nDana"
)


def test_paste_option_in_local_dev_keeps_the_text_across_layouts(monkeypatch, tmp_cache_dir, mock_network):
    """With an empty cache in local_dev, the pasted email renders in the Reader
    (with a generate control, nothing fired), and the same text is still there
    after a round trip through the Classic layout."""
    at = _app(monkeypatch, runtime="local_dev").run()
    assert "Paste your own email…" in find(at, "selectbox", key="reader_case").options

    find(at, "selectbox", key="reader_case").select("Paste your own email…").run()
    assert "Paste an email above" in _text(at)
    find(at, "text_area", key="reader_paste_input").set_value(RAW_EMAIL).run()
    text = _text(at)
    assert "Pasted email" in text and "Could you send me the slides" in text and "Dana" in text
    assert any("Run PIC analysis" in (b.label or "") for b in at.button)
    assert mock_network["deepseek"] == 0

    find(at, "button", key="reader_view_switch").click().run()
    assert find(at, "selectbox", key="classic_scenario").value == "Paste your own email…"
    assert find(at, "text_area", key="classic_paste_input").value == RAW_EMAIL
    find(at, "button", key="classic_view_switch").click().run()
    assert find(at, "text_area", key="reader_paste_input").value == RAW_EMAIL
    assert "Could you send me the slides" in _text(at)
    assert "pasted" not in " ".join(at.query_params.keys())  # personal input never reaches the URL
    assert mock_network["deepseek"] == 0
