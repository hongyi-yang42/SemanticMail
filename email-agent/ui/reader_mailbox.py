"""Reader — Mailbox data: what the pipeline over the Enron inbox snapshot
holds, for someone asking "how big is this, and how much of it needs care?".
Every count is computed from the artifacts in ``email-agent/memory/`` at run
time and shown with its own denominator, because the three artifacts do not
cover the same set: the mailbox (``emails.json``), the triage pass
(``triage_results.json``) and the simulator cache (``simulator_cache.json``)
each have their own count. Classic's Real Data Dashboard
(:func:`ui.real_data_tab.render_real_data_dashboard`) is left as it is; this
page reuses its loaders."""

from __future__ import annotations

import os
from collections import Counter
from typing import Any, Optional

import pandas as pd
import streamlit as st

from ui.components import escape, kind_label
from ui.inbox_simulator import UNKNOWN_RISK, load_inbox, resolve_triage
from ui.reader_inbox import display_date
from ui.real_data_tab import OUT_DIR, RISK_COLORS, _load_index_pkl, _load_json

_RISK_ORDER = ("safe", "caution", "warning", "critical")
_URGENCY_ORDER = ("high", "medium", "low")
_SECONDARY = "#8a8f98"


def mailbox_counts(
    emails: list[dict[str, Any]],
    triage_map: dict,
    sim_cache: dict,
    contacts: Optional[dict],
    threads: Optional[list],
    ledger: Optional[dict],
) -> dict[str, Any]:
    """Counts and distributions from the artifacts themselves. The risk
    distribution follows the inbox's own resolution (the simulator entry's
    triage, else the triage pass's record) so it cannot disagree with the
    Enron inbox page."""
    n = len(emails)
    risks: Counter[str] = Counter()
    urgencies: Counter[str] = Counter()
    intents: Counter[str] = Counter()
    triaged = 0
    for i in range(n):
        triage = resolve_triage(sim_cache.get(str(i)), triage_map, i)
        risk = triage.get("risk_level")
        if risk:
            triaged += 1
            risks[str(risk)] += 1
        else:
            risks[UNKNOWN_RISK] += 1
        if triage.get("urgency"):
            urgencies[str(triage["urgency"])] += 1
        if triage.get("intent"):
            intents[str(triage["intent"]).replace("_", " ")] += 1
    with_pic = sum(1 for v in sim_cache.values() if isinstance(v, dict) and v.get("pic"))
    with_drafts = sum(1 for v in sim_cache.values() if isinstance(v, dict) and (v.get("cold_draft") or v.get("scaffolded_draft")))
    with_recall = sum(1 for v in sim_cache.values() if isinstance(v, dict) and v.get("recalled"))
    dates = sorted(str(e.get("date_iso") or "")[:10] for e in emails if e.get("date_iso"))
    return {
        "mailbox": n,
        "first": dates[0] if dates else "",
        "last": dates[-1] if dates else "",
        "triage_records": len(triage_map),
        "triaged": triaged,
        "sim_entries": len(sim_cache),
        "with_pic": with_pic,
        "with_drafts": with_drafts,
        "with_recall": with_recall,
        "risks": risks,
        "urgencies": urgencies,
        "intents": intents,
        "contacts": len(contacts) if contacts else 0,
        "threads": len(threads) if threads else 0,
        "ledger": (ledger or {}).get("counts") or {},
    }


def bar_html(label: str, value: int, denominator: int, color: str) -> str:
    """One horizontal bar with its value and the denominator it is a share
    of, so "310" is never read against the wrong total."""
    pct = (value / denominator * 100) if denominator else 0
    share = f"{pct:.0f}%" if denominator else "—"
    return (
        f'<div class="sm-bar">'
        f'<span class="sm-bar-label">{escape(label)}</span>'
        f'<span class="sm-bar-track"><span class="sm-bar-fill" style="width:{pct:.1f}%;background:{color}"></span></span>'
        f'<span class="sm-bar-value">{value} of {denominator} <span class="sm-note">({share})</span></span>'
        f"</div>"
    )


