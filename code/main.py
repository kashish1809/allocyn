"""Allocyn entry point: generate one allocation record per marketing request.

Usage:
    python3 code/main.py                       # scored requests -> ./output.csv
    python3 code/main.py --sample --no-llm     # 37 sample requests
    python3 code/main.py --cases case_01,case_02 --out /tmp/x.csv
    python3 code/main.py --dry-run             # plan LLM calls and tokens per model, no API calls
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from allocyn import config  # noqa: E402
from allocyn.agent import run_case  # noqa: E402
from allocyn.data import load  # noqa: E402
from allocyn.llm import LLM  # noqa: E402
from allocyn.writer import write_rows  # noqa: E402


_ALIASES = {"120b": "openai/gpt-oss-120b", "20b": "openai/gpt-oss-20b", "qwen": "qwen/qwen3.8-27b"}


def _budgets(items: list[str] | None) -> dict[str, int]:
    budgets = dict(config.LLM_BUDGETS)
    for item in items or []:
        name, _, n = item.partition("=")
        budgets[_ALIASES.get(name, name)] = int(n.replace("_", "").replace(",", ""))
    return budgets


def _llm_pass(ds, rows: list[dict], llm: LLM) -> dict:
    """Vision captions, then LLM wording, for flagged cases in value order. Returns a run summary."""
    from allocyn import vision
    from allocyn.enrich import PRIORITY_LABELS, enrich, needs_llm, priority
    from allocyn.llm import MODEL_FALLBACK, MODEL_MAIN

    flagged = [(priority(ds, ds.requests[r["case_id"]], r), i, r) for i, r in enumerate(rows) if needs_llm(r)]
    flagged.sort(key=lambda x: (x[0], x[1]))

    # Vision first, so its budget goes to ads in creative-restriction and test cases before the rest.
    ads: dict[str, int] = {}
    for tier, _, r in flagged:
        if r["_base_ad"]:
            ads[r["_base_ad"]] = min(ads.get(r["_base_ad"], 9), 0 if tier <= 2 else 1)
    vision_summary = {"ads_needing_captions": 0, "cached": 0, "captioned": 0, "no_caption": 0}
    for ad in sorted(ads, key=lambda a: ads[a]):
        before = llm.usage.m(vision.MODEL_VISION).cache_hits
        cap = vision.caption_ad(ds, llm, ad)
        if not ds.ads[ad]["media_paths"]:
            continue
        vision_summary["ads_needing_captions"] += 1
        if llm.usage.m(vision.MODEL_VISION).cache_hits > before:
            vision_summary["cached"] += 1
        elif cap:
            vision_summary["captioned"] += 1
        else:
            vision_summary["no_caption"] += 1

    # 20b is the primary text model; 120b takes the highest-value cases first while its budget lasts.
    # Each model falls back to the other, and to templates when both are used up.
    tiers: dict[str, dict] = {}
    for n, (tier, _, r) in enumerate(flagged, 1):
        rec = enrich(ds, ds.requests[r["case_id"]], r, llm, r["_base_ad"], models=[MODEL_MAIN, MODEL_FALLBACK])
        rec["priority"] = {"tier": tier, "label": PRIORITY_LABELS[tier], "order": n}
        r["_trace"].step("llm", **rec)
        t = tiers.setdefault(PRIORITY_LABELS[tier], {"cases": 0, "llm_wording": 0, "templates": 0, "by_model": {}})
        t["cases"] += 1
        model = (rec.get("meta") or {}).get("model")
        if model:
            t["llm_wording"] += 1
            t["by_model"][model] = t["by_model"].get(model, 0) + 1
        else:
            t["templates"] += 1
        if n % 10 == 0:
            print(f"  {n}/{len(flagged)} flagged cases", file=sys.stderr)
    return {"flagged_cases": len(flagged), "tiers": tiers, "vision": vision_summary}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sample", action="store_true", help="run the sample requests instead of the scored set")
    ap.add_argument("--no-llm", action="store_true", help="deterministic templates only (no model calls)")
    ap.add_argument("--dry-run", action="store_true",
                    help="plan the LLM calls (cache hits, live calls, tokens per model) without calling the API "
                         "or writing output")
    ap.add_argument("--budget", action="append", metavar="MODEL=TOKENS",
                    help="override a per-model token budget for this run (MODEL: 120b, 20b, qwen or a full name)")
    ap.add_argument("--cases", help="comma-separated case_ids to run")
    ap.add_argument("--out", type=Path, help="output CSV path (default: repo-root output.csv)")
    ap.add_argument("--usage", type=Path, help="usage report path (default: code/out/usage.json)")
    ap.add_argument("--traces", type=Path, help="trace directory (default: code/traces, or code/out/traces_sample)")
    args = ap.parse_args(argv)

    ds = load()
    ids = ds.sample_ids if args.sample else ds.scored_ids
    if args.cases:
        wanted = set(args.cases.split(","))
        ids = [c for c in ids if c in wanted] or [c for c in ds.requests if c in wanted]
    out = args.out or (config.CODE_DIR / "out" / "sample_output.csv" if args.sample else config.DEFAULT_OUTPUT)
    trace_dir = args.traces or (config.CODE_DIR / "out" / "traces_sample" if args.sample else config.TRACE_DIR)

    llm = None
    if not args.no_llm:
        llm = LLM(enabled=True, log=lambda m: print(f"  [llm] {m}", file=sys.stderr),
                  budgets=_budgets(args.budget), dry_run=args.dry_run)
        if not llm.enabled:
            print(f"LLM unavailable ({llm.disabled_reason}); using templates", file=sys.stderr)

    # Deterministic pass: every field that is scored on numbers is fixed here, before any model call.
    rows = [run_case(ds, cid) for cid in ids]
    summary = _llm_pass(ds, rows, llm) if llm is not None else {}

    usage_path = args.usage or (config.CODE_DIR / "out" / ("plan.json" if args.dry_run else "usage.json"))
    extra = {"cases": len(ids), "set": "sample" if args.sample else "scored", **summary}
    if args.dry_run:
        llm.write_usage(usage_path, extra)
        _print_plan(llm, summary, usage_path)
        return 0
    for row in rows:
        row["_trace"].write(trace_dir)
    write_rows(rows, out)
    print(f"wrote {len(rows)} rows to {out}; traces in {trace_dir}")
    if llm is None:
        llm = LLM(enabled=False)
    extra["llm_cases"] = sum(1 for r in rows if any(e["step"] == "llm" and e.get("called") for e in r["_trace"].events))
    llm.write_usage(usage_path, extra)
    print(f"usage written to {usage_path}")
    return 0


def _print_plan(llm: LLM, summary: dict, path: Path) -> None:
    u = llm.usage.to_json()
    print(f"DRY RUN (no API calls). Flagged cases: {summary['flagged_cases']}")
    v = summary["vision"]
    print(f"vision: {v['ads_needing_captions']} ads need captions: {v['cached']} cached, "
          f"{v['captioned']} planned live, {v['no_caption']} without caption")
    print(f"{'model':24} {'budget':>8} {'remaining':>9} {'cache hits':>10} {'live calls':>10} "
          f"{'exp. tokens':>11} {'budget skips':>12}")
    for m, b in llm.budget.to_json().items():
        mu = u["models"].get(m, {})
        print(f"{m:24} {b['budget']:>8} {b['remaining'] + b['spent_this_run']:>9} {mu.get('cache_hits', 0):>10} "
              f"{mu.get('planned_calls', 0):>10} {mu.get('planned_tokens', 0):>11} {mu.get('budget_skips', 0):>12}")
    for label, t in summary["tiers"].items():
        print(f"  {label:28} cases {t['cases']:>3}  LLM wording {t['llm_wording']:>3}  templates {t['templates']:>3}  "
              f"{t['by_model']}")
    print(f"plan written to {path}")


if __name__ == "__main__":
    raise SystemExit(main())
