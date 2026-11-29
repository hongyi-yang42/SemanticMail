"""Cache tooling for the precomputed demo.

    python warm_cache.py                 # read-only coverage report (default)
    python warm_cache.py --check --json  # machine-readable coverage
    python warm_cache.py --validate      # validate every cache file under data/cache
    python warm_cache.py --fill-missing  # generate ONLY what is missing (live calls)

The request list comes from ``prompts.requests`` — the same construction the
UI uses — so the keys reported here are, by construction, the keys the UI
looks up. ``--fill-missing`` never overwrites an existing file and requires
``DEEPSEEK_API_KEY`` (and ``OPENROUTER_API_KEY`` for the GPT-OSS baseline).
It opts into live calls by setting ``SEMANTICMAIL_RUNTIME=cli_warmer``; an
explicit value already in the environment is respected, so running it under
``SEMANTICMAIL_RUNTIME=public_demo`` stays blocked.

Exit status: 0 when every request the UI needs is cached, 1 otherwise.
The GPT-OSS baseline is optional and never fails the check.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import subprocess
import sys
from typing import Any, Callable, Optional

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from data.scenario_labels import scenario_label
from data.threads import THREAD_MAP
from llm.cache import (
    CACHE_DIR,
    LiveCallBlockedError,
    RateLimitError,
    _cache_key,
    peek_cached,
)
from prompts.requests import (
    ALL_MODULE_NAMES,
    DRAFT_TIERS,
    ablation_requests,
    baseline_request,
    demo_requests,
    draft_request,
    overview_requests,
    pic_request,
    resolve_draft,
    strategies_request,
)

OPTIONAL_MODULES = ("baseline_gptoss",)
MANDATORY_MODULES = tuple(m for m in ALL_MODULE_NAMES if m not in OPTIONAL_MODULES)

Lookup = Callable[[Any], Optional[str]]


def _lookup(request) -> Optional[str]:
    return peek_cached(request.system_prompt, request.user_prompt, request.temperature, request.model)


def _tracked_cache_files() -> set[str]:
    try:
        out = subprocess.run(
            ["git", "ls-files", "data/cache"], capture_output=True, text=True, check=False,
            cwd=os.path.dirname(os.path.abspath(__file__)),
        ).stdout
    except OSError:
        return set()
    return {os.path.basename(line) for line in out.splitlines() if line.endswith(".json")}


def select_threads(spec: Optional[str]) -> dict[str, dict]:
    """``None``/empty → all threads; otherwise titles containing any of the
    comma-separated fragments."""
    if not spec:
        return dict(THREAD_MAP)
    frags = [f.strip() for f in spec.split(",") if f.strip()]
    return {t: th for t, th in THREAD_MAP.items() if any(f in t for f in frags)}


# ---------------------------------------------------------------------------
# Coverage (read-only)
# ---------------------------------------------------------------------------


def coverage(threads: dict[str, dict], modules: tuple[str, ...] = ALL_MODULE_NAMES) -> dict[str, Any]:
    """Per-thread cache status for each requested module.

    ``draft`` reports both tiers plus ``either``; every other module is
    ``hit`` or ``missing``.
    """
    per_thread: dict[str, dict[str, Any]] = {}
    totals: dict[str, dict[str, int]] = {m: {"hit": 0, "missing": 0} for m in modules}
    draft_tiers = {tier: 0 for tier in DRAFT_TIERS}

    for title, thread in threads.items():
        row: dict[str, Any] = {}
        requests = {r.name: r for r in overview_requests(thread)}
        requests["subtext"] = pic_request(thread)
        requests["simulate"] = strategies_request(thread)
        requests["baseline_gptoss"] = baseline_request(thread)
        for r in ablation_requests(thread):
            requests[r.name] = r

        for module in modules:
            if module == "draft":
                resolved = resolve_draft(thread, _lookup)
                row[module] = {"tier": resolved.tier if resolved else None}
                for tier in DRAFT_TIERS:
                    hit = resolved is not None and resolved.tier == tier
                    row[module][tier] = hit
                    draft_tiers[tier] += int(hit)
                row[module]["either"] = resolved is not None
                totals[module]["hit" if resolved else "missing"] += 1
                continue
            request = requests.get(module)
            if request is None:
                continue
            hit = _lookup(request) is not None
            row[module] = "hit" if hit else "missing"
            totals[module]["hit" if hit else "missing"] += 1
        per_thread[title] = row

    mandatory_ok = all(
        totals[m]["missing"] == 0 for m in MANDATORY_MODULES if m in totals
    )
    return {
        "threads": per_thread,
        "totals": totals,
        "draft_tiers": {tier: {"hit": n, "of": len(threads)} for tier, n in draft_tiers.items()},
        "mandatory_complete": mandatory_ok,
    }


_TIER_SHORT = {"pic_conditioned": "hit:pic", "signal_list_only": "hit:signals"}


def print_report(result: dict[str, Any], modules: tuple[str, ...]) -> None:
    files = glob.glob(os.path.join(CACHE_DIR, "*.json"))
    tracked = _tracked_cache_files()
    print("SemanticMail demo cache coverage (read-only)")
    print(f"cache dir: {CACHE_DIR} — {len(files)} json files, {len(tracked)} tracked\n")

    widths = {m: (14 if m == "draft" else 11) for m in modules}
    header = f"{'scenario':40s} " + " ".join(f"{m[:widths[m]]:{widths[m]}s}" for m in modules)
    print(header)
    print("-" * len(header))
    for title, row in result["threads"].items():
        cells = []
        for m in modules:
            status = row.get(m)
            if m == "draft":
                text = _TIER_SHORT.get(status["tier"], "MISSING")
            else:
                text = "hit" if status == "hit" else "MISSING"
            cells.append(text.ljust(widths[m]))
        print(f"{scenario_label(title)[:40]:40s} " + " ".join(cells))
    print()
    for m in modules:
        t = result["totals"][m]
        note = " (optional)" if m in OPTIONAL_MODULES else ""
        print(f"  {m:22s} {t['hit']:2d}/{t['hit'] + t['missing']:2d}{note}")
    if "draft" in modules:
        print("  draft tiers: " + " · ".join(f"{k} {v['hit']}/{v['of']}" for k, v in result["draft_tiers"].items()))
    print()
    print("mandatory coverage: " + ("complete" if result["mandatory_complete"] else "GAPS"))


# ---------------------------------------------------------------------------
# Validation (read-only)
# ---------------------------------------------------------------------------


def validate_cache_dir() -> list[dict[str, str]]:
    """Envelope + structured validation of every ``*.json`` under CACHE_DIR.

    Returns a list of ``{"file", "problem"}``; empty when everything is
    usable. Envelope problems: unreadable, not JSON, missing/empty ``response``.
    Structured problems are only checked for files whose key matches a known
    demo request (the rest belong to other pipelines).
    """
    known: dict[str, str] = {}
    for thread in THREAD_MAP.values():
        for r in demo_requests(thread, _lookup):
            known[_cache_key(r.system_prompt, r.user_prompt, r.temperature, r.model)] = r.name
        resolved = resolve_draft(thread, _lookup)
        if resolved:
            r = resolved.request
            known[_cache_key(r.system_prompt, r.user_prompt, r.temperature, r.model)] = r.name

    problems: list[dict[str, str]] = []
    for path in sorted(glob.glob(os.path.join(CACHE_DIR, "*.json"))):
        key = os.path.splitext(os.path.basename(path))[0]
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError) as exc:
            problems.append({"file": os.path.basename(path), "problem": f"envelope: {type(exc).__name__}"})
            continue
        response = data.get("response") if isinstance(data, dict) else None
        if not isinstance(response, str) or not response.strip():
            problems.append({"file": os.path.basename(path), "problem": "envelope: missing or empty 'response'"})
            continue
        module = known.get(key)
        if module and module != "baseline_gptoss":
            try:
                json.loads(response)
            except ValueError:
                problems.append({"file": os.path.basename(path), "problem": f"{module}: response is not JSON"})
    return problems


# ---------------------------------------------------------------------------
# Fill missing (live calls — explicit opt-in only)
# ---------------------------------------------------------------------------


def fill_missing(threads: dict[str, dict], modules: tuple[str, ...]) -> dict[str, Any]:
    """Generate every selected module request that has no cache file.
    Existing files are never touched. Returns per-module counts."""
    from llm.cache import cached_call_baseline_llm, cached_call_llm

    stats: dict[str, dict[str, int]] = {m: {"filled": 0, "present": 0, "failed": 0, "blocked": 0} for m in modules}
    for title, thread in threads.items():
        requests = {r.name: r for r in overview_requests(thread)}
        requests["subtext"] = pic_request(thread)
        requests["simulate"] = strategies_request(thread)
        requests["baseline_gptoss"] = baseline_request(thread)
        for r in ablation_requests(thread):
            requests[r.name] = r

        for module in modules:
            if module == "draft":
                # Only the primary (PIC-conditioned) tier is ever generated;
                # the signal-list tier exists solely to recover older caches.
                pic = requests["subtext"]
                pic_raw = _lookup(pic)
                if pic_raw is None:
                    stats[module]["failed"] += 1
                    print(f"  {title}: draft skipped — PIC response not cached")
                    continue
                request = draft_request(thread, pic_raw, DRAFT_TIERS["pic_conditioned"])
            else:
                request = requests.get(module)
            if request is None:
                continue

            if _lookup(request) is not None:
                stats[module]["present"] += 1
                continue
            try:
                if request.model == "baseline_gptoss":
                    cached_call_baseline_llm(
                        request.system_prompt, request.user_prompt, request.temperature, request.model
                    )
                else:
                    cached_call_llm(
                        request.system_prompt, request.user_prompt, request.temperature, request.model
                    )
            except LiveCallBlockedError as exc:
                stats[module]["blocked"] += 1
                print(f"  {title} / {module}: BLOCKED — {exc}")
                return stats
            except RateLimitError as exc:
                stats[module]["blocked"] += 1
                print(f"  {title} / {module}: RATE LIMITED — {exc}")
                return stats
            except Exception as exc:
                stats[module]["failed"] += 1
                print(f"  {title} / {module}: FAILED — {type(exc).__name__}: {exc}")
            else:
                stats[module]["filled"] += 1
                print(f"  {title} / {module}: filled")
    return stats


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main(argv: Optional[list[str]] = None, module_default: Optional[tuple[str, ...]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="read-only coverage report (default)")
    parser.add_argument("--json", action="store_true", help="machine-readable output (with --check)")
    parser.add_argument("--validate", action="store_true", help="validate every cache file (read-only)")
    parser.add_argument("--fill-missing", action="store_true", help="generate ONLY missing entries (live calls)")
    parser.add_argument("--modules", default="", help="comma-separated module names (default: all)")
    parser.add_argument("--threads", default="", help="comma-separated title fragments (default: all)")
    args = parser.parse_args(argv)

    if args.modules:
        modules = tuple(m.strip() for m in args.modules.split(",") if m.strip())
        unknown = [m for m in modules if m not in ALL_MODULE_NAMES]
        if unknown:
            parser.error(f"unknown modules {unknown}; choose from {list(ALL_MODULE_NAMES)}")
    else:
        modules = module_default or ALL_MODULE_NAMES
    threads = select_threads(args.threads)

    if args.validate:
        problems = validate_cache_dir()
        if problems:
            print(f"{len(problems)} unusable cache file(s):")
            for p in problems:
                print(f"  {p['file']}: {p['problem']}")
            return 1
        print("All cache files are usable.")
        return 0

    if args.fill_missing:
        if not os.environ.get("DEEPSEEK_API_KEY") and any(m != "baseline_gptoss" for m in modules):
            print("ERROR: DEEPSEEK_API_KEY not set.")
            return 2
        if "baseline_gptoss" in modules and not os.environ.get("OPENROUTER_API_KEY"):
            print("NOTE: OPENROUTER_API_KEY not set — baseline_gptoss will fail.")
        os.environ.setdefault("SEMANTICMAIL_RUNTIME", "cli_warmer")
        print(f"Filling missing entries for {len(threads)} thread(s) × {len(modules)} module(s)…")
        stats = fill_missing(threads, modules)
        print("\nSummary:")
        for m, s in stats.items():
            print(f"  {m:22s} filled={s['filled']} already present={s['present']} failed={s['failed']} blocked={s['blocked']}")
        return 0 if all(s["failed"] == 0 and s["blocked"] == 0 for s in stats.values()) else 1

    result = coverage(threads, modules)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print_report(result, modules)
    return 0 if result["mandatory_complete"] else 1


if __name__ == "__main__":
    sys.exit(main())
