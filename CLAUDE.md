# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

SemanticMail is a context-aware email agent that applies linguistic pragmatics to analyze email communication. The core innovation is a 4-layer Pragmatic Inference Chain (PIC) that detects what is *meant* beyond what is *said*, using frameworks from Grice, Brown & Levinson, and Spencer-Oatey. The app analyzes Chinese workplace email scenarios with English-language pragmatic analysis.

## Running the App

```bash
cd email-agent
pip install -r requirements.txt
streamlit run app.py
```

The app opens in the Reader layout; append `?view=classic` for the Classic
interface. Running from the repository root (`streamlit run
email-agent/app.py`) is what picks up the root `.streamlit/config.toml`
(theme, server settings); from inside `email-agent/` Streamlit uses its
defaults.

The app works for demo purposes without API keys thanks to pre-computed cached responses. For live analysis, set `DEEPSEEK_API_KEY` in `email-agent/.env`. Baseline comparison also requires `OPENROUTER_API_KEY`.

There is no CI/CD pipeline; the pytest suite lives in `email-agent/tests/` (see Tests).

## Architecture

The app lives in `email-agent/` and follows a layered architecture:

```
app.py (Streamlit entry: one page config; ?view= picks ONE layout per run)
  → ui/view_state.py (shared reading position: case, page, email — session only)
  → ui/reader.py (Reader layout: Casebook | Replies | Thread detail | Data & methods | Enron inbox)
  → ui/classic.py (Classic layout: sidebar modes; Scenario Explorer has 5 sections)
    → ui/ (section modules + shared components)
      → prompts/ (system prompts + user prompt formatters)
      → prompts/requests.py (canonical request list — defines every cache key the UI uses)
      → llm/ (API clients + cache layer)
        → data/ (demo threads + cached JSON responses)
```

**Dependency flow is strictly one-directional:** UI calls prompts, prompts call LLM clients. No reverse dependencies.

### Prompt Modules (`prompts/`)

Each module follows an identical pattern:
- A `*_SYSTEM_PROMPT` constant with detailed JSON-schema instructions
- A `format_*_user_prompt(thread)` function that serializes thread data
- The LLM is called with `json_object` response format; all responses are parsed as JSON

The core module is `prompts/subtext.py` — it implements the 4-layer PIC analysis (literal → pragmatic inference → social dynamics → risk assessment).

### LLM Caching (`llm/cache.py`)

All LLM calls go through `cached_call_llm()` which uses MD5(system_prompt + user_prompt + temperature + model) as a cache key. Cached responses are stored as JSON files in `data/cache/`. This enables offline demos and deterministic output during presentations. `peek_cached()` is the read-only lookup the UI uses to decide whether a precomputed result exists; a malformed or empty cache file counts as a miss.

### Cache tooling (`warm_cache.py`)

Every request the Scenario Explorer can issue is built in `prompts/requests.py` — by the UI and by the tooling alike, so the keys match by construction. `python warm_cache.py` (or `--check`) prints a read-only coverage report and exits non-zero on gaps; `--validate` checks every cache file; `--fill-missing` is the only mode that makes live calls and never overwrites an existing file. `warm_cache_v2.py` / `warm_cache_ablation.py` are the same tool restricted to one module group. After changing a prompt or temperature, run `--check` to see which keys moved, then `--fill-missing` with approval.

### Demo Data (`data/threads.py`)

Fifteen hardcoded email threads (A–O) in Chinese workplace contexts, each built around specific pragmatic phenomena; Thread O is a true negative. `data/scenario_labels.py` maps each thread title to an English display label. Titles are part of the user prompts (and therefore the cache keys) and must never be edited.

### UI Layer (`ui/`)

