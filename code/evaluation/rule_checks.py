"""Evaluator check 13: every parsed question rule is respected by the output.

Usage: python3 code/evaluation/rule_checks.py [--pred output.csv] [--sample]

Each check reads the allocation from the CSV and re-derives what the rule allows
from the raw data. Violations name the case, the rule and the offending row.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from allocyn import config  # noqa: E402
from allocyn import request_parse as RP  # noqa: E402
from allocyn.data import load  # noqa: E402
from allocyn.metrics import other_metric_snapshot, pair_metrics  # noqa: E402
from allocyn.textmatch import best_match  # noqa: E402


def check_case(ds, row: dict) -> list[str]:
    cid = row["case_id"]
    req = ds.requests[cid]
    pr = RP.parse(req["question"])
    allocs = json.loads(row["allocations_json"])
    issues: list[str] = []
    funded = [(a["ad_variant_id"], a["scope"]["scope_id"], a["allocation_usd"]) for a in allocs]
    metrics = {(ad, sid): pair_metrics(ds, req, ad, sid, pr) for ad, sid, _ in funded}

    rule = pr.first("min_evidence")
    if rule:
        for (ad, sid), m in metrics.items():
            if (m.outcomes or 0) < rule.params["min_outcomes"]:
                issues.append(f"min_evidence: {ad}@{sid} has {m.outcomes} < {rule.params['min_outcomes']}")

    for g in RP.shared_caps(pr, req["as_of"]):
        total = sum(amt for ad, _, amt in funded if ad in g["ads"])
        if total > g["cap_usd"] + 1e-9:
            issues.append(f"shared_cap: {'+'.join(g['ads'])} total ${total} > ${g['cap_usd']:g}")

    if RP.bundle_options(pr) is None and RP.single_choice(pr) and len(funded) > 1:
        issues.append(f"at_most_one_option: {len(funded)} bookings funded")

    if pr.has("positive_net_only") and funded:
        for (ad, sid), m in metrics.items():
            if m.unit_value is None or m.outcomes is None:
                issues.append(f"positive_net_only: {ad}@{sid} has no value terms")

    rule = pr.first("creative_requirement")
    if rule and funded:
        ads = [ds.ads[a] for a in sorted({ad for ad, _ in _case_pairs(ds, cid)})]
        best, _ = best_match(rule.params["phrase"], ads)
        if len(best) == 1:
            for ad, sid, _ in funded:
                if ad not in best:
                    issues.append(f"creative_requirement: {ad}@{sid} funded, required creative is {best[0]}")

    for rule in pr.of("second_check"):
        for (ad, sid), m in metrics.items():
            names = {r["metric"] for d in m.delivery_ids for r in ds.secondary_by_delivery[d]} - {req["secondary_metric"]}
            ok = False
            for n in names:
                snap = other_metric_snapshot(ds, req, m, n)
                if snap["status"] == "confirmed" and snap["numerator"] == rule.params["required_value"]:
                    ok = True
            if not ok:
                issues.append(f"second_check: {ad}@{sid} lacks a confirmed {rule.params['metric_hint']} of "
                              f"{int(rule.params['required_value'])}")

    for (ad, sid), m in metrics.items():
        if m.meets_limit is not True:
            issues.append(f"secondary: {ad}@{sid} funded with meets_limit={m.meets_limit}")
    issues += _creative_checks(ds, req, row) + _comparison_checks(ds, req, row)
    return issues


_WINDOW = re.compile(r"^(\d{2}):(\d{2})(?:\.(\d{1,3}))?–(\d{2}):(\d{2})(?:\.(\d{1,3}))?$")


def _ms(m, i: int) -> int:
    frac = (m.group(i + 2) or "").ljust(3, "0")
    return (int(m.group(i)) * 60 + int(m.group(i + 1))) * 1000 + int(frac or 0)


def _creative_checks(ds, req, row) -> list[str]:
    """Every timestamp reference must be a real segment of that ad's video, visible at as_of."""
    out = []
    segs = {s["segment_report_id"]: s for v in ds.segments_by_delivery.values() for s in v}
    for rec in json.loads(row["creative_recommendations_json"]):
        ad, ref = rec.get("ad_variant_id"), rec.get("reference") or ""
        m = _WINDOW.match(ref)
        if not m:
            continue
        start, end = _ms(m, 1), _ms(m, 4)
        ok = any(ds.deliveries[s["delivery_id"]]["ad_id"] == ad and s["segment_start_ms"] == start
                 and s["segment_end_ms"] == end and s["reported_on"] <= req["as_of"] for s in segs.values())
        if not ok:
            out.append(f"creative: {ad} reference {ref} is not a segment of its video")
        sid = rec.get("source_id")
        if sid and sid.startswith("video-segment") and (sid not in segs or ds.deliveries[segs[sid]["delivery_id"]]["ad_id"] != ad):
            out.append(f"creative: {sid} does not belong to {ad}")
    return out


def _comparison_checks(ds, req, row) -> list[str]:
    out = []
    unalloc = float(row["unallocated_budget_usd"])
    for c in json.loads(row["comparisons_json"]):
        for k in ("arms", "varied", "held_fixed"):
            if not isinstance(c.get(k), list) or not all(isinstance(x, str) for x in c[k]):
                out.append(f"comparison: {k} is not a list of strings")
        if c["status"] == "analyzed":
            rows = ds.ab_by_comparison.get(c["comparison_id"], [])
            if not rows:
                out.append(f"comparison: {c['comparison_id']} does not exist")
            elif any(r["reported_on"] > req["as_of"] for r in rows):
                out.append(f"comparison: {c['comparison_id']} reported after as_of")
            elif sorted(c["arms"]) != sorted({r["arm_id"] for r in rows}):
                out.append(f"comparison: arms {c['arms']} differ from the record")
        elif c["status"] == "proposed":
            if c.get("comparison_id") is not None or not c.get("decision_rule"):
                out.append("comparison: proposed test needs a null id and a decision_rule")
            if "estimated_cost_usd" in c:
                if abs(float(c["available_for_test_usd"]) - unalloc) > 0.01:
                    out.append(f"comparison: available_for_test_usd {c['available_for_test_usd']} != unallocated {unalloc}")
                if c["fits_budget"] != (float(c["estimated_cost_usd"]) <= float(c["available_for_test_usd"]) + 1e-9):
                    out.append("comparison: fits_budget inconsistent with cost and balance")
    return out


def _case_pairs(ds, cid):
    from allocyn.metrics import case_pairs
    return case_pairs(ds, cid)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pred", type=Path)
    ap.add_argument("--sample", action="store_true")
    args = ap.parse_args(argv)
    pred = args.pred or (config.CODE_DIR / "out" / "sample_output.csv" if args.sample else config.DEFAULT_OUTPUT)

    ds = load()
    with pred.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    bad = 0
    for row in rows:
        issues = check_case(ds, row)
        if issues:
            bad += 1
            print(f"{row['case_id']}:")
            for i in issues:
                print(f"  - {i}")
    print(f"rule check: {len(rows) - bad}/{len(rows)} cases respect every parsed rule")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
