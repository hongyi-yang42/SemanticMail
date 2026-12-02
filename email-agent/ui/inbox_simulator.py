"""Inbox Simulator — sit down as Jeff Dasovich and watch the agent think.

Layout: header + 2-column (inbox list | email detail + agent panels).
Phase 2 adds: receive-next-email + memory recall graph.
Phase 3 adds: draft review + critique + rewrite (local development only —
both need live model calls, so the public demo hides those controls).
"""

import html
import json
import os
import sys

import streamlit as st

from llm.cache import RUNTIME_LOCAL_DEV, LiveCallBlockedError, _runtime

_AGENT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _AGENT_DIR not in sys.path:
    sys.path.insert(0, _AGENT_DIR)

MEMORY_DIR = os.path.join(_AGENT_DIR, "memory")

RISK_COLORS = {
    "safe": "#28a745", "caution": "#d39e00",
    "warning": "#fd7e14", "critical": "#dc3545",
}

UNKNOWN_RISK = "not analyzed"


def _esc(value):
    return html.escape(str(value if value is not None else ""), quote=True)


def _load_json(fname):
    path = os.path.join(MEMORY_DIR, fname)
    if not os.path.exists(path):
        return None
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


@st.cache_data(show_spinner=False)
def _load_json_cached(fname, _mtime, _size):
    """Same as :func:`_load_json`, parsed once per file version so search
    reruns over the 401-email snapshot do not re-read 4 MB of JSON."""
    return _load_json(fname)


def load_inbox():
    """``(emails, triage_map, sim_cache)`` for the Enron snapshot.

    ``triage_map`` is keyed by ``_email_idx``; ``sim_cache`` by the index as a
    string — the repository's existing identifier scheme, which the cache
    lookup keeps using."""
    def stamp(fname):
        stt = os.stat(os.path.join(MEMORY_DIR, fname))
        return (int(stt.st_mtime), stt.st_size)

    emails = _load_json_cached("emails.json", *stamp("emails.json"))
    triage_results = _load_json_cached("triage_results.json", *stamp("triage_results.json")) or []
    sim_cache = _load_json_cached("simulator_cache.json", *stamp("simulator_cache.json")) or {}
    triage_map = {}
    for t in triage_results:
        idx = t.get("_email_idx")
        if idx is not None:
            triage_map[idx] = t
    return emails, triage_map, sim_cache


def mailbox_summary(emails):
    """Counts and date span computed from the snapshot itself."""
    dates = sorted(e.get("date_iso", "")[:10] for e in emails if e.get("date_iso"))
    return {
        "count": len(emails),
        "first": dates[0] if dates else "",
        "last": dates[-1] if dates else "",
    }


def _ensure_list(v):
    """Guard against LLM returning strings instead of lists for iterable fields."""
    if v is None:
        return []
    if isinstance(v, str):
        return [v] if v.strip() else []
    if isinstance(v, list):
        return v
    return [str(v)]


def _risk_pill_html(risk_level, small=False):
    color = RISK_COLORS.get(risk_level, "#999")
    size = "0.7em" if small else "0.8em"
    pad = "1px 6px" if small else "2px 8px"
    from ui.components import pill_text_color

    label = _esc(risk_level.upper() if risk_level else UNKNOWN_RISK)
    return (
        f'<span style="background:{color};color:{pill_text_color(color)};padding:{pad};'
        f'border-radius:3px;font-size:{size};font-weight:bold;vertical-align:middle">'
        f'{label}</span>'
    )


