"""Navigation state shared by the Reader and Classic layouts.

The layout itself lives in the URL (``?view=reader`` / ``?view=classic``) so a
refresh or a pasted link restores it. Everything that makes up the *reading
position* — which case, which page, which email — lives in the session, so
switching layouts keeps the place, a new tab starts fresh, and nothing
personal (pasted text, drafts) ever reaches the URL.

Canonical values are plain ``st.session_state`` entries (``nav_*``). Widgets
are only views onto them: every widget gets an explicit, layout-specific key
and is put back on the canonical value before every render (:func:`synced`),
so a key that was unmounted with the other layout can never become the sole
source of truth.
"""

from __future__ import annotations

from typing import Any, Callable, Iterable, Optional

import streamlit as st

from data.threads import THREAD_MAP

# ---------------------------------------------------------------------------
# Vocabularies
# ---------------------------------------------------------------------------

READER = "reader"
CLASSIC = "classic"
VIEWS = (READER, CLASSIC)
VIEW_PARAM = "view"

#: Logical pages of the Reader layout.
READER_CASE = "case"
READER_REPLIES = "replies"
READER_DETAIL = "detail"
READER_METHODS = "methods"
READER_INBOX = "inbox"
READER_PAGES = (READER_CASE, READER_REPLIES, READER_DETAIL, READER_METHODS, READER_INBOX)
READER_PAGE_LABELS = {
    READER_CASE: "Casebook",
    READER_REPLIES: "Replies",
    READER_DETAIL: "Thread detail",
    READER_METHODS: "Data & methods",
    READER_INBOX: "Enron inbox",
}

#: Sub-pages of "Data & methods".
METHODS_CONDITIONS = "conditions"
METHODS_MAILBOX = "mailbox"
METHODS_TABS = (METHODS_CONDITIONS, METHODS_MAILBOX)
METHODS_TAB_LABELS = {METHODS_CONDITIONS: "Three prompting conditions", METHODS_MAILBOX: "Mailbox data"}

#: Classic layout: sidebar mode + Scenario Explorer section.
CLASSIC_SCENARIO = "scenario"
CLASSIC_INBOX = "inbox"
CLASSIC_DATA = "data"
CLASSIC_MODES = (CLASSIC_SCENARIO, CLASSIC_INBOX, CLASSIC_DATA)
CLASSIC_SECTIONS = ("pic", "compare", "strategies", "overview", "ablation")

#: Sentinel for the local_dev "paste your own email" pseudo-case.
PASTE_CASE = "__paste__"
PASTE_OPTION = "Paste your own email…"

DEFAULT_CASE = next(iter(THREAD_MAP))


# ---------------------------------------------------------------------------
# Case option ↔ canonical title (the selectboxes show English labels)
# ---------------------------------------------------------------------------


def case_options() -> list[str]:
    """Labels of the 15 cases, plus the paste option when live calls are allowed."""
    from data.scenario_labels import scenario_label

    options = [scenario_label(title) for title in THREAD_MAP]
    if allows_paste():
        options = options + [PASTE_OPTION]
    return options


def label_for_case(title: str) -> str:
    from data.scenario_labels import scenario_label

    return PASTE_OPTION if title == PASTE_CASE else scenario_label(title)


def case_for_label(label: str) -> str:
    from data.scenario_labels import thread_title_for_label

    if label == PASTE_OPTION:
        return PASTE_CASE
    return thread_title_for_label(label) or label


def current_thread_data() -> Optional[dict[str, Any]]:
    """The thread dict for the current case; ``None`` while the paste option
    is selected but nothing has been pasted yet."""
    title = current_case()
    if title == PASTE_CASE:
        from data.threads import build_thread_from_raw

        text = st.session_state.get("nav_paste_text", "")
        return build_thread_from_raw(text) if text.strip() else None
    return THREAD_MAP.get(title)


# ---------------------------------------------------------------------------
# Layout (URL)
# ---------------------------------------------------------------------------


def parse_view(values: Iterable[Any]) -> str:
    """First query-param value that names a layout; anything else is Reader."""
    for value in values:
        if value in VIEWS:
            return value
    return READER


def current_view() -> str:
    return parse_view(st.query_params.get_all(VIEW_PARAM))