Two layouts over the same cases and cache, switched by a tertiary button in
the shared top row (`ui/topbar.py`). The layout is the only thing in the URL:
`?view=reader` (default; absent or unknown values fall back to it) and
`?view=classic`. Everything that makes up the reading position — case, page,
selected email, Enron selection, pasted text, search text — lives in
`st.session_state` under `nav_*` keys (`ui/view_state.py`), never in the URL.
The Reader's page navigation is a row of native buttons (`reader_nav_<page>`;
the open page `type="secondary"` and its label ending in the text marker
"· current" — `reader.nav_label`; Streamlit 1.44 buttons take no
`aria-current`, and the label is what a screen reader announces; the others
`tertiary`; the row wraps below its natural width) — not `st.segmented_control`, which AppTest on the pinned
Streamlit 1.44 cannot serialize for a single-select group (its
`ButtonGroup._widget_state` iterates the value as a list), so any test run
after the first click would raise. Widgets carry layout-specific keys
(`reader_*` / `classic_*`) and are views onto that state: each one is created
after `synced(key, canonical_value)`,
which writes the canonical value into the widget's own copy on every run (a
keyed widget keeps its id across runs, and the browser keeps showing — and
resending — the value it last showed for that id if the server merely
re-creates the widget), so a key unmounted with the other layout can never
override the canonical value. A refresh restores the layout from the URL; a
new tab is a new session and starts on case A.