def _init_state(emails):
    """Session state for the replay. ``nav_inbox_idx`` (the selected email) is
    shared with the Reader layout; the replay window is Classic-only. A
    selection that lies before the window is never left invisible: the window
    is moved back to include it and the former position is kept so it can be
    restored explicitly."""
    if "inbox_cursor" not in st.session_state:
        st.session_state.inbox_cursor = max(0, len(emails) - 20)
    if "nav_inbox_idx" not in st.session_state:
        st.session_state.nav_inbox_idx = len(emails) - 1
    # Keep the selection inside the list if the dataset changed underneath us.
    if not 0 <= st.session_state.nav_inbox_idx < len(emails):
        st.session_state.nav_inbox_idx = len(emails) - 1
    if st.session_state.nav_inbox_idx < st.session_state.inbox_cursor:
        if st.session_state.get("inbox_cursor_before_jump") is None:
            st.session_state.inbox_cursor_before_jump = st.session_state.inbox_cursor
        st.session_state.inbox_cursor = st.session_state.nav_inbox_idx
    if "user_draft" not in st.session_state:
        st.session_state.user_draft = ""
    if "critique" not in st.session_state:
        st.session_state.critique = None
    if "_prev_selected" not in st.session_state:
        st.session_state._prev_selected = st.session_state.nav_inbox_idx
    # Reset draft + critique when switching emails. The text_area keeps its
    # own state under key "draft_input"; that must be cleared too, or the
    # previous email's draft follows the selection.
    if st.session_state.nav_inbox_idx != st.session_state._prev_selected:
        st.session_state.user_draft = ""
        st.session_state.critique = None
        st.session_state.pop("draft_input", None)
        st.session_state._prev_selected = st.session_state.nav_inbox_idx


def _restore_replay_position(emails):
    """Put the window back where it was before a Reader-selected email pulled
    it forward, and select the newest email (the replay's standing selection)."""
    st.session_state.inbox_cursor = st.session_state.inbox_cursor_before_jump
    st.session_state.inbox_cursor_before_jump = None
    st.session_state.nav_inbox_idx = st.session_state._prev_selected = len(emails) - 1


# ---------------------------------------------------------------------------
# Left pane: Gmail-style inbox list
# ---------------------------------------------------------------------------

_RISK_DOT = {"safe": "🟢", "caution": "🟡", "warning": "🟠", "critical": "🔴"}


def resolve_triage(cache_entry, triage_map, idx):
    """The triage shown for email ``idx``: the simulator cache entry's copy,
    else the triage-pass record. One resolution for the list dots, the reader
    header and the triage tab, so they can never disagree."""
    triage = cache_entry.get("triage") if cache_entry else None
    if triage:
        return triage
    return triage_map.get(idx, {}) or {}


def _render_inbox_list(emails, sim_cache, triage_map, selected_idx):
    """Render compact inbox rows styled like Gmail/Apple Mail. Each row is a
    plain-text button, so nothing here needs HTML escaping. The keyed
    container is what the left-align CSS rule is scoped to."""
    with st.container(key="sm-inbox-list"):
        for i in range(st.session_state.inbox_cursor, len(emails)):
            e = emails[i]
            risk = resolve_triage(sim_cache.get(str(i)), triage_map, i).get("risk_level")
            dot = _RISK_DOT.get(risk, "⚪")

            sender = (e.get("from") or "?").split("<")[0].strip()[:22]
            subject = (e.get("subject") or "(no subject)")[:38]
            date = e.get("date_iso", "")[:10]
            if not date:
                date = (e.get("date", "") or "")[:10]

            marker = "▶ " if i == selected_idx else "   "
            label = f"{marker}{dot}  {sender}    {subject}  ·  {date}"
            if st.button(label, key=f"email_{i}", use_container_width=True):
                st.session_state.nav_inbox_idx = i
                st.rerun()


# ---------------------------------------------------------------------------
# Right pane: email-client-style reader
# ---------------------------------------------------------------------------