def _on_switch_view(target: str) -> None:
    """Button callback: carry the reading position across, then set the
    ``view`` query parameter. Other query parameters are untouched. Data &
    methods is mapped by what is being looked at now — its two sub-pages are
    two different places in the Classic layout — never by what was last
    open there."""
    if target not in VIEWS:
        return
    if target == READER:
        mode = st.session_state.get("nav_classic_mode", CLASSIC_SCENARIO)
        section = st.session_state.get("nav_classic_section", "pic")
        st.session_state["nav_reader_page"] = reader_page_from_classic(mode, section)
        tab = methods_tab_from_classic(mode, section)
        if tab is not None:
            st.session_state["nav_methods_tab"] = tab
    else:
        _map_reader_page_to_classic(st.session_state.get("nav_reader_page", READER_CASE))
    st.query_params[VIEW_PARAM] = target


def go_to_view(target: str) -> Callable[[], None]:
    """Button callback: switch the layout, carrying the reading position."""

    def _go() -> None:
        _on_switch_view(target)

    return _go


def view_switch_button(view: str, key: str) -> None:
    """The one control that changes the layout. Low-emphasis (tertiary) and a
    native button, so it is reachable and activatable from the keyboard."""
    target = CLASSIC if view == READER else READER
    label = "Use classic view" if view == READER else "Use reader view"
    st.button(label, key=key, type="tertiary", use_container_width=True, on_click=_on_switch_view, args=(target,))


# ---------------------------------------------------------------------------
# Reading position (session)
# ---------------------------------------------------------------------------


def init_state() -> None:
    """Defaults for the canonical keys. Called once per run before any page
    renders; existing values are kept."""
    s = st.session_state
    s.setdefault("nav_case", DEFAULT_CASE)
    s.setdefault("nav_paste_text", "")
    s.setdefault("nav_reader_page", READER_CASE)
    s.setdefault("nav_methods_tab", METHODS_CONDITIONS)
    s.setdefault("nav_classic_mode", CLASSIC_SCENARIO)
    s.setdefault("nav_classic_section", "pic")
    s.setdefault("nav_email", 0)  # 0 → the case's last email
    s.setdefault("nav_casebook_expanded", False)  # False → the default case opens on its first-visit page
    if s["nav_case"] not in THREAD_MAP and not (s["nav_case"] == PASTE_CASE and allows_paste()):
        s["nav_case"] = DEFAULT_CASE
        s["nav_email"] = 0
    if s["nav_reader_page"] not in READER_PAGES:
        s["nav_reader_page"] = READER_CASE


def allows_paste() -> bool:
    from llm.cache import RUNTIME_LOCAL_DEV, _runtime

    return _runtime() == RUNTIME_LOCAL_DEV


def is_public_demo() -> bool:
    """The deployed demo's runtime: cache-only, and the only runtime that
    opens the default case on its first-visit page."""
    from llm.cache import RUNTIME_PUBLIC_DEMO, _runtime

    return _runtime() == RUNTIME_PUBLIC_DEMO


def current_case() -> str:
    return st.session_state.get("nav_case", DEFAULT_CASE)


def set_case(title: str) -> None:
    """Change the case and drop the email position (it belongs to the old case)
    and the first-visit state (the new case, and this one when it is chosen
    again, opens on the example rather than on the thread the reader left)."""
    if st.session_state.get("nav_case") != title:
        st.session_state["nav_email"] = 0
        st.session_state["nav_casebook_expanded"] = False
    st.session_state["nav_case"] = title


def casebook_expanded() -> bool:
    """Whether the reader has opened the full Casebook of the default case in
    this session (``False`` → the case's first-visit page is shown instead)."""
    return bool(st.session_state.get("nav_casebook_expanded", False))


def set_casebook_expanded(value: bool) -> None:
    st.session_state["nav_casebook_expanded"] = bool(value)


def reader_page() -> str:
    page = st.session_state.get("nav_reader_page", READER_CASE)
    return page if page in READER_PAGES else READER_CASE


def set_reader_page(page: str) -> None:
    if page in READER_PAGES:
        st.session_state["nav_reader_page"] = page


def classic_mode() -> str:
    mode = st.session_state.get("nav_classic_mode", CLASSIC_SCENARIO)
    return mode if mode in CLASSIC_MODES else CLASSIC_SCENARIO


