"""Reader — Thread detail: what the three precomputed overview modules say
about the whole case, laid out for someone who wants the state of the thread
at a glance — status, the deadlines the emails mention, what is still open —
and then the task evidence, the summary and the three alternative replies.

The last email (who, when) is a fact from the thread; everything else on the
page is model extraction and is labelled as such. A deadline the extraction
reports is checked against the emails: when the date occurs verbatim in one,
the page says which and opens it; otherwise it says the date was not found
in the emails. Classic's own renderers are not touched — this page loads the
same cached modules through the same gate and renders them its own way."""

from __future__ import annotations

from typing import Any, Optional

import streamlit as st

from prompts.requests import overview_requests
from ui.components import (
    NOT_PRECOMPUTED,
    UNKNOWN_LABEL,
    escape,
    kind_label,
    urgency_badge,
)
from ui.overview_tab import parse_json_object
from ui.reader_casebook import address_names, compare_label, reply_target
from ui.simulator_tab import render_strategies
from ui.view_state import (
    READER_CASE,
    go_to_reader_page,
    set_reader_page,
    set_selected_email,
)

_STATUS_LABEL = {"pending": "Pending", "completed": "Completed", "blocked": "Blocked", "unclear": "Unclear"}


def _load_modules(thread_data: dict) -> dict[str, Optional[dict[str, Any]]]:
    """The three overview modules, parsed; ``None`` where nothing is cached
    (public_demo) or the response is not a JSON object."""
    from ui.components import load_or_generate
    from ui.overview_tab import _call_cached

    out: dict[str, Optional[dict[str, Any]]] = {}
    for request in overview_requests(thread_data):
        raw = load_or_generate(
            request,
            feature=f"overview_{request.name}",
            thread_data=thread_data,
            button_label=f"Generate {request.name}",
            generate_fn=lambda r=request: _call_cached(r),
        )
        out[request.name] = parse_json_object(raw) if raw is not None else None
        out[f"{request.name}_raw"] = raw
    return out


def deadline_evidence(deadline: Any, messages: list[dict[str, Any]]) -> Optional[int]:
    """The first email whose body contains the deadline as written
    (case-insensitive), or ``None`` when no email does."""
    needle = str(deadline or "").strip().lower()
    if not needle:
        return None
    for pos, m in enumerate(messages, 1):
        if needle in str(m.get("body") or "").lower():
            return pos
    return None


def _open_email(pos: int) -> None:
    set_selected_email(pos)
    set_reader_page(READER_CASE)


def _view_email_button(pos: Optional[int], key: str) -> None:
    if pos is not None:
        st.button(f"View email {pos}", key=key, type="tertiary", on_click=_open_email, args=(pos,))


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _absent(raw: Optional[str]) -> None:
    """Say why a module is not shown: nothing cached, or a cached response
    that is not a JSON object."""
    if raw is None:
        st.info(NOT_PRECOMPUTED)
    else:
        st.warning("The precomputed response is not valid JSON.")


def _render_last_email(thread_data: dict, target: int) -> None:
    messages = thread_data.get("messages", [])
    last = messages[target - 1] if messages else {}
    to = address_names(last.get("to"))
    route = f"{escape(address_names(last.get('from')))} → {escape(to)}" if to else escape(address_names(last.get("from")))
    st.markdown(
        f'<div class="sm-reading-note">Last email {target} of {len(messages)} &middot; {route} &middot; '
        f'{escape(last.get("date") or "date unknown")}</div>',
        unsafe_allow_html=True,
    )


def _render_state(modules: dict[str, Optional[dict[str, Any]]], messages: list[dict[str, Any]]) -> None:
    """Status, the deadlines the emails mention and what is still open — from
    the summary and task-extraction modules, each item saying which module
    and which email it rests on."""
    summary = modules.get("summarize") or {}
    decompose = modules.get("decompose") or {}
    if not summary and not decompose:
        st.info(NOT_PRECOMPUTED)
        return

    if _text(summary.get("summary")):
        st.markdown(f"**Status (summary module)** · {_text(summary['summary'])}")
    if summary and not _text(summary.get("summary")):
        st.caption("Summary module: no summary in the precomputed result.")

    items = [i for i in (decompose.get("action_items") or []) if isinstance(i, dict)]
    deadlines = [i for i in items if _text(i.get("deadline")) and _text(i.get("deadline")).lower() != "not specified"]
    st.markdown("**Deadlines the emails mention (task-extraction module)**")
    if not deadlines:
        st.caption("None reported by the task extraction.")
    for i, item in enumerate(deadlines):
        deadline = _text(item.get("deadline"))
        owner = _text(item.get("owner")) or "unassigned"
        status = _STATUS_LABEL.get(str(item.get("status", "unclear")).lower(), "Unclear")
        found = deadline_evidence(deadline, messages)
        note = f"as written in email {found}" if found else "not found verbatim in the emails"
        st.markdown(f"- **{escape(deadline)}** — {escape(_text(item.get('task')) or 'untitled task')} · {escape(owner)} · {status} · {note}")
        _view_email_button(found, f"reader_detail_deadline_{i}")

    open_questions = [q for q in (summary.get("open_questions") or []) if _text(q)]
    pending = [i for i in items if str(i.get("status", "")).lower() == "pending"]
    st.markdown("**Still open**")
    if not open_questions and not pending:
        st.caption("No open question or pending task in the precomputed results.")
    for q in open_questions:
        st.markdown(f"- Open question (summary module): {escape(_text(q))}")
    for item in pending:
        st.markdown(f"- Pending task (task-extraction module): {escape(_text(item.get('task')) or 'untitled task')} · {escape(_text(item.get('owner')) or 'unassigned')}")