def _render_email_reader(email_dict, triage, show_subject=True):
    """Render the selected email like an opened message in Gmail. The Reader
    layout writes the subject as the page heading itself and passes
    ``show_subject=False`` so it is not said twice."""
    sender_full = email_dict.get("from", "Unknown")
    sender_name = sender_full.split("<")[0].strip()
    sender_email = ""
    if "<" in sender_full:
        sender_email = sender_full.split("<")[1].rstrip(">").strip()

    subject = email_dict.get("subject") or "(no subject)"
    date = email_dict.get("date", "")
    to = email_dict.get("to", "Jeff Dasovich")
    # No triage entry means the risk was never assessed — not "safe".
    risk = triage.get("risk_level") if triage else None

    # Subject header (the Reader page supplies its own heading)
    subject_header = (
        '<div style="padding:16px 20px 8px 20px">'
        '<div style="font-size:18px;font-weight:600;color:var(--text-color);line-height:1.3">'
        f'{_esc(subject)}</div>'
        '</div>'
        if show_subject else ""
    )
    st.markdown(
        f'<div style="'
        f'border:1px solid rgba(128,128,128,0.2);border-radius:8px;overflow:hidden;'
        f'margin-bottom:0;background:var(--secondary-background-color)">'
        + subject_header
        # Sender / date row
        + f'<div style="padding:{"4px" if show_subject else "16px"} 20px 12px 20px;display:flex;'
        f'justify-content:space-between;align-items:baseline">'
        f'<div>'
        f'<span style="font-size:13px;font-weight:600;color:var(--text-color)">{_esc(sender_name)}</span>'
        + (
            f' <span style="font-size:12px;color:var(--text-color);opacity:0.65;font-family:monospace">'
            f'&lt;{_esc(sender_email)}&gt;</span>'
            if sender_email else ""
        )
        + '</div>'
        f'<div style="display:flex;align-items:center;gap:8px">'
        f'<span style="font-size:12px;color:var(--text-color);opacity:0.65">{_esc(date)}</span>'
        f' {_risk_pill_html(risk, small=True)}'
        f'</div>'
        f'</div>'
        # To line
        f'<div style="padding:0 20px 12px 20px;font-size:12px;color:var(--text-color);opacity:0.65">'
        f'To: {_esc(to)}'
        f'</div>'
        f'<div style="border-top:1px solid rgba(128,128,128,0.2)"></div>'
        # Body
        f'<div class="sm-email-body" style="padding:16px 20px;max-width:720px;font-size:14px;color:var(--text-color)">'
        f'{_esc(email_dict.get("body", ""))}'
        f'</div>'
        f'</div>',
        unsafe_allow_html=True,
    )


# ---------------------------------------------------------------------------
# Agent analysis tabs (tabs CAN contain expanders)
# ---------------------------------------------------------------------------

def _render_triage(triage):
    """Triage metrics for the resolved triage record (see
    :func:`resolve_triage`). An offline placeholder counts as absent."""
    if not triage or triage.get("intent") == "not analyzed (offline)":
        st.caption("Triage not available for this email.")
        return

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Intent", triage.get("intent") or "—")
    c2.metric("Urgency", triage.get("urgency") or "—")
    c3.metric("Risk", triage.get("risk_level") or UNKNOWN_RISK)
    c4.metric("Tone", triage.get("tone_label") or "—")

    signals = _ensure_list(triage.get("key_signals"))
    if signals:
        st.markdown("**Key Signals:** " + ", ".join(f"`{s}`" for s in signals))

    asks = _ensure_list(triage.get("open_asks"))
    if asks:
        st.markdown("**Open Asks:** " + ", ".join(f"`{a}`" for a in asks))


def _render_pic_analysis(cache_entry):
    pic = cache_entry.get("pic") if cache_entry else None
    if not pic:
        st.caption("PIC analysis not precomputed for this email.")
        return

    per_email = pic.get("per_email_analysis") or []
    for j, analysis in enumerate(per_email):
        if not isinstance(analysis, dict):
            continue
        sender = analysis.get("from", f"Email {j+1}")
        risk = analysis.get("risk_level")
        st.markdown(f"#### {_esc(sender)} {_risk_pill_html(risk)}", unsafe_allow_html=True)

        st.markdown(f"**Literal:** {analysis.get('literal_content', '—')}")

        inf = analysis.get("pragmatic_inference", {})
        if isinstance(inf, dict):
            violations = _ensure_list(inf.get("gricean_violations"))
            indirect = _ensure_list(inf.get("indirect_speech_acts"))
            if violations:
                st.markdown("**Gricean Violations:**")
                for v in violations:
                    if isinstance(v, dict):
                        st.markdown(f"- **{v.get('maxim', '?').title()} Maxim**: {v.get('description', '')}")
                    else:
                        st.markdown(f"- {v}")
            if indirect:
                st.markdown("**Indirect Speech Acts:**")
                for a in indirect:
                    st.markdown(f"- {a}")
            implicature = inf.get("implicature")
            if implicature:
                st.markdown(f"**Implicature:** {implicature}")

        social = analysis.get("social_dynamics", {})
        if isinstance(social, dict):
            face = _ensure_list(social.get("face_threats"))
            power = social.get("power_relationship", social.get("power_dynamics", ""))
            if face:
                st.markdown("**Face Threats:**")
                for f in face:
                    st.markdown(f"- {f}")
            if power:
                st.markdown(f"**Power Dynamics:** {power}")

        st.markdown(f"**Risk Level:** {risk}")
        if j < len(per_email) - 1:
            st.divider()

    # Thread-level
    thread = pic.get("thread_level", {})
    if thread:
        st.markdown("#### Thread-Level Analysis")
        st.markdown(f"**Tone Trajectory:** {thread.get('tone_trajectory', '—')}")
        st.markdown(f"**Overall Risk:** {thread.get('overall_risk', '—')}")
        st.markdown(f"**Recommended Strategy:** {thread.get('recommended_strategy', '—')}")