Reader pages: Casebook (`reader_casebook.py` — titled by the thread's
subject, reply prefixes dropped, or by the case label when the case carries
more than one subject (Thread M), the open email's subject then sitting above
the email; the selected email as From / To / CC / Date rows — CC only when
present, with what changed in the audience since the previous email derived
from the two headers alone (`header_notes`: "added since email 2", "sent
email 3", "was CC on email 3"), full addresses in an "Addresses" popover —
and every span the stored analysis or the author's signal list quotes *and*
that occurs verbatim in that email marked in the text (author-listed pairs
get the full mark, model-only quotes a dotted underline); beside it, the
paired earlier wording, how this email stands to the one before it
(`relation_text`: a different subject is "New subject · sent … after email
N, which it does not answer", never a reply), the response times computed
from the dates (`timing_lines`: request → first reply, follow-up → reply,
per subject; 0 days shown as 0, a missing date as unknown; each line opens
the email the wait started from), the primary button naming the email the
drafts answer ("Compare replies to email 5 →" when the reader is on an
earlier one), then the whole thread as rows with the open one marked — the
rows are also how the reader moves between emails; below, the stored reading
of that email brief first (risk, tone, what it says, what it may mean, the
signals quoting back to the marks) with the full analysis, the thread-level
read and the author notes behind expanders. Every block carries a kind label
from `components.kind_label` — original email / model interpretation /
author notes / verified note — so the three sources are told apart; below
752px the notes stack under the email in the same order), Replies
(`reader_replies.py` — the email the drafts answer (`reply_target`: the
last one, the draft prompt's convention) named with number, subject, sender
and a verbatim line of it, "View email N" opening it in the Casebook and
"Back to the email" returning to the email the reader was on; one line on
how the drafts were generated with the full conditions behind "Generation
details"; the two drafts from one request at the same level, tier read
through `resolve_draft`; a draft checked by hand carries a `VERIFIED_NOTES`
entry — the claims marked in the draft and listed with the original wording
they were checked against, only while they occur verbatim in the cached
text; the screen width picks what shows: both drafts side by side when wide,
a Literal / Context-aware switcher and the chosen draft when narrow — all
blocks rendered from one resolution and the inapplicable ones hidden by
media queries in `ui/styles.py`; on a wide screen the reader's "Both drafts
/ One at a time" choice (hidden when narrow) can bring the switcher there
too; the GPT-OSS baseline, the full analysis of the target email and the
author notes behind expanders, the baseline only when cached),
Thread detail (`reader_detail.py` — the actions first: "Compare replies to
email N" and "Back to the email"; then the last email as a fact from the
thread, then what the three overview modules extracted: status (summary
module), the deadlines the emails mention (task-extraction module) each
verified against the emails — `deadline_evidence` finds the email whose body
contains the date as written and offers "View email N", or says it was not
found — and what is still open; the intent / tasks / summary modules behind
expanders, the task table naming the email each task was taken from; then
the three reply strategies through `render_strategies`. Classic's
`render_overview_modules` is untouched), Data & methods (`reader_methods.py`
— a sub-page button row; "Three prompting conditions" is about the case and
shows `render_ablation_table`: one observation sentence, an aligned HTML
table (metric per row, condition per column — risk pill, signal count with
its violations + acts composition, tone trajectory, key observation; a
missing result and a zero said differently), then per-condition expanders;
"Mailbox data" is about the whole snapshot, has no case header and is
rendered by `reader_mailbox.py`: counts computed at run time from
`memory/*.json` each with its own artifact and denominator (mailbox 401 /
triage 401 / simulator entries 400 are different sets), one distribution
answering "how much of the mailbox needs a careful reply?", then contacts,
the obligation ledger and the pipeline details behind expanders; Classic
keeps its cards and its Real Data Dashboard), Enron inbox (`reader_inbox.py`
— results beside the reading area, stacked on a narrow screen; search by
subject, risk filter, sort control, and one native row button per email
whose Markdown label leads with the bold subject and ends with the original
index, and whose key carries it too; the open email *is* the selected row
(outlined, `▶`), so nothing can detach the detail from the row; when a
search removes the open email from the results the detail gives way to
"Select a result to open it" with the open position kept (`nav_inbox_idx`
untouched), so clearing the filter or the Classic replay brings it back;
the unfiltered list is capped at `MAX_ROWS`).

Classic (`classic.py`) keeps the pre-Reader interface: Scenario Explorer
sections in sidebar order — PIC Analysis (default; `subtext_tab.py`, each
email shown beside its analysis, aligned by `email_index`), Reply Comparison
(`draft_tab.py`), Reply Strategies (`simulator_tab.py`), Thread Overview
(`overview_tab.py`), Ablation (`ablation_tab.py`) — plus the Inbox Simulator
(`inbox_simulator.py`; its `resolve_triage` / `draft_state` helpers are the
single source for triage and draft availability, shared with the Reader) and
the Real Data Dashboard (`real_data_tab.py`). In `public_demo` every page
renders cached results and shows no generate control; `local_dev` offers a
Generate button on a cache miss. Shared components live in `ui/components.py`;
`ui/styles.py` holds only the few CSS rules native widgets cannot express
(header clearance, wrapped email text, highlight marks, per-container minimum
column widths that let a `st.container(key=...)` column row wrap on narrow
screens — Streamlit columns never stack on their own — and the narrow-screen
rules that wrap below that threshold: which Replies layout is shown, and where
the Casebook's thread-so-far sits).

## Key Conventions

- All LLM responses must be valid JSON — prompt templates enforce structured output via `json_object` mode
- Temperature is kept low (0.3–0.5) for consistent analysis results
- Risk levels use a fixed vocabulary: safe, caution, warning, critical
- Demo emails are Chinese; analysis output is English
- The `baseline_client.py` uses OpenRouter; `client.py` uses DeepSeek directly — both use the OpenAI SDK interface

## Runtime Modes (live-call authorization)

Live (billable) LLM calls are gated by the `SEMANTICMAIL_RUNTIME` env var.
The system is **fail-closed**: unset or unknown values block live calls.

| Value | Behavior on cache miss |
|---|---|
| `public_demo` | Raises `LiveCallBlockedError` — cache-only operation |
| `local_dev` | Live call allowed, subject to per-session cap (default 20) |
| `cli_warmer` | Live call allowed, no cap (used by offline warmers) |
| **unset / unknown** | Same as `public_demo` — fail closed |

- The public deployment must set `SEMANTICMAIL_RUNTIME = "public_demo"` in `.streamlit/secrets.toml`.
- For local dev: `export SEMANTICMAIL_RUNTIME=local_dev` before `streamlit run`.
- CLI warmers (`batch_cache_fill.py`, `run_agent.py`) set
  `SEMANTICMAIL_RUNTIME=cli_warmer` inside their `if __name__ == "__main__":`
  block — so importing them as modules does NOT authorize live calls.
  `warm_cache.py` (and its `warm_cache_v2.py` / `warm_cache_ablation.py`
  wrappers) is read-only by default and only opts into `cli_warmer` when run
  with `--fill-missing`; an explicit `SEMANTICMAIL_RUNTIME` already in the
  environment is respected.

### Per-session rate limit

`local_dev` mode enforces a per-browser-session cap of 20 live calls via
`st.session_state["_live_llm_calls"]`. Override with the
`SEMANTICMAIL_RATE_LIMIT` env var. This is **runaway protection for a single
session**, not a global cost ceiling — concurrent clients and new sessions
are not constrained.

### Paste mode

"Paste your own email…" is an option of the case selector only when
`SEMANTICMAIL_RUNTIME=local_dev` (the Classic sidebar's "Scenario" and the
Reader's "Choose case"); the pasted text is kept in the session and shared
by both layouts. The public demo is cache-only and does not expose ad-hoc
email analysis.

### Tests

`email-agent/tests/` contains pytest tests (mocked at the `call_llm` /
`call_baseline_llm` boundary, NOT at the OpenAI client):

- `test_runtime_guards.py` — cache-hit no-network, public_demo/unset/unknown
  block-on-miss, local_dev calls-network-once, cli_warmer bypass, baseline
  routing, rate-limit cap, `peek_cached` read-only, malformed-file-is-a-miss,
  default load (Reader Casebook from cache, zero calls, no Generate control),
  the same for `?view=classic` (PIC Analysis), public_demo cache-miss states
  in both layouts, local_dev Generate only on a miss.
- `test_demo_coverage.py` — the pytest mirror of `warm_cache.py --check`:
  every mandatory request cached for every thread, plus AppTest passes over
  all 15 scenarios × 5 Classic sections and × 4 Reader pages, and the Reader's
  Enron inbox search, with the model clients patched to raise (any call fails
  the test on the spot). Uses the real `data/cache/` and `memory/`, so it
  fails when a prompt change moves a cache key.
- `test_presentation.py` — label vocabularies (risk vs urgency vs strategy
  risk), HTML escaping, scenario-label round trip, PIC alignment by
  `email_index`, empty/malformed strategies and drafts, draft-tier resolution.
- `test_views.py` — the `?view=` rules, switch buttons touching only that
  parameter, the reading position travelling across layouts (case O → Replies
  → Classic Reply Comparison → Reader; A opens on the professor's email),
  verbatim/data-driven highlights, the computed relation and timing lines
  (Thread M's 1 / 8 / 2 days, "New subject" for email 3), the CC rows and
  header notes (Thread G), the reply target ("Compare replies to email 5",
  "View email 5", "Back to the email" restoring the reading position), the
  verified notes (only where the claim is verbatim in the cached draft),
  generation conditions per cached tier and the optional baseline, the
  Thread detail's deadline evidence ("February 15, 2026 … as written in
  email 3"), the aligned conditions table (and its observation sentence: per
  metric only the conditions that returned it, a single tone sequence never
  called agreement, a missing condition named, a real 0 kept), the CC notes
  bound to the recipient they were derived from (Blair already on CC, "Blair,
  Drew" next → only Drew added, either order), the current-page marker on
  the open navigation button, the mailbox counts with their
  denominators, Enron row → original
  index under every sort (the marker follows the email through a re-sort),
  the placeholder when a search removes the open email (and that the
  position survives for the Classic replay), the three integrity states, the
  shared triage fallback (#365), the replay-window handling, and the
  local_dev paste flow. AppTest elements must be re-fetched after every `.run()`; `find(at,
  kind, key=...)` in `conftest.py` does that by widget key, and
  `click_nav` / `click_methods_tab` / `open_email` open a page, a Data &
  methods sub-page or an email the way a reader does.

```
cd email-agent
pytest tests/ -v
```

See `docs/incidents/2026-07-public-demo-cost-leak.md` for the production
incident that motivated this layering.
