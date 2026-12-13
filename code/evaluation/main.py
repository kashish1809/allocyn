"""Allocyn evaluator: one verdict per case from evidence retrieval to the recommendation.

Usage:
    python3 code/evaluation/main.py                         # output.csv + code/traces -> evaluation.md, usage_report.md
    python3 code/evaluation/main.py --pred code/out/x.csv --traces code/out/traces_x --out /tmp/eval.md --no-usage
    python3 code/evaluation/main.py --sample --pred code/out/sample_output.csv --traces code/out/traces_sample

Checks 1-13 live in checks.py and are recomputed from the raw dataset (only the
read-only loaders in allocyn.data are shared with the agent). Verdicts:
FAIL = a hard check failed; WARN = something to review; PASS = every check passed.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from allocyn.data import load  # noqa: E402

import checks as C  # noqa: E402
import usage_report  # noqa: E402

CODE_DIR = HERE.parent
REPO = CODE_DIR.parent
RULE_TYPES_TOTAL = 47        # question-rule types in docs/question_rules.md (the agent's catalogue)
INDEPENDENT_RULE_TYPES = 5   # at_most_one, min_evidence, shared_cap, no_partial_blocks, creative_requirement
RUN_NOTES = HERE / "run_notes.md"


def agent_rule_checks(ds, rows: list[dict], ids: list[str]) -> tuple[int, int, list[str]]:
    """Supplementary: the agent-side rule checker (uses the agent's own parser for all rule types)."""
    import rule_checks
    wanted = set(ids)
    bad = []
    n = 0
    for row in rows:
        if row.get("case_id") not in wanted:
            continue
        n += 1
        issues = rule_checks.check_case(ds, row)
        if issues:
            bad.append(f"{row['case_id']}: {issues[0]}")
    return n - len(bad), n, bad


def read_csv(path: Path) -> tuple[list[str], list[dict]]:
    with path.open(encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        return list(reader.fieldnames or []), list(reader)


def read_trace(trace_dir: Path, case_id: str) -> list[dict] | None:
    path = trace_dir / f"{case_id}.jsonl"
    if not path.exists():
        return None
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def key_steps(events: list[dict] | None, llm: dict) -> str:
    if events is None:
        return "no trace"
    by = {e.get("step"): e for e in events}
    parts = []
    rec = (by.get("retrieve") or {}).get("records") or {}
    n = sum(len(v) for v in rec.values() if isinstance(v, list))
    hidden = len((by.get("after_cutoff_excluded") or {}).get("records") or [])
    parts.append(f"retrieved {n} records, {hidden} after cutoff excluded")
    alloc = by.get("allocate") or {}
    if alloc:
        parts.append(f"{alloc.get('mode')} allocation, {len(alloc.get('allocations') or [])} funded, "
                     f"${alloc.get('unallocated', 0):g} unallocated")
    ids = (by.get("comparisons_analyzed") or {}).get("ids") or []
    if ids:
        parts.append(f"analyzed {', '.join(ids)}")
    if (by.get("comparison_proposed") or {}).get("feasibility"):
        parts.append("test feasibility priced")
    if llm.get("called"):
        if llm["templates"]:
            parts.append("LLM: none, template wording")
        else:
            m = (llm["model"] or "").split("/")[-1]
            parts.append(f"LLM {m}{' (cached)' if llm['cached'] else ''}: {', '.join(llm['applied']) or 'nothing applied'}")
    return "; ".join(parts)


def evaluate(ds, rows: list[dict], header: list[str], ids: list[str], trace_dir: Path) -> dict:
    ix = C.Index(ds)
    file_findings: list[str] = []
    if header != C.COLUMNS:
        file_findings.append(f"header {header} != contract {C.COLUMNS}")
    counts = Counter(r.get("case_id") for r in rows)
    missing = [c for c in ids if counts[c] == 0]
    dup = [c for c, n in counts.items() if n > 1]
    extra = [c for c in counts if c not in set(ids)]
    for name, lst in (("missing", missing), ("duplicate", dup), ("unexpected", extra)):
        if lst:
            file_findings.append(f"{len(lst)} {name} case_ids: {', '.join(lst[:10])}")
    by_id = {r["case_id"]: r for r in rows if r.get("case_id") in set(ids)}
    cases = []
    rule_cov: Counter = Counter()
    for cid in ids:
        req = ds.requests[cid]
        row = by_id.get(cid)
        if row is None:
            cases.append({"case_id": cid, "verdict": "FAIL", "findings": [C.Finding(1, C.FAIL, "no output row")],
                          "steps": "", "llm": {"called": False}})
            continue
        p, f = C.parse_row(row)
        f += C.check_budget(req, p)
        f += C.check_eligibility(ds, req, p)
        f += C.check_caps(ds, req, p)
        f += C.check_as_of(ix, req, p)
        f6, f7 = C.check_metrics(ds, req, p)
        f += f6 + f7
        f += C.check_optimality(ds, req, p)
        f += C.check_evidence(ix, req, p)
        f += C.check_comparisons(ds, req, p)
        f += C.check_creative(ds, ix, req, p)
        events = read_trace(trace_dir, cid)
        f += C.check_trace(events, p)
        f13, checked = C.check_question_rules(ds, req, p)
        f += f13
        rule_cov.update(checked)
        llm = C.llm_events(events)
        verdict = "FAIL" if any(x.level == C.FAIL for x in f) else "WARN" if f else "PASS"
        cases.append({"case_id": cid, "verdict": verdict, "findings": f, "steps": key_steps(events, llm), "llm": llm})
    return {"file": file_findings, "cases": cases, "rule_coverage": rule_cov,
            "agent_rules": agent_rule_checks(ds, rows, ids)}


def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def write_markdown(res: dict, out: Path, pred: Path, trace_dir: Path, set_name: str) -> None:
    cases = res["cases"]
    verdicts = Counter(c["verdict"] for c in cases)
    lines = [
        "# Allocyn evaluation",
        "",
        f"- Output evaluated: `{_rel(pred)}` ({len(cases)} {set_name} cases)",
        f"- Traces: `{_rel(trace_dir)}`",
        f"- Generated: {time.strftime('%Y-%m-%d %H:%M %z')} by `python3 code/evaluation/main.py`",
        "- Method: every check is recomputed from the raw dataset tables (`code/evaluation/checks.py`); the "
        "evaluator shares only the read-only loaders with the agent. FAIL = a hard constraint or data mismatch; "
        "WARN = something to review that the evaluator cannot confirm; PASS = every check passed.",
        "",
        "## Summary",
        "",
        "| Verdict | Cases |",
        "|---|---:|",
    ]
    lines += [f"| {v} | {verdicts.get(v, 0)} |" for v in ("PASS", "WARN", "FAIL")]
    lines += ["", "File-level contract: " + ("passed (header, one row per case_id)." if not res["file"]
                                              else "; ".join(res["file"])), ""]
    lines += ["### Checks", "", "| # | Check | What it re-derives | Cases with FAIL | Cases with WARN |",
              "|---:|---|---|---:|---:|"]
    what = {
        1: "Header, case coverage, JSON arrays of objects, required fields and status values",
        2: "Allocations + unallocated = budget; no negative or zero amounts",
        3: "Scope belongs to the case and is eligible; ad is a client campaign ad delivered there by as_of",
        4: "Scope caps, ad limits in force at as_of (reported and effective), remaining capacity",
        5: "No cited record, comparison or confirmed result dated after as_of",
        6: "Spend, outcomes and primary metric from the in-force outcome reports",
        7: "Secondary rate from the in-force reports; meets_limit; funded pairs pass the limit",
        8: "No idle budget or weaker funded pair while a qualifying pair has room (cost and count objectives)",
        9: "Cited IDs exist; funded pairs cite their deliveries, outcome and secondary reports",
        10: "Analyzed IDs and arms; no single-element credit for multi-element tests; test cost/date fields",
        11: "Creative ads are client ads; timestamps are real segments; quoted copy exists; sources cited",
        12: "Trace has retrieval, metrics, allocation and rationale steps; traced allocation = CSV",
        13: "Independently parsed question rules (one booking, minimum evidence, shared caps, blocks, required creative)",
    }
    for n in range(1, 14):
        nf = sum(1 for c in cases if any(x.check == n and x.level == C.FAIL for x in c["findings"]))
        nw = sum(1 for c in cases if any(x.check == n and x.level == C.WARN for x in c["findings"]))
        lines.append(f"| {n} | {C.CHECK_NAMES[n]} | {what[n]} | {nf} | {nw} |")
    cov = res["rule_coverage"]
    ok, n, bad = res["agent_rules"]
    lines += ["", f"Question-rule coverage: check 13 independently covers {INDEPENDENT_RULE_TYPES} of the "
              f"{RULE_TYPES_TOTAL} question-rule types ({sum(cov.values())} rule instances in this run: "
              + (", ".join(f"{k} {v}" for k, v in sorted(cov.items())) or "none") + "). "
              f"The other {RULE_TYPES_TOTAL - INDEPENDENT_RULE_TYPES} types are covered by the agent's own rule checks "
              f"(`code/evaluation/rule_checks.py`, which uses the agent's parser): {ok}/{n} cases respect every "
              "parsed rule" + (f"; failures: {'; '.join(bad[:5])}" if bad else "") + "."]

    llm_cases = [c for c in cases if c["llm"].get("called")]
    cats: Counter = Counter(cat for c in llm_cases for cat in set(c["llm"]["categories"]))
    models: Counter = Counter((c["llm"]["model"] or "templates").split("/")[-1] for c in llm_cases)
    lines += ["", "### LLM wording and validation fallbacks", "",
              f"Cases sent to the LLM layer: {len(llm_cases)}. Wording source: "
              + (", ".join(f"{k} {v}" for k, v in sorted(models.items())) or "none") + ". "
              f"Served from cache: {sum(1 for c in llm_cases if c['llm']['cached'])}.",
              "", "Each rejected LLM field falls back to its template; allocations, metrics, costs and evidence are "
              "never taken from the LLM.", "", "| Validation fallback | Cases |", "|---|---:|"]
    lines += [f"| {k} | {v} |" for k, v in sorted(cats.items(), key=lambda kv: -kv[1])] or ["| none | 0 |"]
    if RUN_NOTES.exists():
        notes = RUN_NOTES.read_text(encoding="utf-8").strip().splitlines()
        body = "\n".join(l for l in notes if not l.startswith("# ")).strip()
        lines += ["", "## Run notes", "", body]
    lines += ["", "## Verdict per case", "", "| case_id | Verdict | Failing checks and reasons | Key trace steps |",
              "|---|---|---|---|"]
    for c in cases:
        if c["findings"]:
            order = sorted(c["findings"], key=lambda x: (x.level != C.FAIL, x.check))
            shown = "; ".join(f"{x.level} {x.label()}: {x.reason}" for x in order[:4])
            if len(order) > 4:
                shown += f"; +{len(order) - 4} more"
        else:
            shown = "all 13 checks passed"
        lines.append(f"| {c['case_id']} | {c['verdict']} | {_cell(shown)} | {_cell(c['steps'])} |")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _rel(p: Path) -> str:
    try:
        return str(p.resolve().relative_to(REPO))
    except ValueError:
        return p.name


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pred", type=Path, default=REPO / "output.csv")
    ap.add_argument("--sample", action="store_true", help="evaluate the sample requests")
    ap.add_argument("--traces", type=Path, default=CODE_DIR / "traces")
    ap.add_argument("--out", type=Path, default=HERE / "evaluation.md")
    ap.add_argument("--usage", type=Path, default=CODE_DIR / "out" / "usage.json")
    ap.add_argument("--usage-out", type=Path, default=HERE / "usage_report.md")
    ap.add_argument("--no-usage", action="store_true", help="skip usage_report.md")
    ap.add_argument("--subset", action="store_true", help="evaluate only the case_ids present in the CSV (dev runs)")
    args = ap.parse_args(argv)

    ds = load()
    ids = ds.sample_ids if args.sample else ds.scored_ids
    header, rows = read_csv(args.pred)
    if args.subset:
        present = {r.get("case_id") for r in rows}
        ids = [c for c in ds.requests if c in present]
    res = evaluate(ds, rows, header, ids, args.traces)
    write_markdown(res, args.out, args.pred, args.traces, "sample" if args.sample else "scored")
    v = Counter(c["verdict"] for c in res["cases"])
    print(f"{len(res['cases'])} cases: PASS {v['PASS']}, WARN {v['WARN']}, FAIL {v['FAIL']} -> {args.out}")
    for line in res["file"]:
        print(f"  file: {line}")
    if not args.no_usage:
        usage_report.write(args.usage, REPO / "cache" / "llm" / "ledger.jsonl", args.usage_out, len(ids))
        print(f"usage report -> {args.usage_out}")
    return 1 if res["file"] or v["FAIL"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