def _render_memory_recall(cache_entry, emails):
    recalled = cache_entry.get("recalled", []) if cache_entry else []
    if not recalled:
        st.caption("No recalled emails for this message.")
        return

    # Similarity graph as HTML
    current_subject = (emails[st.session_state.nav_inbox_idx].get("subject") or "Current")[:30]
    nodes_html = (
        f'<div style="text-align:center;margin-bottom:12px">'
        f'<span style="background:#2196F3;color:#fff;padding:4px 12px;'
        f'border-radius:12px;font-size:0.85em">Current: {_esc(current_subject)}</span>'
    )
    for j, r in enumerate(recalled):
        score = r.get("score", 0)
        pct = f"{score:.0%}"
        short_from = str(r.get("from", "?"))[:15]
        nodes_html += (
            f' <span style="color:var(--text-color,#666)">→</span> '
            f'<span style="background:rgba(128,128,128,0.15);padding:4px 12px;'
            f'border-radius:12px;font-size:0.85em">{_esc(short_from)} ({_esc(pct)})</span>'
        )
    nodes_html += "</div>"
    st.markdown(nodes_html, unsafe_allow_html=True)

    # Show recalled emails as cards
    for r in recalled:
        score = r.get("score", 0)
        pct = f"{score:.2f}"
        st.markdown(
            f'<div style="border:1px solid rgba(128,128,128,0.2);border-radius:6px;padding:8px;'
            f'margin-bottom:6px;background:var(--secondary-background-color)">'
            f'<b>{_esc(r.get("from","?"))}</b> ({_esc(str(r.get("date_iso","?"))[:10])}) '
            f'— similarity: <code>{_esc(pct)}</code><br>'
            f'<span style="color:var(--text-color,#666);font-size:0.9em">{_esc(r.get("snippet",""))}</span>'
            f'</div>',
            unsafe_allow_html=True,
        )
        idx = r.get("idx", -1)
        if isinstance(idx, int) and 0 <= idx < len(emails):
            if st.button(f"Jump to email #{idx}", key=f"jump_{idx}"):
                st.session_state.nav_inbox_idx = idx
                st.rerun()

    # Memory context block (expander is OK inside a tab)
    memory_block = cache_entry.get("memory_block", "") if cache_entry else ""
    if memory_block:
        with st.expander("Memory Context Block (injected into PIC)"):
            st.text(memory_block)


#: Draft availability states — three different things that must not read the same.
DRAFT_AVAILABLE = "available"      #: at least one draft is precomputed
DRAFT_SKIPPED_SAFE = "skipped_safe"  #: triaged safe: by rule no reply was drafted
DRAFT_MISSING = "missing"           #: drafts were expected (non-safe risk) but are absent


def draft_state(cache_entry, triage):
    """Classify the A/B drafts of one email from its resolved triage.

    Returns ``(state, cold, scaffolded)``. ``DRAFT_MISSING`` is only reached
    for a non-safe email with nothing stored; a safe email with nothing stored
    was skipped by rule, not lost.
    """
    cache_entry = cache_entry or {}
    cold = cache_entry.get("cold_draft") or None
    scaffolded = cache_entry.get("scaffolded_draft") or None
    if cold or scaffolded:
        return DRAFT_AVAILABLE, cold, scaffolded
    if (triage or {}).get("risk_level") == "safe":
        return DRAFT_SKIPPED_SAFE, None, None
    return DRAFT_MISSING, None, None