def _render_intent_module(classify: Optional[dict[str, Any]], raw: Optional[str]) -> None:
    with st.expander("Intent and urgency · model"):
        if classify is None:
            _absent(raw)
            return
        urgency = _text(classify.get("urgency"))
        st.markdown(
            f"Intent **{escape(_text(classify.get('intent')) or UNKNOWN_LABEL)}** · Urgency **{escape(urgency_badge(urgency) if urgency else UNKNOWN_LABEL)}**"
        )
        confidence = classify.get("confidence")
        if isinstance(confidence, (int, float)):
            st.caption(f"Confidence {confidence:.0%}")
        signals = [s for s in (classify.get("urgency_signals") or []) if _text(s)]
        if signals:
            st.markdown("Urgency signals:")
            for s in signals:
                st.markdown(f"- {escape(_text(s))}")


def _render_tasks_module(decompose: Optional[dict[str, Any]], raw: Optional[str], messages: list[dict[str, Any]]) -> None:
    with st.expander("Tasks · model · with the email each was taken from"):
        if decompose is None:
            _absent(raw)
            return
        items = [i for i in (decompose.get("action_items") or []) if isinstance(i, dict)]
        if not items:
            st.caption("No action items in the precomputed result.")
            return
        rows = ["| Task | Owner | Deadline | Status | Taken from |", "|---|---|---|---|---|"]
        for item in items:
            deadline = _text(item.get("deadline")) or "—"
            found = deadline_evidence(deadline, messages) if deadline != "—" else None
            source = _text(item.get("source_email")) or "Unknown"
            if found:
                source += f" (email {found})"
            rows.append(
                f"| {escape(_text(item.get('task')) or 'Untitled')} | {escape(_text(item.get('owner')) or 'Unassigned')} | "
                f"{escape(deadline)} | {_STATUS_LABEL.get(str(item.get('status', 'unclear')).lower(), 'Unclear')} | {escape(source)} |"
            )
        st.markdown("\n".join(rows))


def _render_summary_module(summary: Optional[dict[str, Any]], raw: Optional[str]) -> None:
    with st.expander("Thread summary · model"):
        if summary is None:
            _absent(raw)
            return
        st.write(_text(summary.get("summary")) or "No summary in the precomputed result.")
        for key, heading in (("key_decisions", "Key decisions"), ("open_questions", "Open questions")):
            items = [i for i in (summary.get(key) or []) if _text(i)]
            if items:
                st.markdown(f"**{heading}**")
                for it in items:
                    st.markdown(f"- {escape(_text(it))}")
        participants = [str(p) for p in (summary.get("participants") or []) if str(p).strip()]
        if participants:
            st.markdown(f"**Participants:** {escape(', '.join(participants))}")


def render_reader_detail(thread_data: dict) -> None:
    """The Thread detail page for one case."""
    messages = thread_data.get("messages", [])
    target = reply_target(messages)

    st.markdown("#### Thread detail")
    with st.container(key="sm-detail-actions"):
        actions, back = st.columns(2)
        with actions:
            st.button(compare_label(messages, 0).rstrip(" →"), key="reader_detail_compare", type="primary", on_click=go_to_reader_page("replies"), use_container_width=True)
        with back:
            st.button("Back to the email", key="reader_detail_back", on_click=go_to_reader_page(READER_CASE), use_container_width=True)

    st.markdown(kind_label("source", f"the thread as sent · {len(messages)} emails"), unsafe_allow_html=True)
    _render_last_email(thread_data, target)

    st.markdown(kind_label("model", "what the three overview modules extracted"), unsafe_allow_html=True)
    modules = _load_modules(thread_data)
    _render_state(modules, messages)
    _render_intent_module(modules.get("classify"), modules.get("classify_raw"))
    _render_tasks_module(modules.get("decompose"), modules.get("decompose_raw"), messages)
    _render_summary_module(modules.get("summarize"), modules.get("summarize_raw"))

    st.divider()
    st.markdown("#### Reply strategies")
    st.caption("Three alternative replies the last recipient could send, each with a risk assessment and its trade-offs.")
    render_strategies(thread_data, heading_level="#####")
