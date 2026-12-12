"""Per-case pipeline: question rules, deterministic metrics and allocation.

Comparisons, creative recommendations, full evidence notes and the rationale
text are filled in by later phases; Phase 1 emits minimal, contract-valid values.
"""
from __future__ import annotations

from . import request_parse as RP
from .allocate import allocate
from .data import Dataset
from .metrics import case_pairs, pair_metrics, to_json
from .writer import num


def run_case(ds: Dataset, case_id: str) -> dict:
    req = ds.requests[case_id]
    pr = RP.parse(req["question"])
    metrics = [pair_metrics(ds, req, ad, scope, pr) for ad, scope in case_pairs(ds, case_id)]
    plan = allocate(ds, req, metrics, pr)

    allocations = [
        {"ad_variant_id": a.ad_id, "scope": {"scope_id": a.scope_id}, "allocation_usd": num(a.amount)}
        for a in plan.allocations
    ]
    decision_metrics = [to_json(m, req) for m in metrics]
    for row in decision_metrics:
        row["spend_usd"] = num(row["spend_usd"])

    # Phase 1 evidence: the request plus the records behind each funded pair.
    by_pair = {(m.ad_id, m.scope_id): m for m in metrics}
    evidence = [{"source_id": case_id, "detail": f"Budget ${num(req['budget_usd'])}; "
                 f"{req['secondary_metric']} {req['secondary_operator']} {num(req['secondary_limit_pct'])}%"}]
    for a in plan.allocations:
        m = by_pair[(a.ad_id, a.scope_id)]
        evidence.append({"source_id": a.scope_id, "detail": f"Eligible scope for {a.ad_id}"})
        for d in m.delivery_ids:
            evidence.append({"source_id": d, "detail": f"{a.ad_id} delivery in {a.scope_id}"})
        for rid in m.outcome_report_ids:
            evidence.append({"source_id": rid, "detail": f"Qualifying outcomes for {a.ad_id} in {a.scope_id}"})
        for rid in m.secondary_report_ids:
            evidence.append({"source_id": rid, "detail": f"{req['secondary_metric']} for {a.ad_id} in {a.scope_id}"})
        if m.limit.row:
            evidence.append({"source_id": m.limit.row["limit_id"], "detail": f"Ad limit in force for {a.ad_id}"})

    funded = ", ".join(f"{a.ad_id} in {a.scope_id} (${num(a.amount)})" for a in plan.allocations)
    rationale = (f"Fund {funded}; ${num(plan.unallocated)} stays unallocated."
                 if plan.allocations else
                 f"No eligible ad has a confirmed result that meets the {req['secondary_metric']} limit; "
                 f"hold the ${num(plan.unallocated)}.")

    return {
        "case_id": case_id,
        "allocations_json": allocations,
        "unallocated_budget_usd": plan.unallocated,
        "decision_metrics_json": decision_metrics,
        "creative_recommendations_json": [],
        "comparisons_json": [],
        "evidence_refs_json": evidence,
        "rationale": rationale,
        "_plan": plan,
        "_rules": pr,
    }