def _render_drafts(cache_entry, triage):
    state, cold, scaffolded = draft_state(cache_entry, triage)
    if state == DRAFT_SKIPPED_SAFE:
        st.caption("No draft — triaged safe; by rule no reply was drafted for this email.")
        return
    if state == DRAFT_MISSING:
        st.caption("Drafts expected for this risk level, but none are in the precomputed results.")
        return

    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Cold Draft** (no PIC context)")
        if cold:
            st.text(cold.get("draft_text", "—"))
            st.caption(cold.get("rationale", ""))
        else:
            st.caption("Not precomputed")

    with c2:
        st.markdown("**Scaffolded Draft** (PIC + memory context)")
        if scaffolded:
            st.text(scaffolded.get("draft_text", "—"))
            st.caption(scaffolded.get("rationale", ""))
        else:
            st.caption("Not precomputed")


def _render_draft_critique(cache_entry, emails):
    if _runtime() != RUNTIME_LOCAL_DEV:
        st.caption(
            "Critique and rewrite need live model calls and are available only in "
            "local development (SEMANTICMAIL_RUNTIME=local_dev)."
        )
        return

    pic = cache_entry.get("pic") if cache_entry else None
    selected = st.session_state.nav_inbox_idx
    email_dict = emails[selected]
    triage = cache_entry.get("triage", {}) if cache_entry else {}

    if not pic:
        st.caption("PIC analysis is required for critique and is not precomputed for this email.")
        return

    # User draft textarea
    st.markdown(f"**Write your reply as Jeff Dasovich to {email_dict.get('from','?')}:**")
    draft = st.text_area(
        "Your draft",
        value=st.session_state.user_draft,
        height=150,
        key="draft_input",
        label_visibility="collapsed",
    )

    c1, c2 = st.columns(2)
    with c1:
        if st.button("Ask Agent to Review My Draft", use_container_width=True):
            if not draft.strip():
                st.warning("Please write a draft first.")
            else:
                try:
                    critique = _run_draft_review(email_dict, triage, pic, cache_entry, draft, live=True)
                except LiveCallBlockedError as exc:
                    st.error(str(exc))
                else:
                    st.session_state.critique = critique
                    st.session_state.user_draft = draft

    with c2:
        if st.button("Rewrite to Meet PIC Requirements", use_container_width=True):
            if not draft.strip():
                st.warning("Please write a draft first.")
            else:
                try:
                    rewritten = _run_rewrite(email_dict, triage, pic, cache_entry, draft, live=True)
                except LiveCallBlockedError as exc:
                    st.error(str(exc))
                else:
                    if rewritten:
                        st.session_state.user_draft = rewritten

    # Show critique results
    critique = st.session_state.get("critique")
    if critique:
        _render_critique_results(critique)


def _render_critique_results(critique):
    st.markdown("#### Agent Critique")

    coverage = critique.get("coverage", {})
    if coverage:
        st.markdown("**Open Asks Coverage:**")
        for ask, covered in coverage.items():
            icon = "✅" if covered else "❌"
            st.markdown(f"{icon} `{ask}`")

    tone = critique.get("tone_match", None)
    if tone is not None:
        st.metric("Tone Match", f"{tone:.0%}")

    face = _ensure_list(critique.get("face_threats_handled"))
    if face:
        st.markdown("**Face Threats Handled:**")
        for f in face:
            st.markdown(f"- {f}")

    missing = _ensure_list(critique.get("missing_elements"))
    if missing:
        st.markdown("**Missing Elements:**")
        for m in missing:
            st.markdown(f"- ⚠️ {m}")

    suggestions = _ensure_list(critique.get("suggestions"))
    if suggestions:
        st.markdown("**Suggestions:**")
        for s in suggestions:
            st.markdown(f"- 💡 {s}")


# ---------------------------------------------------------------------------
# LLM calls for Phase 3
# ---------------------------------------------------------------------------

REVIEW_SYSTEM_PROMPT = """\
You are a pragmatic email review agent. Given:
1. The original incoming email
2. The PIC (Pragmatic Inference Chain) analysis
3. The user's draft reply

Produce a critique JSON:
{
  "coverage": {"<open_ask>": true/false, ...},
  "tone_match": 0.0-1.0,
  "face_threats_handled": ["<which face threats the draft addresses>"],
  "missing_elements": ["<what's missing>"],
  "suggestions": ["<specific improvement suggestions>"]
}

Evaluate:
- Does the draft address each open_ask from triage?
- Does the tone match the recommended_strategy from PIC?
- Does it handle the face threats identified in PIC?
- What's missing or could be improved?

Respond with ONLY valid JSON."""


