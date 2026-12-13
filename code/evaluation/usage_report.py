"""Write evaluation/usage_report.md from the run's usage JSON and the token ledger.

Usage: python3 code/evaluation/usage_report.py [--usage code/out/usage.json] [--out code/evaluation/usage_report.md]

Two views of tokens:
- Run accounting (code/out/usage.json): the final run's model calls. A cache hit reuses an
  earlier live call; its original prompt/completion counts are stored in the cache entry and
  counted here once per use, so the totals describe every model call behind output.csv.
- Ledger (cache/llm/ledger.jsonl): every live call the budget-aware runs actually sent,
  including truncated or invalid replies that were discarded, by day.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent

PROVIDER = "Groq (OpenAI-compatible chat completions API)"
PRICE_SOURCE = ("Groq model list, https://console.groq.com/docs/models, column \"Price per 1M tokens\", "
                "read 2026-12-13 (the page shows no as-of date and no separate image price)")
# USD per 1M tokens: (input, output)
PRICES = {
    "openai/gpt-oss-120b": (0.33, 0.71),
    "openai/gpt-oss-20b": (0.17, 0.36),
    "qwen/qwen3.8-27b": (0.80, 4.00),
}
ROLE = {
    "openai/gpt-oss-120b": "creative and test wording, highest-value cases first",
    "openai/gpt-oss-20b": "creative and test wording, primary for this run and fallback for 120b",
    "qwen/qwen3.8-27b": "image and video keyframe captions (vision)",
}


def cost(model: str, tin: int, tout: int) -> float:
    pin, pout = PRICES.get(model, (0.0, 0.0))
    return tin / 1e6 * pin + tout / 1e6 * pout


def _ledger(path: Path) -> dict[tuple[str, str], dict]:
    out: dict[tuple[str, str], dict] = {}
    if not path.exists():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            continue
        d = out.setdefault((e["day"], e["model"]), {"calls": 0, "tokens": 0, "discarded": 0})
        d["calls"] += 1
        d["tokens"] += int(e.get("tokens", 0))
        d["discarded"] += 0 if e.get("ok", True) else 1
    return out


def write(usage_path: Path, ledger_path: Path, out: Path, n_requests: int | None = None) -> None:
    u = json.loads(usage_path.read_text(encoding="utf-8")) if usage_path.exists() else {"models": {}}
    n = n_requests or u.get("cases") or 500
    dry = bool(u.get("dry_run"))
    lines = ["# Token usage and cost", ""]
    if dry:
        lines += ["> **Plan only.** This report was written from a `--dry-run` plan, not from a real run. "
                  "Calls and tokens below are the planner's expectations.", ""]
    lines += [
        f"- Run: `python3 code/main.py` on the {u.get('set', 'scored')} set, {n} requests "
        f"({u.get('flagged_cases', u.get('llm_cases', 'n/a'))} needed LLM wording).",
        f"- Source: `{_rel(usage_path)}`" + (f" and `{_rel(ledger_path)}`" if ledger_path.exists() else "") + ".",
        f"- Provider: {PROVIDER}.",
        f"- Generated: {time.strftime('%Y-%m-%d %H:%M %z')}.",
        "",
        "## Per model (calls behind output.csv)",
        "",
        "A cached call is an earlier live call reused from `cache/llm/`; its original token counts are "
        "counted once per use. Live calls are the ones this run sent; cached calls were sent live by earlier "
        "runs, and the ledger section below lists every live call the budget-aware runs sent.",
        "",
        "| Provider | Model | Role | Live calls | Cached calls | Input tokens | Output tokens | Total tokens | Est. cost (USD) |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    tot = {"live": 0, "cached": 0, "in": 0, "out": 0, "cost": 0.0}
    for model, m in sorted(u.get("models", {}).items()):
        if dry:
            live, cached = m.get("planned_calls", 0), m.get("cache_hits", 0)
            tin = m.get("planned_tokens", 0) + m.get("cached_input_tokens", 0)
            tout = m.get("cached_output_tokens", 0)
        else:
            live, cached = m.get("live_calls", 0), m.get("cache_hits", 0)
            tin = m.get("input_tokens", 0) + m.get("cached_input_tokens", 0)
            tout = m.get("output_tokens", 0) + m.get("cached_output_tokens", 0)
        c = cost(model, tin, tout)
        tot["live"] += live
        tot["cached"] += cached
        tot["in"] += tin
        tot["out"] += tout
        tot["cost"] += c
        lines.append(f"| Groq | `{model}` | {ROLE.get(model, '')} | {live} | {cached} | {tin:,} | {tout:,} | "
                     f"{tin + tout:,} | {c:.4f} |")
    total = tot["in"] + tot["out"]
    lines.append(f"| **Total** | | | **{tot['live']}** | **{tot['cached']}** | **{tot['in']:,}** | **{tot['out']:,}** | "
                 f"**{total:,}** | **{tot['cost']:.4f}** |")
    lines += [
        "",
        "## Totals per request",
        "",
        "| Measure | Value |",
        "|---|---:|",
        f"| Requests in the run | {n} |",
        f"| Model calls (live + cached) | {tot['live'] + tot['cached']} |",
        f"| Total tokens | {total:,} |",
        f"| Average tokens per request (total / {n}) | {total / n:,.1f} |",
        f"| Actual cost (Groq free tier) | $0.00 |",
        f"| Estimated cost at list prices | ${tot['cost']:.4f} |",
        f"| Estimated cost per request (/ {n}) | ${tot['cost'] / n:.6f} |",
        "",
        "Most requests need no model call: allocations, metrics, limits, comparisons and evidence are computed "
        "in Python. Only cases that need creative or test wording call a text model, and repeated questions "
        "share one cached call.",
        "",
        "## Prices used for the estimate",
        "",
        f"Source: {PRICE_SOURCE}. The run itself used the free tier, so nothing was billed.",
        "",
        "| Model | Input, USD per 1M tokens | Output, USD per 1M tokens |",
        "|---|---:|---:|",
    ]
    lines += [f"| `{m}` | {p[0]:.2f} | {p[1]:.2f} |" for m, p in PRICES.items()]
    led = _ledger(ledger_path)
    if led:
        lines += ["", "## Live calls actually sent (ledger)", "",
                  "Every live call made by the budget-aware runs, including replies that were truncated or "
                  "invalid and discarded (those fell back to the other model or to templates).", "",
                  "| Day | Model | Calls | Discarded | Tokens | Est. cost (USD) |", "|---|---|---:|---:|---:|---:|"]
        for (day, model), d in sorted(led.items()):
            pin, pout = PRICES.get(model, (0, 0))
            est = d["tokens"] / 1e6 * max(pin, pout)   # ledger has no in/out split: upper bound
            lines.append(f"| {day} | `{model}` | {d['calls']} | {d['discarded']} | {d['tokens']:,} | ≤{est:.4f} |")
    b = u.get("budgets") or {}
    if b:
        lines += ["", "## Run budgets", "", "| Model | Budget | Spent before run | Spent this run | Remaining |",
                  "|---|---:|---:|---:|---:|"]
        for model, x in b.items():
            lines.append(f"| `{model}` | {x['budget']:,} | {x['spent_before_run']:,} | {x['spent_this_run']:,} | "
                         f"{x['remaining']:,} |")
    tiers = u.get("tiers") or {}
    if tiers:
        lines += ["", "## Wording source by case priority", "", "| Priority | Cases | LLM wording | Templates | By model |",
                  "|---|---:|---:|---:|---|"]
        for label, t in tiers.items():
            bm = ", ".join(f"{k.split('/')[-1]} {v}" for k, v in t["by_model"].items()) or "-"
            lines.append(f"| {label} | {t['cases']} | {t['llm_wording']} | {t['templates']} | {bm} |")
    lines += ["", "No API keys, organization IDs or other credentials appear in this report or in the usage files."]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _rel(p: Path) -> str:
    try:
        return str(p.resolve().relative_to(REPO))
    except ValueError:
        return p.name


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--usage", type=Path, default=REPO / "code" / "out" / "usage.json")
    ap.add_argument("--ledger", type=Path, default=REPO / "cache" / "llm" / "ledger.jsonl")
    ap.add_argument("--out", type=Path, default=HERE / "usage_report.md")
    ap.add_argument("--requests", type=int, help="requests in the run (default: from the usage file)")
    args = ap.parse_args(argv)
    write(args.usage, args.ledger, args.out, args.requests)
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