def classic_section() -> str:
    section = st.session_state.get("nav_classic_section", "pic")
    return section if section in CLASSIC_SECTIONS else "pic"


def set_classic_section(section: str) -> None:
    if section in CLASSIC_SECTIONS:
        st.session_state["nav_classic_section"] = section


def selected_email(n_messages: int) -> int:
    """1-based email shown in the Casebook; 0 means the case's last email.
    Clamped to the case's length so a shorter case never shows a ghost."""
    pos = st.session_state.get("nav_email", 0) or 0
    if not 1 <= pos <= n_messages:
        pos = n_messages
    return pos


def set_selected_email(pos: int) -> None:
    st.session_state["nav_email"] = int(pos)


# ---------------------------------------------------------------------------
# Mapping between the two layouts' pages
# ---------------------------------------------------------------------------


#: Data & methods is two places in the Classic layout: the mailbox data is
#: the Real Data Dashboard, the prompting conditions the Scenario Explorer's
#: Ablation section. Both directions go through these two names.
CLASSIC_FOR_METHODS_TAB = {METHODS_MAILBOX: CLASSIC_DATA, METHODS_CONDITIONS: "ablation"}
METHODS_TAB_FOR_CLASSIC = {CLASSIC_DATA: METHODS_MAILBOX, "ablation": METHODS_CONDITIONS}


def reader_page_from_classic(mode: str, section: str) -> str:
    if mode == CLASSIC_INBOX:
        return READER_INBOX
    if mode == CLASSIC_DATA:
        return READER_METHODS
    return {
        "pic": READER_CASE,
        "compare": READER_REPLIES,
        "strategies": READER_DETAIL,
        "overview": READER_DETAIL,
        "ablation": READER_METHODS,
    }.get(section, READER_CASE)


def methods_tab_from_classic(mode: str, section: str) -> str | None:
    """The Data & methods sub-page that shows what the Classic layout is
    showing; ``None`` when that is not Data & methods."""
    if reader_page_from_classic(mode, section) != READER_METHODS:
        return None
    return METHODS_TAB_FOR_CLASSIC[CLASSIC_DATA if mode == CLASSIC_DATA else section]


def _map_reader_page_to_classic(page: str) -> None:
    s = st.session_state
    if page == READER_INBOX:
        s["nav_classic_mode"] = CLASSIC_INBOX
        return
    if page == READER_METHODS:
        # Which of the two places depends on the sub-page open now, not on
        # which of them was last open in the Classic layout.
        tab = s.get("nav_methods_tab", METHODS_CONDITIONS)
        where = CLASSIC_FOR_METHODS_TAB.get(tab if tab in METHODS_TABS else METHODS_CONDITIONS)
        if where == CLASSIC_DATA:
            s["nav_classic_mode"] = CLASSIC_DATA
        else:
            s["nav_classic_mode"] = CLASSIC_SCENARIO
            s["nav_classic_section"] = where
        return
    s["nav_classic_mode"] = CLASSIC_SCENARIO
    if page == READER_REPLIES:
        s["nav_classic_section"] = "compare"
    elif page == READER_DETAIL:
        if s.get("nav_classic_section") not in ("strategies", "overview"):
            s["nav_classic_section"] = "overview"
    else:
        s["nav_classic_section"] = "pic"


# ---------------------------------------------------------------------------
# Widget ↔ canonical value synchronisation
# ---------------------------------------------------------------------------


def synced(key: str, value) -> None:
    """Write ``value`` into the widget's own copy before the widget is created.

    Call immediately before creating the widget with ``key=key`` and its
    default built from ``value``. After the user edits the widget, its
    ``on_change`` callback writes the canonical value, so the two agree; when
    a button or the other layout changed the canonical value instead, this
    makes the widget open on it. It is written every run, not only when the
    two disagree: a keyed widget keeps its id across runs and the browser
    keeps the value it last *showed* for that id (for the email strip, the
    formatted label of the case it was built for). When the server merely
    re-creates the widget, the browser goes on showing that value — the old
    page highlighted after "Compare replies →", nothing checked after a case
    change — and sends it back on the next touch, which ran the old value's
    callback over the new position.
    """
    st.session_state[key] = value


def go_to_reader_page(page: str) -> Callable[[], None]:
    """Button callback: open a Reader page (keeps the case)."""

    def _go() -> None:
        set_reader_page(page)

    return _go