REWRITE_SYSTEM_PROMPT = """\
You are a pragmatic email rewrite agent. Given:
1. The original incoming email
2. The PIC analysis with recommended_strategy
3. The user's draft reply
4. The critique

Rewrite the draft to fully meet PIC requirements while preserving the user's intent.
Output ONLY the rewritten email text (no JSON, no markdown)."""


def _run_draft_review(email_dict, triage, pic, cache_entry, user_draft, live):
    from llm.cache import cached_call_llm

    open_asks = triage.get("open_asks", [])
    recommended = ""
    if pic and "thread_level" in pic:
        recommended = pic["thread_level"].get("recommended_strategy", "")

    user_prompt = (
        f"## Incoming Email\n"
        f"From: {email_dict.get('from','?')}\n"
        f"Subject: {email_dict.get('subject','?')}\n"
        f"Body: {email_dict.get('body','')[:500]}\n\n"
        f"## Open Asks\n{json.dumps(open_asks)}\n\n"
        f"## PIC Recommended Strategy\n{recommended}\n\n"
        f"## User's Draft Reply\n{user_draft}\n"
    )

    raw = cached_call_llm(REVIEW_SYSTEM_PROMPT, user_prompt)
    if raw:
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return {"suggestions": [raw[:200]], "missing_elements": [], "coverage": {}, "tone_match": 0.5, "face_threats_handled": []}
    return {"missing_elements": ["LLM unavailable — critique not generated"], "coverage": {}, "tone_match": 0, "face_threats_handled": [], "suggestions": []}


def _run_rewrite(email_dict, triage, pic, cache_entry, user_draft, live):
    from llm.cache import cached_call_llm

    recommended = ""
    if pic and "thread_level" in pic:
        recommended = pic["thread_level"].get("recommended_strategy", "")

    user_prompt = (
        f"## Incoming Email\n"
        f"From: {email_dict.get('from','?')}\n"
        f"Subject: {email_dict.get('subject','?')}\n"
        f"Body: {email_dict.get('body','')[:500]}\n\n"
        f"## PIC Recommended Strategy\n{recommended}\n\n"
        f"## User's Draft\n{user_draft}\n"
    )

    raw = cached_call_llm(REWRITE_SYSTEM_PROMPT, user_prompt)
    return raw if raw else None


# ---------------------------------------------------------------------------
# Intro panel
# ---------------------------------------------------------------------------

def _render_intro(live_allowed: bool):
    critique_step = (
        "4. In the **Critique** tab, write a one-line reply and ask the agent to review it, then try the rewrite. Compare what the agent adds."
        if live_allowed
        else "4. The **Critique** tab is a local-development feature: it needs live model calls and is switched off in the precomputed demo."
    )
    with st.expander("What is the Inbox Simulator?", expanded=True):
        st.markdown(f"""
**The setup.** You are stepping into the inbox of **Jeff Dasovich**, Director of Government Affairs at Enron, during 2001 — the California energy crisis and the months leading up to Enron's collapse. His mailbox is part of the public Enron corpus. We replay **400 messages** in chronological order, the way they actually arrived on his desk.

**What the agent did for every email — passes you can inspect in the tabs below:**

1. **Triage** — Quick classification: *intent* (request / notification / follow-up / information sharing), *urgency*, *risk level*, and *tone*.

2. **4-Layer PIC** — A pragmatic read. **PIC** = Pragmatic Inference Chain. The agent reads the email through four lenses: literal content, *Gricean* maxim violations (quantity / quality / relevance / manner), *Brown & Levinson* face threats (positive face = belonging; negative face = autonomy), and *Spencer-Oatey* power dynamics.

3. **Memory Recall** — The agent searched Jeff's past correspondence (sent + received, indexed with MiniLM sentence embeddings) for the most semantically similar past emails. The top-3 hits became the *context* injected into the drafting prompt.

4. **Drafts (A/B)** — Two replies side-by-side: a **cold draft** (no PIC, no memory) and a **scaffolded draft** (PIC + memory + tone guidance injected into the prompt). You decide which is better.

5. **Critique** (local development only) — Write your own reply and have the agent check it against the open asks, tone and face threats.

**Risk labels** (left of each email in the inbox):
- 🟢 **safe** — routine, no special handling needed
- 🟡 **caution** — slightly tricky, watch the tone
- 🟠 **warning** — face threats present, draft carefully
- 🔴 **critical** — high stakes (legal, regulatory, layoffs)
- ⚪ — not analysed

**How to explore:**

1. Click an email in the left pane. A 🟠 *warning* or 🔴 *critical* one is where the analysis matters most.
2. Read the body, then walk through the tabs left → right: **Triage → PIC → Memory → Drafts**.
3. Click **Receive Next Email** (top of the reader pane) to advance one message forward in time.
{critique_step}

**What you're looking at.** The question this demo asks is: *does pragmatic analysis + episodic memory change an LLM's reply?* Compare the cold draft and the scaffolded draft on the same email and judge for yourself.
""")


