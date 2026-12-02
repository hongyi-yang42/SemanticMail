"""The two layouts (Reader / Classic): URL rules, shared reading position,
the Casebook's data-driven highlights, the Replies page's generation
conditions, and the Enron inbox's row → email mapping and integrity states.

Pure helpers are tested directly; the pages through AppTest with the real
cache and local snapshot and any model client forbidden (``strict_network``).
"""

from __future__ import annotations

import html
import itertools
import os
import re
from datetime import date

import pytest
from streamlit.testing.v1.element_tree import Block

from data.threads import THREAD_MAP
from prompts.requests import resolve_draft
from tests.conftest import (
    block_for,
    click_methods_tab,
    click_nav,
    direct,
    find,
    open_email,
    open_full_thread,
)
from ui.ablation_tab import CONDITION_LABELS, observation_sentence
from ui.components import NOT_PRECOMPUTED, cached_text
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
    gap_label,
    header_notes,
    highlights_for,
    is_multi_subject,
    locate,
    parse_date,
    quoted_spans,
    relation_text,
    reply_gap_days,
    same_subject,
    strip_subject_prefix,
    timing_lines,
)
from ui.reader_first_visit import (
    EARLIER_TEXT,
    HOW_LABEL,
    MARK_TEXT,
    SOURCE_LINE,
    SOURCE_LINE_NARROW,
    Story,
    first_visit_story,
    story_html,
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
from ui.reader_replies import (
    VERIFIED_NOTES,
    draft_html,
    first_sentence,
    verified_claims,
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
THREAD_M = THREAD_MAP["Thread M: 战略性沉默"]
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
    """Markdown/HTML stripped and entities decoded, so assertions can be
    written as plain text."""
    value = re.sub(r"<[^>]+>", "", str(value or ""))
    return html.unescape(value).replace("\xa0", " ").replace("**", "").replace("&nbsp;", " ").replace("&middot;", "·")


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
    open_full_thread(at)
    click_nav(at, "methods")
    assert "Choose case" in [b.label for b in at.selectbox]  # the conditions are about the case
    click_methods_tab(at, "mailbox")
    assert "Mailbox data" in _text(at) and "How much of the mailbox needs a careful reply?" in _text(at)
    assert "Choose case" not in [b.label for b in at.selectbox]  # the mailbox is the whole snapshot: no case header

    # Mailbox data → the dashboard, although Classic was last on the Scenario Explorer (its default)
    find(at, "button", key="reader_view_switch").click().run()
    assert find(at, "radio", key="classic_mode").value == "data"
    assert "Dataset Overview" in _text(at)  # Classic keeps its own dashboard
    # Classic moves on to Ablation: back in the Reader it must be the conditions, not the mailbox tab left there
    find(at, "radio", key="classic_mode").set_value("scenario").run()
    find(at, "radio", key="classic_section").set_value("ablation").run()
    find(at, "button", key="classic_view_switch").click().run()
    assert at.session_state["nav_reader_page"] == "methods"
    assert at.session_state["nav_methods_tab"] == "conditions"
    assert "Three prompting conditions" in _text(at)
    # …and that tab, carried back, lands on Ablation
    find(at, "button", key="reader_view_switch").click().run()
    assert find(at, "radio", key="classic_mode").value == "scenario"
    assert find(at, "radio", key="classic_section").value == "ablation"

    # Classic moves on to the dashboard: back in the Reader it must be the mailbox tab, not the conditions tab left there
    find(at, "radio", key="classic_mode").set_value("data").run()
    find(at, "button", key="classic_view_switch").click().run()
    assert at.session_state["nav_reader_page"] == "methods"
    assert at.session_state["nav_methods_tab"] == "mailbox"
    assert "Mailbox data" in _text(at)
    # The reader picks the conditions while Classic still shows the dashboard: that is what must be carried back
    click_methods_tab(at, "conditions")
    find(at, "button", key="reader_view_switch").click().run()
    assert find(at, "radio", key="classic_mode").value == "scenario"
    assert find(at, "radio", key="classic_section").value == "ablation"
    # …and the dashboard → Mailbox data → dashboard, round and round
    find(at, "radio", key="classic_mode").set_value("data").run()
    find(at, "button", key="classic_view_switch").click().run()
    assert at.session_state["nav_methods_tab"] == "mailbox"
    find(at, "button", key="reader_view_switch").click().run()
    assert find(at, "radio", key="classic_mode").value == "data"


def test_default_layout_is_reader_and_classic_is_opt_in(monkeypatch, strict_network):
    at = _app(monkeypatch).run()
    assert find(at, "button", key="reader_view_switch").label == "Use classic view"
    assert at.session_state["nav_reader_page"] == "case"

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
    click_nav(at, "replies")
    assert "Replies to email 2" in _text(at)
    assert "Li Mei" in _text(at)

    find(at, "button", key="reader_view_switch").click().run()
    assert find(at, "selectbox", key="classic_scenario").value == LABEL_O
    assert find(at, "radio", key="classic_section").value == "compare"
    assert "Literal-only draft" in _text(at)

    find(at, "radio", key="classic_section").set_value("strategies").run()
    find(at, "button", key="classic_view_switch").click().run()
    assert find(at, "selectbox", key="reader_case").value == LABEL_O
    assert at.session_state["nav_reader_page"] == "detail"
    assert "Reply strategies" in _text(at)

    find(at, "button", key="reader_view_switch").click().run()
    assert find(at, "radio", key="classic_section").value == "strategies"

    # Back to A in the Classic layout: the professor's letter is what PIC Analysis shows; the Reader follows.
    find(at, "selectbox", key="classic_scenario").select(LABEL_A).run()
    find(at, "radio", key="classic_section").set_value("pic").run()
    assert "Sure, happy to help!" in _text(at)
    find(at, "button", key="classic_view_switch").click().run()
    assert find(at, "selectbox", key="reader_case").value == LABEL_A
    assert at.session_state["nav_reader_page"] == "case"
    assert at.session_state["nav_email"] == 0  # a new case opens on its last email (0 = last)
    open_full_thread(at)
    text = _text(at)
    assert "Original email · 4 of 4" in text
    assert "I will review when I get a chance" in text and "Sure, happy to help!" in text


def test_email_position_travels_across_layouts(monkeypatch, strict_network):
    at = _app(monkeypatch).run()
    open_full_thread(at)
    open_email(at, 2)
    assert "Sure, happy to help!" in _text(at) and "Hi Li Wei!" in _text(at)
    find(at, "button", key="reader_view_switch").click().run()
    find(at, "button", key="classic_view_switch").click().run()
    assert at.session_state["nav_email"] == 2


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
    assert all(a.end <= b.start for a, b in itertools.pairwise(ordered))


def test_casebook_renders_from_cache_and_follows_the_thread_rows(monkeypatch, strict_network):
    at = _app(monkeypatch).run()
    open_full_thread(at)
    text = _text(at)
    assert "Request for Recommendation Letter" in text and "Jan 18, 2026" in text
    assert "Li Wei and Prof. Zhang · 4 messages · Power Asymmetry + Tone Cooling" in text
    assert "Original email · 4 of 4" in text
    assert "Replied 5 days after email 3" in text
    assert "Model interpretation" in text and "Author notes" in text and "Scenario notes" not in text
    assert "Open email 2" in text
    # the thread is a list of rows, the open one marked; the subject is the page title, so the
    # rows carry the opening line instead
    rows = {b.key: b.label for b in at.button if (b.key or "").startswith("reader_email_row_")}
    assert sorted(rows) == [f"reader_email_row_{p}" for p in (1, 2, 3, 4)]
    assert rows["reader_email_row_4"].startswith("▶ 4 · Jan 18, 2026 · Prof. Zhang")
    assert not rows["reader_email_row_3"].startswith("▶")
    assert "Hi Li Wei!" in rows["reader_email_row_2"]
    # the timing lines are computed from the dates: same day for the first reply, 5 days for the follow-up
    timing = [b.label for b in at.button if (b.key or "").startswith("reader_timing_")]
    assert any("0 days** to first reply" in t and "#1 Jan 6, 2026" in t for t in timing)
    assert any("follow-up #3 answered in **5 days**" in t for t in timing)
    # the primary entry to the replies sits in the notes column, next to the email
    assert find(at, "button", key="reader_compare_replies_top").label == "Compare replies →"

    find(at, "button", key="reader_open_email_4_2").click().run()
    assert at.session_state["nav_email"] == 2
    text = _text(at)
    assert "Original email · 2 of 4" in text and "Jan 6, 2026" in text
    assert "Sure, happy to help!" in text
    assert find(at, "button", key="reader_email_row_2").label.startswith("▶ ")
    assert "the same day as email 1 (0 days)" in text

    # Thread O: no quotes to highlight, but the full email and its reading are there
    find(at, "selectbox", key="reader_case").select(LABEL_O).run()
    assert at.session_state["nav_email"] == 0  # a new case opens on its last email
    text = _text(at)
    assert "Original email · 2 of 2" in text
    assert "vpn-staging.nextera-tech.com" in text and "Model interpretation" in text
    assert "the same day as email 1 (0 days)" in text  # a same-day exchange says so; 0 days is shown, not dropped
    assert not any(b.label.startswith("Open email") for b in at.button)
    assert not any((b.key or "").startswith("reader_timing_") and "follow-up" in b.label for b in at.button)


def test_compare_replies_button_opens_both_drafts_and_back(monkeypatch, strict_network):
    at = _app(monkeypatch).run()
    open_full_thread(at)
    find(at, "button", key="reader_compare_replies_top").click().run()
    assert at.session_state["nav_reader_page"] == "replies"
    text = _text(at)
    assert "Literal reading" in text and "Context-aware reading" in text
    assert "Generated together in one DeepSeek request using the thread and its PIC analysis." in text
    assert "Generation conditions · PIC-conditioned" in text  # behind "Generation details"
    assert "I have prepared a bullet-point summary" in text  # kept as written, for the reader to judge
    assert "Baseline from another model — GPT-OSS 20B" in text
    find(at, "button", key="reader_back_to_case").click().run()
    assert at.session_state["nav_reader_page"] == "case"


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
    open_full_thread(at)
    click_nav(at, "replies")
    text = _text(at)
    assert f"Generation conditions · {tier}" in text
    if tier == "PIC-conditioned":
        assert "Generated together in one DeepSeek request using the thread and its PIC analysis." in text
        assert "temperature 0.5" in text and "PIC analysis" in text
    else:
        assert "temperature 0.3" in text and "author-listed pragmatic signals" in text and "no PIC analysis" in text
    assert ("Baseline from another model — GPT-OSS 20B" in text) is baseline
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
    # a verified claim is marked in the draft (verbatim span); the text is compared without the marks
    plain = re.sub(r"</?mark[^>]*>", "", body)
    return titles, html.unescape(plain[len(_BODY_OPEN):-len("</div>")])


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
    open_full_thread(at)
    click_nav(at, "replies")
    layout = find(at, "radio", key="reader_replies_layout")
    assert layout.options == ["Both drafts", "One at a time"] and layout.value == "both"
    assert [n.type for n in direct(block_for(at, "reader_replies_layout"))] == ["radio"]
    assert _override_sheets(at) == []
    pick = find(at, "radio", key="reader_replies_pick")
    assert pick.options == ["Literal reading", "Context-aware reading"]
    assert sum("Generated together in one DeepSeek request" in c.value for c in at.caption) == 1
    assert [e.label for e in at.expander if e.label == "Generation details"] == ["Generation details"]
    assert _draft_shown(block_for(at, "reader_replies_pick")) == (["Literal reading"], bodies[0])
    draft_columns = [col for col in at.columns if any(t in ("Literal reading", "Context-aware reading") for t in _titles(col))]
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


def test_casebook_notes_evidence_then_button_then_thread_list(monkeypatch, strict_network):
    """In the notes column the evidence comes first — the paired wording, how
    this email stands to the one before it, the timing lines — then the way
    in to the replies, then the thread list (the email switcher). The render
    order is the narrow-screen order, so no CSS ``order`` is involved."""
    at = _app(monkeypatch).run()
    open_full_thread(at)
    notes = direct(block_for(at, "reader_compare_replies_top"))
    i = next(i for i, n in enumerate(notes) if getattr(n, "key", None) == "reader_compare_replies_top")
    assert notes[i].type == "button"
    holder = notes[i - 1]
    assert isinstance(holder, Block)  # the timing rows sit in a container of their own, right before the button
    assert {c.key for c in holder.children.values()} == {"reader_timing_1_2", "reader_timing_3_4"}
    before = notes[:i - 1]
    assert "Open email 2" in [b.label for b in before if b.type == "button"]  # the paired wording stays above
    assert not any(n.type == "expander" for n in before)
    after = notes[i + 1:]
    assert any(isinstance(n, Block) and any(getattr(c, "key", None) == "reader_email_row_1" for c in n.children.values()) for n in after)
    assert at.session_state["nav_email"] == 0


def test_multi_subject_case_is_titled_by_its_label_and_times_from_the_dates(monkeypatch, strict_network):
    """Thread M carries two subjects. The page is titled by the scenario label,
    the open email's subject sits above the email, and email 3 — a new request
    sent a day after the travel approval — is never shown as a reply to email
    2. The timing lines are the ones the source dates give: 1 day for the
    travel request, 8 days from the hiring request to its first reply, 2 days
    from the reminder to that reply."""
    label_m = "Thread M · Strategic Silence"
    at = _app(monkeypatch).run()
    find(at, "selectbox", key="reader_case").select(label_m).run()
    assert any(m.value == f"### {label_m}" for m in at.markdown)  # the label is the title, not an eyebrow
    assert not any(c.value == label_m for c in at.caption)
    text = _text(at)
    assert "Ren Xia and Prof. Liang · 5 messages · Response Delay as Power Play" in text
    assert "Original email · 5 of 5" in text
    assert "#### Re: RA hiring — additional research assistant for summer project" in text  # the subject, above the email
    assert find(at, "button", key="reader_compare_replies_top").label == "Compare replies →"

    open_email(at, 3)
    text = _text(at)
    assert "Original email · 3 of 5" in text and "#### RA hiring — additional research assistant for summer project" in text
    assert "New subject · sent 1 day after email 2, which it does not answer" in text
    assert "Replied 1 day after email 2" not in text
    assert find(at, "button", key="reader_compare_replies_top").label == "Compare replies to email 5 →"  # the drafts answer the last email
    timing = [b.label for b in at.button if (b.key or "").startswith("reader_timing_")]
    assert any("Conference travel budget — ACM SIGCHI 2026" in t and "**1 day** to first reply" in t and "#1 Mar 16, 2026 → #2 Mar 17, 2026" in t for t in timing)
    assert any("RA hiring" in t and "**8 days** to first reply" in t and "#3 Mar 18, 2026 → #5 Mar 26, 2026" in t for t in timing)
    assert any("RA hiring" in t and "follow-up #4 answered in **2 days**" in t and "#4 Mar 24, 2026 → #5 Mar 26, 2026" in t for t in timing)
    rows = {b.key: b.label for b in at.button if (b.key or "").startswith("reader_email_row_")}
    assert "Conference travel budget" in rows["reader_email_row_1"] and "RA hiring" in rows["reader_email_row_3"]  # the two subjects are told apart
    # a timing line opens the email the wait started from
    find(at, "button", key="reader_timing_3_5").click().run()
    assert at.session_state["nav_email"] == 3


def test_header_shows_cc_and_what_changed_in_the_audience(monkeypatch, strict_network):
    """Thread G: email 3 puts the manager on CC, email 4 is sent by him with the
    original sender on CC. The header shows the CC lines and, derived from the
    two headers alone, what changed since the previous email."""
    label_g = "Thread G · CC Escalation"
    at = _app(monkeypatch).run()
    find(at, "selectbox", key="reader_case").select(label_g).run()
    open_email(at, 2)
    header = next(m.value for m in at.markdown if 'class="sm-email-meta"' in m.value)
    assert "CC" not in header  # email 2 has no CC
    open_email(at, 3)
    header = next(m.value for m in at.markdown if 'class="sm-email-meta"' in m.value)
    assert '<span class="sm-email-meta-key">CC</span> Ma Director' in header
    assert "added since email 2" in header
    open_email(at, 4)
    header = next(m.value for m in at.markdown if 'class="sm-email-meta"' in m.value)
    assert 'From</span> Ma Director' in header and "was CC on email 3" in header
    assert 'CC</span> Zhang Wei' in header and "sent email 3" in header
    assert "Replied the same day as email 3 (0 days)" in _text(at)
    # the full addresses are there on demand, in the popover
    assert any("madir@nextera-tech.com" in t.value for t in at.text)


def _ext(risk=None, signals=None, tones=()):
    """One condition's extracted fields in the shape ``_extract`` returns; all
    ``None`` is what a condition with no cached result looks like."""
    return {"risk": risk, "signals": signals, "composition": None, "tones": list(tones), "key_observation": None, "per_email": []}


def test_observation_sentence_counts_each_metric_only_among_conditions_that_returned_it():
    """A and C loaded, B missing: the tone sentence names the two conditions
    that returned one (never "all"), the signal counts carry the condition
    names, and a response without a per-email list is named apart while a
    real 0 stays a 0."""
    labels = CONDITION_LABELS
    sentence = observation_sentence(
        {"subtext": _ext("warning", 2, ["warm", "cool"]), "ablation_B_generic": _ext(), "ablation_C_no_analysis": _ext("caution", 4, ["warm", "cool"])},
        labels,
    )
    assert sentence == (
        "The same tone sequence from A · Full PIC and C · No framing; different overall risk (A · Full PIC WARNING, "
        "C · No framing CAUTION); signal counts A · Full PIC 2 / C · No framing 4 (Gricean violations + indirect speech acts)."
    )
    assert not re.search(r"\ball\b", sentence.lower())  # never "all conditions" while one is missing
    # B loaded but with no per-email list: named apart, not counted; A's real 0 is a count
    sentence = observation_sentence(
        {"subtext": _ext("warning", 0, ["warm"]), "ablation_B_generic": _ext("warning", None), "ablation_C_no_analysis": _ext("caution", 4, ["warm"])},
        labels,
    )
    assert "signal counts A · Full PIC 0 / C · No framing 4; no per-email list from B · Generic" in sentence
    assert "The same tone sequence from A · Full PIC and C · No framing" in sentence
    # Everything loaded: counts in condition order, a real 0 kept
    sentence = observation_sentence(
        {"subtext": _ext("warning", 0, ["warm"]), "ablation_B_generic": _ext("warning", 9, ["warm"]), "ablation_C_no_analysis": _ext("caution", 5, ["warm"])},
        labels,
    )
    assert "All three conditions return the same tone sequence" in sentence
    assert "signal counts 0 / 9 / 5 in condition order" in sentence


def test_observation_sentence_does_not_call_a_single_tone_sequence_agreement():
    labels = CONDITION_LABELS
    sentence = observation_sentence(
        {"subtext": _ext("warning", 2, ["warm", "cool"]), "ablation_B_generic": _ext("warning", 0), "ablation_C_no_analysis": _ext("caution", 4)},
        labels,
    )
    assert sentence.startswith("Only A · Full PIC returns a tone sequence (warm → cool);")
    assert "same tone sequence" not in sentence
    assert "different overall risk (A · Full PIC WARNING, B · Generic WARNING, C · No framing CAUTION)" in sentence
    # no condition returned a tone sequence: nothing is said about tones
    sentence = observation_sentence({"subtext": _ext("warning", 2), "ablation_B_generic": _ext("warning", 9), "ablation_C_no_analysis": _ext("caution", 5)}, labels)
    assert "tone" not in sentence.lower() and sentence.startswith("Different overall risk")
    assert observation_sentence({"subtext": _ext(), "ablation_B_generic": _ext(), "ablation_C_no_analysis": _ext()}, labels) == ""


def test_conditions_page_with_the_middle_condition_missing(monkeypatch, strict_network):
    """A and C cached, B not: the sentence and the table say so cell by cell
    and never read B as a zero or as agreement."""
    import ui.ablation_tab as ablation
    from prompts.requests import ablation_requests

    real = ablation.cached_text
    b_request = ablation_requests(THREAD_A)[0]

    def without_b(request):
        return None if request.name == b_request.name else real(request)

    monkeypatch.setattr(ablation, "cached_text", without_b)
    at = _app(monkeypatch).run()
    open_full_thread(at)
    click_nav(at, "methods")
    text = _text(at)
    assert "signal counts A · Full PIC 5 / C · No framing 5" in text
    assert "The same tone sequence from A · Full PIC and C · No framing" in text
    assert "in condition order" not in text
    table = next(m.value for m in at.markdown if '<table class="sm-compare">' in m.value)
    assert table.count("Not precomputed</span>") == 4  # one per metric row, in B's column only
    assert '<th>Pragmatic signals</th><td class="" data-label="A · Full PIC"><strong>5</strong>' in table
    assert '<td class="sm-cell-missing" data-label="B · Generic"><span class="sm-missing">Not precomputed</span></td>' in table
    assert 'data-label="C · No framing"><strong>5</strong>' in table


def test_page_navigation_marks_the_open_page_in_its_label(monkeypatch, strict_network):
    """Streamlit 1.44 buttons take no aria-current; the open page's button
    carries the text marker instead, exactly one at a time, and it moves with
    a keyboard press as with a click (both go through the same callback)."""
    at = _app(monkeypatch).run()
    open_full_thread(at)
    nav = {b.key: b.label for b in at.button if (b.key or "").startswith("reader_nav_")}
    assert nav["reader_nav_case"] == "Casebook · current"
    assert [k for k, v in nav.items() if v.endswith("· current")] == ["reader_nav_case"]
    assert nav["reader_nav_replies"] == "Replies"  # the others carry nothing
    click_nav(at, "replies")
    nav = {b.key: b.label for b in at.button if (b.key or "").startswith("reader_nav_")}
    assert nav["reader_nav_replies"] == "Replies · current" and nav["reader_nav_case"] == "Casebook"
    assert sum(v.endswith("· current") for v in nav.values()) == 1
    click_nav(at, "methods")
    nav = {b.key: b.label for b in at.button if (b.key or "").startswith("reader_nav_")}
    assert nav["reader_nav_methods"] == "Data & methods · current"


def test_detail_and_methods_pages(monkeypatch, strict_network):
    at = _app(monkeypatch).run()
    open_full_thread(at)
    click_nav(at, "detail")
    text = _text(at)
    assert "Thread detail" in text and "Reply strategies" in text and "At a glance" in text
    assert "Deadlines the emails mention" in text and "February 15, 2026 — Write recommendation letter" in text and "as written in email 3" in text
    assert "Thread overview" not in text
    find(at, "button", key="reader_detail_back").click().run()
    assert at.session_state["nav_reader_page"] == "case"

    click_nav(at, "detail")
    find(at, "button", key="reader_detail_compare").click().run()
    assert at.session_state["nav_reader_page"] == "replies"

    click_nav(at, "methods")
    assert at.session_state["nav_methods_tab"] == "conditions"
    text = _text(at)
    assert "Three prompting conditions" in text and "A · Full PIC" in text
    assert '<table class="sm-compare">' in "".join(m.value for m in at.markdown)
    click_methods_tab(at, "mailbox")
    text = _text(at)
    assert "Mailbox data" in text and "Most frequent contacts" in text and "How much of the mailbox needs a careful reply?" in text
    assert "Dataset Overview" not in text and "Contact Hall of Fame" not in text
    assert "401 emails" in text and "310 of 401" in text  # computed from the artifacts, denominators shown
    assert not any(b.key in ("reader_methods_back", "reader_methods_replies", "reader_methods_detail") for b in at.button)
    click_methods_tab(at, "conditions")
    find(at, "button", key="reader_methods_back").click().run()
    assert at.session_state["nav_reader_page"] == "case"
    # Classic's Ablation and Dashboard land on the corresponding Reader page and back
    find(at, "button", key="reader_view_switch").click().run()
    find(at, "radio", key="classic_section").set_value("ablation").run()
    find(at, "button", key="classic_view_switch").click().run()
    assert at.session_state["nav_reader_page"] == "methods"
    find(at, "button", key="reader_view_switch").click().run()
    assert find(at, "radio", key="classic_section").value == "ablation"
    find(at, "radio", key="classic_mode").set_value("data").run()
    find(at, "button", key="classic_view_switch").click().run()
    assert at.session_state["nav_reader_page"] == "methods"
    find(at, "button", key="reader_view_switch").click().run()
    assert find(at, "radio", key="classic_mode").value == "data"


def test_replies_name_their_target_and_return_to_the_reading_position(monkeypatch, strict_network):
    """A reader on email 3 of Thread M is told the drafts answer email 5. The
    Replies page names that email (number, subject, sender) and quotes a line
    of it; "View email 5" opens email 5; "Back to the email" returns to the
    email the reader was on before entering the page — also when the page was
    entered straight from the navigation."""
    at = _app(monkeypatch).run()
    find(at, "selectbox", key="reader_case").select("Thread M · Strategic Silence").run()
    open_email(at, 3)
    find(at, "button", key="reader_compare_replies_top").click().run()
    assert at.session_state["nav_reader_page"] == "replies"
    text = _text(at)
    assert "Replies to email 5 · RA hiring — additional research assistant for summer project" in text
    assert "Prof. Liang → Ren Xia · Mar 26, 2026" in text
    assert "“Let's discuss when the semester starts.”" in text  # a line of the original, verbatim
    assert "Let's discuss when the semester starts." in THREAD_M["messages"][4]["body"]
    assert find(at, "button", key="reader_view_target").label == "View email 5"
    find(at, "button", key="reader_back_to_case").click().run()
    assert at.session_state["nav_reader_page"] == "case" and at.session_state["nav_email"] == 3
    assert "Original email · 3 of 5" in _text(at)

    click_nav(at, "replies")  # straight from the navigation, still on email 3
    find(at, "button", key="reader_back_to_case").click().run()
    assert at.session_state["nav_email"] == 3

    click_nav(at, "replies")
    find(at, "button", key="reader_view_target").click().run()
    assert at.session_state["nav_reader_page"] == "case" and at.session_state["nav_email"] == 5
    assert "Original email · 5 of 5" in _text(at)
    assert first_sentence(THREAD_M["messages"][4]["body"]) == "Let's discuss when the semester starts."
    assert first_sentence("Short.\n\n" + "x" * 30) == "x" * 30  # no sentence end: the line, cut


def test_verified_notes_follow_the_draft_text_and_cite_the_emails():
    """The verified notes exist for the cases checked by hand (M, A), attach to
    the context-aware draft only, and are offered only while the claim is
    still verbatim in the cached draft — a regenerated draft never carries a
    note about wording it no longer has. What a note cites is in the emails;
    what it flags is not."""
    resolved = resolve_draft(THREAD_M, cached_text)
    parsed = parse_draft_result(cached_text(resolved.request))
    smart, naive = _draft_text(parsed["smart_draft"]), _draft_text(parsed["naive_draft"])
    claims = verified_claims(THREAD_M, "smart_draft", smart)
    assert [c["quote"] for c in claims] == [
        "I have prepared a detailed budget justification and a timeline",
        "a decision will be made by early April",
    ]
    assert verified_claims(THREAD_M, "naive_draft", naive) == []
    assert verified_claims(THREAD_O, "smart_draft", smart) == []  # not a checked case
    assert verified_claims(THREAD_M, "smart_draft", "Some other draft entirely.") == []
    bodies = " ".join(m["body"] for m in THREAD_M["messages"])
    assert "Happy to prepare a formal budget justification if needed." in bodies  # cited: an offer to prepare, not a prepared one
    assert "Let's discuss when the semester starts." in bodies
    assert "early April" not in bodies and "timeline" not in bodies  # flagged: new in the draft
    assert set(VERIFIED_NOTES) == {"Thread M: 战略性沉默", "Thread A: 师生推荐信"}
    marked = draft_html(smart, claims)
    assert marked.count('<mark class="sm-hl">') == 2
    assert "<mark class=\"sm-hl\">I have prepared a detailed budget justification and a timeline</mark>" in marked
    assert draft_html(naive, []) == html.escape(naive)


def test_replies_show_the_verified_note_beside_the_context_aware_draft(monkeypatch, strict_network):
    at = _app(monkeypatch).run()
    open_full_thread(at)
    click_nav(at, "replies")
    text = _text(at)
    assert "Verified note · checked against emails 1–4 of this case" in text
    assert "Email 3 lists the key points inside the email itself" in text
    smart_cols = [col for col in at.columns if "Context-aware reading" in _titles(col)]
    naive_cols = [col for col in at.columns if "Literal reading" in _titles(col)]
    assert smart_cols and any("Verified note" in m.value for col in smart_cols for m in col.markdown)
    assert naive_cols and not any("Verified note" in m.value for col in naive_cols for m in col.markdown)
    assert any("<mark class=\"sm-hl\">I have prepared a bullet-point summary" in m.value for m in at.markdown)
    find(at, "selectbox", key="reader_case").select("Thread B · Internship Follow-Up").run()  # not a checked case
    assert "Verified note" not in _text(at)


def test_true_negative_case_shows_safe_and_still_the_model_reading(monkeypatch, strict_network):
    """Thread O is the routine exchange written as a control: the stored
    analysis rates both emails SAFE yet still reads the closing offer as
    friendly. The page shows that as a model reading of a low-risk email,
    distinct from a missing result (which says so in other words); one case
    is not turned into a rate."""
    at = _app(monkeypatch).run()
    find(at, "selectbox", key="reader_case").select(LABEL_O).run()
    text = _text(at)
    assert "Risk SAFE" in text and "Tone Warm" in text
    assert "Li Mei is cooperative and willing to help." in text
    assert "Signals in the wording" not in text  # no violation, no indirect act: nothing to list
    assert "Author notes" in text and "True Negative" in text
    assert NOT_PRECOMPUTED not in text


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


def test_row_label_leads_with_the_subject_and_ends_with_the_original_index():
    row = {"Subject": "SCE Negative CTC Claim", "From": "Williams, Robert C.", "Risk": "caution", "Email": "#397"}
    assert row_label(row, "2001-10-17T20:30:59+00:00", False) == (
        "**SCE Negative CTC Claim** · Williams, Robert C. · 17 Oct 2001 · caution · #397"
    )
    marked = row_label({"Subject": "Re: x *y*", "From": "A", "Risk": "safe", "Email": "#1"}, "2001-10-10", True)
    assert marked.startswith("▶ ") and "**Re: x \\*y\\***" in marked and marked.endswith("#1")  # email text never formats the row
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
    # which subject titles the page, and which emails are one conversation
    assert strip_subject_prefix("FW: Re: Conference budget") == "Conference budget"
    assert case_title(THREAD_M, "Thread M · Strategic Silence") == "Thread M · Strategic Silence"  # two subjects: the label
    assert case_title({"messages": [{"subject": "Re: only replies here"}, {"subject": "Re: only replies here"}]}, "label") == "only replies here"
    assert is_multi_subject(THREAD_M) and not is_multi_subject(THREAD_A)
    assert not is_multi_subject({"messages": [{"subject": ""}]})  # a missing subject is no second conversation
    assert not is_multi_subject(None)


def test_timing_lines_and_header_notes_come_from_the_source_only():
    """Thread M's dates: 1 day for the travel request, 8 days from the hiring
    request to its first reply, 2 days from the reminder to that reply. A
    missing date is unknown (never 0); a same-day reply is 0; a subject
    nobody answered is one line saying so. The header notes compare two
    headers and nothing else."""
    gaps = timing_lines(THREAD_M["messages"])
    assert [(g.start, g.end, g.days, g.end_kind) for g in gaps] == [(1, 2, 1, "first reply"), (3, 5, 8, "first reply"), (4, 5, 2, "reply")]
    assert gaps[1].subject == "RA hiring — additional research assistant for summer project"  # the subject as written
    assert "#3 Mar 18, 2026 → #5 Mar 26, 2026" in gap_label(gaps[1]) and "**8 days** to first reply" in gap_label(gaps[1])
    unknown = timing_lines([{"subject": "s", "from": "A <a@x>", "date": ""}, {"subject": "Re: s", "from": "B <b@x>", "date": "Mar 2, 2026"}])
    assert unknown[0].days is None and "unknown" in gap_label(unknown[0])
    same_day = timing_lines(THREAD_O["messages"])
    assert same_day[0].days == 0
    unanswered = timing_lines([{"subject": "s", "from": "A <a@x>", "date": "Mar 1, 2026"}, {"subject": "Re: s", "from": "A <a@x>", "date": "Mar 3, 2026"}])
    assert [(g.end, g.end_kind) for g in unanswered] == [(None, "none")] and "no reply" in gap_label(unanswered[0])

    g = THREAD_MAP["Thread G: 抄送升级"]["messages"]
    assert header_notes(g[1], g[0], 1) == {}  # nothing changed in the audience
    assert header_notes(g[2], g[1], 2) == {"CC": "added since email 2"}
    assert header_notes(g[3], g[2], 3) == {"CC": "sent email 3", "From": "was CC on email 3"}
    assert header_notes(g[0], None, 0) == {}
    # Each note is bound to the recipient it was derived from: Blair was already on CC,
    # so only Drew is "added" — whichever order the CC line names them
    prev_blair = {"from": "Ana <ana@x>", "to": "Bo <bo@x>", "cc": "Blair <blair@x>"}
    assert header_notes({"cc": "Blair <blair@x>, Drew <drew@x>"}, prev_blair, 2) == {"CC": "Drew added since email 2"}
    assert header_notes({"cc": "Drew <drew@x>, Blair <blair@x>"}, prev_blair, 2) == {"CC": "Drew added since email 2"}
    assert header_notes({"cc": "Blair <blair@x>"}, prev_blair, 2) == {}  # nothing changed
    two_new = header_notes({"cc": "Drew <drew@x>, Blair <blair@x>, Ewan <ewan@x>"}, prev_blair, 2)
    assert two_new == {"CC": "Drew added since email 2; Ewan added since email 2"}
    prev_bo = {"from": "Bo <bo@x>", "to": "Ana <ana@x>"}  # Bo sent the previous email and is now on CC
    assert header_notes({"cc": "Bo <bo@x>, Drew <drew@x>"}, prev_bo, 4) == {"CC": "Bo sent email 4; Drew added since email 4"}
    prev_ana = {"from": "Ana <ana@x>", "to": "Bo <bo@x>"}  # Bo was already on it (as To): moving to CC is not "added"
    assert header_notes({"cc": "Bo <bo@x>, Drew <drew@x>"}, prev_ana, 4) == {"CC": "Drew added since email 4"}
    assert relation_text(THREAD_M["messages"], 3).startswith("New subject · sent **1 day** after email 2")
    assert relation_text(THREAD_M["messages"], 5) == "Replied **2 days** after email 4 (Mar 24, 2026 → Mar 26, 2026)"
    assert relation_text(THREAD_M["messages"], 1) is None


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
    emails, _, _ = load_inbox()
    at = _app(monkeypatch).run()
    open_full_thread(at)
    click_nav(at, "inbox")
    text = _text(at)
    assert "401 emails · 31 Aug 2001 to 22 Oct 2001" in text
    assert f"#### {emails[400]['subject']}" in [m.value for m in at.markdown]  # newest by default, titled by its subject
    assert "#400 · " in text  # the internal index is a caption, not the title
    assert "Showing the first 60 of 401" in text  # the unfiltered list is capped, a search is not
    assert "Select a result" not in text

    find(at, "text_input", key="reader_inbox_q").set_value("Negative CTC").run()
    assert "4 of 401 emails matching" in _text(at)
    rows = {b.key: b.label for b in at.button if (b.key or "").startswith("reader_inbox_row_")}
    assert sorted(rows) == [f"reader_inbox_row_{i}" for i in (331, 335, 395, 397)]
    assert rows["reader_inbox_row_397"].startswith("**SCE Negative CTC Claim**") and rows["reader_inbox_row_397"].endswith("#397")
    assert rows["reader_inbox_row_331"].endswith("#331")
    # #400 is not among the four rows: the detail gives way to a prompt, and the old detail is not shown
    text = _text(at)
    assert "Select a result to open it" in text and "Email #400 was open before this search and is not among the results" in text
    assert "Message-ID" not in text and "Triage:" not in text
    assert not any(b.label.startswith("▶") for b in at.button)  # and no row pretends to be the open one

    # A row is opened by its button; the marker then follows that email through a re-sort.
    find(at, "button", key="reader_inbox_row_335").click().run()
    assert "#335 · Steffes, James D." in _text(at)
    assert "#### RE: Negative CTC Issues" in [m.value for m in at.markdown]  # the subject is the detail title
    assert find(at, "button", key="reader_inbox_row_335").label.startswith("▶ ")
    find(at, "selectbox", key="reader_inbox_sort").set_value("oldest").run()
    assert "#335 · " in _text(at)
    assert find(at, "button", key="reader_inbox_row_335").label.startswith("▶ ")  # same email, new position
    assert not find(at, "button", key="reader_inbox_row_331").label.startswith("▶ ")
    find(at, "button", key="reader_inbox_row_331").click().run()
    text = _text(at)
    assert "#331 · " in text and "Triage: warning" in text and "retroactive determination" in text

    find(at, "selectbox", key="reader_inbox_sort").set_value("subject").run()
    find(at, "text_input", key="reader_inbox_q").set_value("zzz").run()
    assert "No email in the snapshot matches this search." in _text(at)
    assert "Select a result to open it" in _text(at)  # the open email (#331) left the result set
    find(at, "button", key="reader_inbox_clear").click().run()
    text = _text(at)
    assert "401 of 401 emails" in text
    assert find(at, "text_input", key="reader_inbox_q").value == ""
    assert "#331 · " in text and "Triage: warning" in text  # the open position was kept; clearing the filter brings it back
    assert "Select a result" not in text

    # The selection is shared with the Classic replay: #331 pulls the window back and says so.
    at.session_state["nav_inbox_idx"] = 331
    find(at, "button", key="reader_inbox_classic").click().run()
    assert find(at, "radio", key="classic_mode").value == "inbox"
    assert "moved back to show email #331" in _text(at)
    assert any(b.label.startswith("▶") and "Negative CTC Issues" in b.label for b in at.button)
    assert at.session_state.filtered_state["inbox_cursor"] == 331
    find(at, "button", key="classic_view_switch").click().run()
    assert at.session_state["nav_reader_page"] == "inbox"
    text = _text(at)
    assert "#331 · " in text and "Triage: warning" in text


def test_reader_inbox_search_that_removes_the_open_email_keeps_it_for_the_classic_replay(monkeypatch, strict_network):
    """From the placeholder (open email not in the results) the Classic replay
    opens on that email: the open position is shared, never replaced by a
    result."""
    at = _app(monkeypatch).run()
    open_full_thread(at)
    click_nav(at, "inbox")
    find(at, "text_input", key="reader_inbox_q").set_value("Negative CTC").run()
    assert "Select a result to open it" in _text(at)
    find(at, "button", key="reader_inbox_classic").click().run()
    assert find(at, "radio", key="classic_mode").value == "inbox"
    assert at.session_state["nav_inbox_idx"] == 400
    assert find(at, "button", key="email_400").label.startswith("▶")


def test_reader_inbox_shows_triage_only_record_from_fallback(monkeypatch, strict_network):
    at = _app(monkeypatch)
    at.session_state["nav_inbox_idx"] = 365
    at.run()
    open_full_thread(at)
    click_nav(at, "inbox")
    text = _text(at)
    assert "#365 · " in text  # inside the first 60 rows: shown like any other
    assert "Select a result" not in text
    assert "Triage: safe" in text and "Deep analysis: not in the precomputed results" in text
    assert "none — triaged safe, no reply drafted by rule" in text
    assert "information_sharing" in text  # from triage_results.json, the only record for #365
    # and the same record drives the Classic reader header and its triage tab
    find(at, "button", key="reader_inbox_classic").click().run()
    assert "RE: CA question on PX Credit" in _text(at)
    assert "information_sharing" in _text(at)

    # An older email is in the unfiltered result set but beyond the 60 rows shown: still shown, with a note
    at = _app(monkeypatch)
    at.session_state["nav_inbox_idx"] = 100
    at.run()
    open_full_thread(at)
    click_nav(at, "inbox")
    text = _text(at)
    assert "#100 · " in text and "beyond the rows shown above; narrow the search to reach it" in text
    assert "Select a result" not in text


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


# ---------------------------------------------------------------------------
# First-visit page — the landing screen of the default case (ui/reader_first_visit.py)
# ---------------------------------------------------------------------------


def _first_visit(at) -> bool:
    """Whether the first-visit page is what rendered."""
    return any('class="sm-fv-headline"' in m.value for m in at.markdown)


def test_first_visit_story_is_read_from_the_thread_and_marks_the_authors_pair():
    """The story comes from the thread alone: the last email and the span the
    author's signal list paired with email 2's wording — matched by source and
    text, never by position (the greeting shift lands on the same email) — the
    full stop taken in only because it is the next character. Another case, or
    no thread, yields nothing and the Reader falls back to its ordinary page."""
    story = first_visit_story(THREAD_A)
    assert story is not None
    assert story.subject == "Request for Recommendation Letter" and story.n_messages == 4
    assert (story.sender, story.recipients, story.date) == ("Prof. Zhang", "Li Wei", "Jan 18, 2026")
    assert story.marked == MARK_TEXT + "." and story.body[story.mark_start:story.mark_end] == story.marked
    assert story.body[story.mark_end] == " "  # the rest of the paragraph follows the marked sentence
    assert (story.earlier_text, story.earlier_pos, story.earlier_date, story.earlier_sender) == (
        "Sure, happy to help!", 2, "Jan 6", "Prof. Zhang",
    )
    assert EARLIER_TEXT in THREAD_A["messages"][1]["body"]  # the pairing traces back to the thread
    assert first_visit_story(THREAD_MAP["Thread B: 实习跟进"]) is None and first_visit_story(THREAD_O) is None
    assert first_visit_story(None) is None and first_visit_story({}) is None
    assert first_visit_story({**THREAD_A, "pragmatic_signals": []}) is None  # no signal list, no pair

    page = story_html(story)
    assert page.count("<mark") == 1
    assert '<mark class="sm-fv-mark">I will review when I get a chance.</mark><br>I have several deadlines' in page
    assert "Hi Li Wei" not in page  # the greeting shift is the Casebook's to show, not this page's
    assert page.count("&ldquo;Sure, happy to help!&rdquo;") == 2  # one aside per layout; the stylesheet picks one
    assert "Prof. Zhang → Li Wei &middot; Jan 18, 2026" in page and "Jan 6 &middot; Prof. Zhang" in page
    assert "Jan 6 &middot; Earlier reply" in page
    assert "The professor sounded ready to help on Jan 6. The latest reply leaves the timing open." in page
    assert "The latest reply leaves the timing open." in page
    # everything from the data is escaped
    hostile = Story(subject="<b>Subject</b>", sender="A <a@x>", recipients="B & Co <b@x>", date="Jan 1, 2026",
                    body="Hi,\n\n<script>x</script>.\n\nA", mark_start=5, mark_end=24, earlier_text="<i>Earlier</i>",
                    earlier_pos=2, earlier_date="Jan 1", earlier_sender="A <a@x>", n_messages=2)
    page = story_html(hostile)
    assert "&lt;b&gt;Subject&lt;/b&gt;" in page and "<b>" not in page
    assert "&lt;script&gt;x&lt;/script&gt;." in page and "<script>" not in page
    assert "&ldquo;&lt;i&gt;Earlier&lt;/i&gt;&rdquo;" in page


def test_first_visit_page_opens_the_public_demo_on_the_default_case(monkeypatch, strict_network):
    """public_demo, the Casebook page, the default case on its last email, its
    full Casebook not yet opened: the page shows the email and its pair, one
    primary action, and none of the ordinary Reader chrome (no page
    navigation, no case header, no Casebook buttons, nothing read from the
    cache). Other runtimes and the Classic deep link never see it."""
    at = _app(monkeypatch).run()
    assert _first_visit(at) and not at.exception
    assert at.session_state["nav_casebook_expanded"] is False and at.session_state["nav_email"] == 0
    text = _text(at)
    assert "Would you follow up?" in text and "Read one email, then compare two ways to reply." in text
    assert "Request for Recommendation Letter" in text and "Prof. Zhang → Li Wei · Jan 18, 2026" in text
    assert "Li Wei," in text and "I will review when I get a chance." in text
    assert "I have several deadlines coming up so I need to prioritize accordingly." in text and "Prof. Zhang" in text
    assert "“Sure, happy to help!”" in text and "Jan 6 · Prof. Zhang" in text
    assert "The earlier reply" in text and "What may have changed" in text
    assert "The professor sounded ready to help on Jan 6. The latest reply leaves the timing open." in text
    story = next(m.value for m in at.markdown if 'class="sm-fv-story"' in m.value)
    assert story.count("<mark") == 1 and '<mark class="sm-fv-mark">I will review when I get a chance.</mark>' in story
    assert "Hi Li Wei" not in story
    buttons = {b.key: b.label for b in at.button}
    assert buttons["reader_first_compare"] == "Compare two replies →"
    assert buttons["reader_first_full_thread"] == "View full thread (4)"
    assert buttons["reader_view_switch"] == "Use classic view"
    assert {buttons["reader_first_inbox_top"], buttons["reader_first_methods_top"]} == {"Enron inbox", "Methods"}
    assert {buttons["reader_first_inbox_foot"], buttons["reader_first_methods_foot"]} == {"Enron inbox", "Methods"}
    assert len(buttons) == 7
    assert not any((k or "").startswith("reader_nav_") for k in buttons)
    assert not {"reader_compare_replies_top", "reader_compare_replies", "reader_thread_detail"} & set(buttons)
    assert not any((k or "").startswith("reader_email_row_") for k in buttons)
    assert "Original email · 4 of 4" not in text and "Model interpretation" not in text
    assert [e.label for e in at.expander] == [HOW_LABEL]
    assert SOURCE_LINE in text and SOURCE_LINE_NARROW in text
    assert "constructed by the data authors" in " ".join(m.value for m in at.markdown)  # the disclosure's text
    assert [s.key for s in at.selectbox] == ["reader_case"] and at.selectbox[0].label == "Choose case"  # inside "Browse cases"

    at = _app(monkeypatch, runtime="local_dev").run()
    assert not _first_visit(at) and find(at, "button", key="reader_nav_case").label == "Casebook · current"
    at = _app(monkeypatch, runtime="cli_warmer").run()
    assert not _first_visit(at) and "Original email · 4 of 4" in _text(at)
    at = _app(monkeypatch, view="classic").run()
    assert find(at, "button", key="classic_view_switch").label == "Use reader view" and not _first_visit(at)


def test_first_visit_compare_opens_the_replies_and_back_returns_to_the_example(monkeypatch, strict_network):
    """The primary action only changes the page; "Back to the email" on the
    Replies page returns to the example, which was never expanded."""
    at = _app(monkeypatch).run()
    find(at, "button", key="reader_first_compare").click().run()
    assert at.session_state["nav_reader_page"] == "replies" and at.session_state["nav_casebook_expanded"] is False
    text = _text(at)
    assert "Replies to email 4 · Request for Recommendation Letter" in text
    assert "“I will review when I get a chance.”" in text  # a line of the email the drafts answer
    assert "Literal reading" in text and "Context-aware reading" in text
    find(at, "button", key="reader_back_to_case").click().run()
    assert _first_visit(at) and at.session_state["nav_reader_page"] == "case" and at.session_state["nav_email"] == 0


def test_view_full_thread_opens_the_casebook_and_back_to_the_example_returns(monkeypatch, strict_network):
    """"View full thread (4)" keeps the page on the Casebook and marks it
    expanded: the next run is the ordinary Casebook on email 4, with the page
    navigation, the case header's selector and a low-weight way back. The
    reader reads email 2, compares (the drafts answer email 4), returns to
    email 2, and goes back to the example, which is reset to the last email."""
    at = _app(monkeypatch).run()
    find(at, "button", key="reader_first_full_thread").click().run()
    assert at.session_state["nav_casebook_expanded"] is True and at.session_state["nav_reader_page"] == "case"
    assert not _first_visit(at)
    assert find(at, "button", key="reader_nav_case").label == "Casebook · current"
    text = _text(at)
    assert "Original email · 4 of 4" in text and "Model interpretation" in text and "Author notes" in text
    assert find(at, "selectbox", key="reader_case").value == LABEL_A  # the header's selector carries the same key
    assert find(at, "button", key="reader_back_to_example").label == "Back to the example"
    open_email(at, 2)
    text = _text(at)
    assert "Original email · 2 of 4" in text and "Hi Li Wei!" in text
    assert find(at, "button", key="reader_compare_replies_top").label == "Compare replies to email 4 →"
    find(at, "button", key="reader_compare_replies_top").click().run()
    assert "Replies to email 4" in _text(at)
    find(at, "button", key="reader_back_to_case").click().run()
    assert at.session_state["nav_email"] == 2 and "Original email · 2 of 4" in _text(at)  # still the full Casebook
    assert find(at, "button", key="reader_back_to_example").label == "Back to the example"
    find(at, "button", key="reader_back_to_example").click().run()
    assert _first_visit(at) and at.session_state["nav_casebook_expanded"] is False and at.session_state["nav_email"] == 0


def test_changing_the_case_resets_the_example(monkeypatch, strict_network):
    """Another case has no example to go back to; choosing the default case
    again opens the example afresh — from the header's selector and from the
    example's own "Browse cases" alike."""
    at = _app(monkeypatch).run()
    open_full_thread(at)
    find(at, "selectbox", key="reader_case").select("Thread M · Strategic Silence").run()
    assert at.session_state["nav_casebook_expanded"] is False and at.session_state["nav_email"] == 0
    assert not any(b.key == "reader_back_to_example" for b in at.button)
    assert "Original email · 5 of 5" in _text(at)
    find(at, "selectbox", key="reader_case").select(LABEL_A).run()
    assert _first_visit(at)

    at = _app(monkeypatch).run()
    find(at, "selectbox", key="reader_case").select("Thread G · CC Escalation").run()  # inside "Browse cases"
    assert not _first_visit(at) and "Original email · 4 of 4" in _text(at)
    open_email(at, 3)
    header = next(m.value for m in at.markdown if 'class="sm-email-meta"' in m.value)
    assert "added since email 2" in header
    find(at, "selectbox", key="reader_case").select(LABEL_A).run()
    assert _first_visit(at) and at.session_state["nav_email"] == 0


def test_first_visit_entries_reach_inbox_methods_and_classic(monkeypatch, strict_network):
    """The Enron inbox and Data & methods open from the brand bar's entries and
    from the footer's (the stylesheet shows one pair per width); coming back
    to the Casebook page lands on the example. The Classic round trip keeps
    the session, and the expanded state survives it."""
    at = _app(monkeypatch).run()
    find(at, "button", key="reader_first_inbox_top").click().run()
    assert at.session_state["nav_reader_page"] == "inbox" and "401 emails" in _text(at)
    click_nav(at, "case")
    assert _first_visit(at)
    find(at, "button", key="reader_first_inbox_foot").click().run()
    assert at.session_state["nav_reader_page"] == "inbox"
    click_nav(at, "case")
    find(at, "button", key="reader_first_methods_top").click().run()
    assert at.session_state["nav_reader_page"] == "methods" and at.session_state["nav_methods_tab"] == "conditions"
    assert "Three prompting conditions" in _text(at)
    find(at, "button", key="reader_methods_back").click().run()
    assert _first_visit(at)
    find(at, "button", key="reader_first_methods_foot").click().run()
    assert at.session_state["nav_reader_page"] == "methods"
    click_nav(at, "case")
    assert _first_visit(at) and not any((b.key or "").startswith("reader_nav_") for b in at.button)

    find(at, "button", key="reader_view_switch").click().run()
    assert find(at, "radio", key="classic_section").value == "pic" and find(at, "selectbox", key="classic_scenario").value == LABEL_A
    assert "Literal-only draft" not in _text(at) and "PIC Analysis" in _text(at)
    find(at, "button", key="classic_view_switch").click().run()
    assert _first_visit(at) and at.session_state["nav_casebook_expanded"] is False

    at = _app(monkeypatch).run()
    open_full_thread(at)
    find(at, "button", key="reader_view_switch").click().run()
    find(at, "button", key="classic_view_switch").click().run()
    assert not _first_visit(at) and "Original email · 4 of 4" in _text(at)  # expanded survives the round trip
    assert find(at, "button", key="reader_back_to_example").label == "Back to the example"


def test_first_visit_falls_back_when_the_reader_is_not_on_the_last_email_or_the_pair_is_missing(monkeypatch, strict_network):
    """The page is built for the case's last email (the one the drafts answer)
    and for the author's pair being where it is expected; otherwise the
    ordinary Casebook renders, unexpanded."""
    at = _app(monkeypatch)
    at.session_state["nav_email"] = 2
    at.run()
    assert not _first_visit(at) and "Original email · 2 of 4" in _text(at)
    assert at.session_state["nav_casebook_expanded"] is False

    import ui.reader_first_visit as fv

    monkeypatch.setattr(fv, "author_highlights", lambda thread_data: {})
    at = _app(monkeypatch).run()
    assert not _first_visit(at) and "Original email · 4 of 4" in _text(at)
    assert at.session_state["nav_casebook_expanded"] is False