def _counts_row(counts: dict[str, Any]) -> None:
    """A set of counts that each answer a question, each with its artifact."""
    rows = [
        ("Mailbox records", counts["mailbox"], f"emails.json · {display_date(counts['first'])} to {display_date(counts['last'])}"),
        ("Triaged", f"{counts['triaged']} of {counts['mailbox']}", f"triage_results.json holds {counts['triage_records']} records"),
        ("Simulator entries", f"{counts['sim_entries']} of {counts['mailbox']}", "simulator_cache.json — the per-email agent run"),
        ("With a PIC analysis", f"{counts['with_pic']} of {counts['sim_entries']}", "share of the simulator entries"),
        ("With drafts", f"{counts['with_drafts']} of {counts['sim_entries']}", "drafted only where triage was not safe, by rule"),
        ("Obligations", str(counts["ledger"].get("total", 0)), "ledger.json · "
         + " · ".join(f"{k.replace('_', ' ')} {v}" for k, v in counts["ledger"].items() if k != "total")),
        ("Contacts · threads", f"{counts['contacts']} · {counts['threads']}", "contacts.json · threads.json"),
    ]
    st.markdown(
        '<table class="sm-counts"><tbody>'
        + "".join(
            f'<tr><th>{escape(label)}</th><td class="sm-count">{escape(str(value))}</td><td class="sm-note">{escape(note)}</td></tr>'
            for label, value, note in rows
        )
        + "</tbody></table>",
        unsafe_allow_html=True,
    )


def _render_risk_question(counts: dict[str, Any]) -> None:
    """The one distribution the first screen shows: how much of the mailbox
    needs a careful reply."""
    st.markdown("**How much of the mailbox needs a careful reply?**")
    st.caption("Risk from the triage of each email, over the whole mailbox; the counts are the inbox page's own.")
    risks = counts["risks"]
    html = ""
    for risk in _RISK_ORDER:
        html += bar_html(risk.capitalize(), risks.get(risk, 0), counts["mailbox"], RISK_COLORS.get(risk, _SECONDARY))
    if risks.get(UNKNOWN_RISK):
        html += bar_html("not analyzed", risks[UNKNOWN_RISK], counts["mailbox"], _SECONDARY)
    st.markdown(f'<div class="sm-bars">{html}</div>', unsafe_allow_html=True)


def _render_more_distributions(counts: dict[str, Any]) -> None:
    with st.expander("Urgency and intent, over the triaged emails"):
        n = max(counts["triaged"], 1)
        html = ""
        for u in _URGENCY_ORDER:
            html += bar_html(u.capitalize(), counts["urgencies"].get(u, 0), n, _SECONDARY)
        for intent, value in counts["intents"].most_common(6):
            html += bar_html(intent, value, n, _SECONDARY)
        st.markdown(f'<div class="sm-bars">{html}</div>', unsafe_allow_html=True)


def _render_contacts(contacts: Optional[dict]) -> None:
    st.markdown("**Most frequent contacts**")
    st.caption("By number of emails with the mailbox owner; the risk most often triaged for them.")
    if not contacts:
        st.info("No contact data available.")
        return
    rows = []
    for name, info in contacts.items():
        if not isinstance(info, dict):
            continue
        risks = info.get("risk_history") or []
        dominant = max(set(risks), key=risks.count) if risks else "safe"
        last = info.get("last_seen", "—")
        rows.append({
            "Contact": name,
            "Emails": info.get("n_interactions", 0),
            "Most frequent risk": dominant,
            "Last seen": last[:10] if last != "—" else "—",
        })
    rows.sort(key=lambda r: r["Emails"], reverse=True)
    st.dataframe(pd.DataFrame(rows[:10]), use_container_width=True, hide_index=True)
    st.caption(f"{len(rows)} contacts in contacts.json; the ten with the most emails shown.")