# ---------------------------------------------------------------------------
# Receive next email
# ---------------------------------------------------------------------------

def _render_receive_next(emails):
    remaining = len(emails) - st.session_state.inbox_cursor
    if st.button(
        f"Receive Next Email ({remaining} shown)",
        use_container_width=True,
    ):
        if st.session_state.inbox_cursor > 0:
            st.session_state.inbox_cursor -= 1
            st.session_state._new_email_idx = st.session_state.inbox_cursor
            st.session_state.nav_inbox_idx = st.session_state.inbox_cursor
            st.rerun()


def _render_replay_position_notice(emails):
    """Shown when the window was moved back to show an email selected in the
    Reader layout; the former position can be restored explicitly."""
    before = st.session_state.get("inbox_cursor_before_jump")
    if before is None:
        return
    st.info(
        f"The replay window was moved back to show email #{st.session_state.nav_inbox_idx}, "
        f"the email selected in the Reader view. It used to start at #{before}."
    )
    if st.button("Restore the replay position", key="restore_replay_position"):
        _restore_replay_position(emails)
        st.rerun()


# ---------------------------------------------------------------------------
# Main render
# ---------------------------------------------------------------------------

def render_inbox_simulator():
    live_allowed = _runtime() == RUNTIME_LOCAL_DEV

    emails, triage_map, sim_cache = load_inbox()

    if not emails:
        st.warning("No emails loaded. Run the agent pipeline first.")
        return

    _init_state(emails)

    summary = mailbox_summary(emails)

    # Header bar
    st.markdown(
        '<div style="background:var(--secondary-background-color);'
        'color:var(--text-color);padding:12px 20px;border-radius:8px;margin-bottom:12px">'
        f'<b>Enron Dataset</b> &middot; dasovich-j inbox &middot; '
        f'<b>{summary["count"]}</b> emails, {summary["first"]} to {summary["last"]} &middot; '
        f'viewing as <b>Jeff Dasovich</b></div>',
        unsafe_allow_html=True,
    )

    # Intro panel (full width, above the split-pane)
    _render_intro(live_allowed)

    _render_replay_position_notice(emails)

    selected = st.session_state.nav_inbox_idx
    email_dict = emails[selected]
    cache_entry = sim_cache.get(str(selected), {})
    triage = resolve_triage(cache_entry, triage_map, selected)

    # 2-column layout: inbox list (narrow) | reader + analysis (wide)
    col_list, col_detail = st.columns([2, 5])

    with col_list:
        st.markdown("### Inbox")
        _render_inbox_list(emails, sim_cache, triage_map, selected)

    with col_detail:
        # Receive next email — compact, top-right feel
        _render_receive_next(emails)

        # Email reader pane
        _render_email_reader(email_dict, triage)

        # Agent analysis tabs (tabs CAN contain expanders)
        st.markdown(
            '<div style="border-top:1px solid rgba(128,128,128,0.2);margin:16px 0 8px 0;'
            'font-size:11px;color:var(--text-color);opacity:0.5;text-align:center;letter-spacing:0.1em">'
            'AGENT ANALYSIS</div>',
            unsafe_allow_html=True,
        )

        tab_triage, tab_pic, tab_memory, tab_drafts, tab_critique = st.tabs(
            ["Triage", "4-Layer PIC", "Memory Recall", "Drafts", "Critique"]
        )

        with tab_triage:
            _render_triage(triage)

        with tab_pic:
            _render_pic_analysis(cache_entry)

        with tab_memory:
            _render_memory_recall(cache_entry, emails)

        with tab_drafts:
            _render_drafts(cache_entry, triage)

        with tab_critique:
            _render_draft_critique(cache_entry, emails)