def _render_ledger(ledger: Optional[dict]) -> None:
    st.markdown("**Obligation ledger**")
    if not ledger or "counts" not in ledger:
        st.info("No obligation data available.")
        return
    counts = ledger["counts"]
    you_owe, you_promised, resolved = counts.get("you_owe_open", 0), counts.get("you_promised_open", 0), counts.get("resolved", 0)
    total = max(counts.get("total", you_owe + you_promised + resolved), 1)
    html = (
        bar_html("you owe (open)", you_owe, total, "#dc3545")
        + bar_html("you promised (open)", you_promised, total, "#fd7e14")
        + bar_html("resolved", resolved, total, "#28a745")
    )
    st.markdown(f'<div class="sm-bars">{html}</div>', unsafe_allow_html=True)
    open_items = []
    for key in ("you_owe", "you_promised"):
        for item in ledger.get(key, []) or []:
            if isinstance(item, dict) and item.get("status") == "open":
                open_items.append(item)
    open_items.sort(key=lambda x: x.get("importance", 0) or 0, reverse=True)
    if open_items:
        st.markdown(f"**Open obligations · the {min(len(open_items), 10)} most important of {len(open_items)}**")
        display = [{
            "Obligation": item.get("canonical_ask", "—"),
            "Direction": item.get("direction", "—"),
            "Contact": item.get("contact", "—"),
            "Age (days)": item.get("age_days", "—"),
            "Importance": item.get("importance", "—"),
        } for item in open_items[:10]]
        st.dataframe(pd.DataFrame(display), use_container_width=True, hide_index=True)


def _render_pipeline_details() -> None:
    """How the artifacts were made and how to regenerate them — on demand."""
    import glob

    with st.expander("Pipeline details · how these artifacts were made"):
        index = _load_index_pkl()
        if index is None:
            st.caption("Memory index not built yet.")
        else:
            vectors = index["vectors"]
            st.markdown(f"- Memory index: `{vectors.shape[0]:,} emails × {vectors.shape[1]} dims`, embedding model `{index.get('model_name', 'unknown')}` (`memory/index.pkl`)")
        st.markdown(
            "- `python enron_load.py ../maildir` → `memory/emails.json` (the de-identified inbox)\n"
            "- `python triage_pass.py` → `memory/triage_results.json`, `contacts.json`, `threads.json`\n"
            "- `python batch_cache_fill.py` → `memory/simulator_cache.json` (the per-email agent run)\n"
            "- `python build_ledger.py` → `memory/ledger.json`; `python build_index.py` → `memory/index.pkl`"
        )
        md_files = sorted(glob.glob(os.path.join(OUT_DIR, "*.md")), key=os.path.getmtime, reverse=True) if os.path.isdir(OUT_DIR) else []
        if md_files:
            with st.expander(f"Latest pipeline report ({os.path.basename(md_files[0])})"):
                with open(md_files[0]) as f:
                    st.markdown(f.read())
        else:
            st.caption("No pipeline report in email-agent/out/; `python3 run_agent.py --live --text` writes one.")


def render_mailbox_overview() -> None:
    """The Mailbox data page of the Reader."""
    emails, triage_map, sim_cache = load_inbox()
    contacts = _load_json("contacts.json")
    threads = _load_json("threads.json")
    ledger = _load_json("ledger.json")
    if not emails:
        st.warning("No emails loaded. Run the agent pipeline first.")
        return
    counts = mailbox_counts(emails, triage_map, sim_cache, contacts, threads, ledger)

    st.markdown("#### Mailbox data")
    st.caption(
        f"Enron corpus · dasovich-j inbox · {counts['mailbox']} emails · {display_date(counts['first'])} to "
        f"{display_date(counts['last'])} · read as Jeff Dasovich. Every count below is computed from the artifacts "
        "in `email-agent/memory/` at run time and shown with its own denominator."
    )
    st.markdown(kind_label("source", "the snapshot and what the pipeline produced"), unsafe_allow_html=True)
    left, right = st.columns([1, 1])
    with left:
        _counts_row(counts)
    with right:
        _render_risk_question(counts)

    st.divider()
    _render_more_distributions(counts)
    _render_contacts(contacts)
    st.divider()
    _render_ledger(ledger)
    st.divider()
    _render_pipeline_details()
