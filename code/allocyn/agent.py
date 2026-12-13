"""Per-case pipeline: rules, metrics, allocation, comparisons, creative, evidence, rationale, trace."""
from __future__ import annotations

import re

from . import asof as A
from . import comparisons as CMP
from . import creative as CR
from . import evidence as EV
from . import request_parse as RP
from . import templates as T
from .allocate import allocate
from .data import Dataset, id_num
from .metrics import case_pairs, pair_metrics, to_json
from .textmatch import stems
from .trace import Trace, retrieval
from .writer import num


def _base_ad(req: dict, pr: RP.ParsedRequest, plan, metrics, case_ads: list[str]) -> str | None:
    """The ad a proposed test or creative idea builds on."""
    rule = pr.first("test_condition")
    if rule and rule.params["ad_id"] in case_ads:
        return rule.params["ad_id"]
    named = [a for a in re.findall(r"\bad_\d+\b", req["question"]) if a in case_ads]
    if named:
        return named[0]
    if plan.allocations:
        return plan.allocations[0].ad_id
    ranked = sorted((m for m in metrics if m.cost_per_outcome is not None),
                    key=lambda m: (m.cost_per_outcome, id_num(m.ad_id)))
    if ranked:
        return ranked[0].ad_id
    return case_ads[0] if case_ads else None


def _test_condition_met(ds: Dataset, req: dict, pr: RP.ParsedRequest, metrics) -> bool | None:
    """'Recommend a follow-up test for ad_X only if the current cohort has a settled count of zero.'"""
    rule = pr.first("test_condition")
    if not rule:
        return None
    rows = [m for m in metrics if m.ad_id == rule.params["ad_id"]]
    return any(m.primary_status == A.CONFIRMED and m.outcomes == 0 for m in rows)


def _isolating_idea(ds: Dataset, req: dict, comparisons: list[dict]):
    """(base ad, creative idea, extra held-fixed items) for a confounded completed comparison."""
    for c in comparisons:
        if c["status"] != "analyzed" or c["_isolated"] or len(c["varied"]) < 2:
            continue
        passing = [r for r in c["_results"] if r.meets_limit and r.cost_per_outcome is not None]
        if not passing:
            continue
        win = min(passing, key=lambda r: r.cost_per_outcome)
        ad = win.ad_ids[0]
        want = stems(req["question"])
        element = max(c["varied"], key=lambda v: (len(stems(v) & want), -c["varied"].index(v)))
        others = [v for v in c["varied"] if v != element]
        media = ds.ads[ad]["media_paths"]
        rec = {
            "ad_variant_id": ad,
            "element": element,
            "proposed_change": f"Make a version of {ad} that changes only the {element}; keep "
                               f"{', '.join(others)} as in the winning arm.",
            "reference": media[0].rsplit("/", 1)[-1] if media else (CR.copy_lines(ds.ads[ad]) or [""])[0],
            "reason": f"{c['comparison_id']} changed {' and '.join(c['varied'])} together, so it cannot credit "
                      f"the {element} alone.",
            "source_id": c["comparison_id"],
        }
        return ad, rec, others
    return None


def wants_test(pr: RP.ParsedRequest) -> bool:
    return any(pr.has(t) for t in ("creative_or_test_ask", "test_price", "test_slot", "test_date",
                                    "test_design_rules", "test_condition"))


def run_case(ds: Dataset, case_id: str, trace: Trace | None = None, llm=None) -> dict:
    req = ds.requests[case_id]
    tr = trace or Trace(case_id)
    pr = RP.parse(req["question"])
    got, hidden = retrieval(ds, req)
    tr.step("retrieve", records=got)
    tr.step("after_cutoff_excluded", records=hidden)
    tr.step("rules", types=pr.types, unparsed=pr.unparsed)

    pairs = case_pairs(ds, case_id)
    metrics = [pair_metrics(ds, req, ad, scope, pr) for ad, scope in pairs]
    tr.step("metrics", rows=[{"ad_id": m.ad_id, "scope_id": m.scope_id, "spend": m.spend, "outcomes": m.outcomes,
                              "primary_status": m.primary_status, "sec_value": m.sec_value,
                              "sec_status": m.sec_status, "meets_limit": m.meets_limit,
                              "limit_id": m.limit.row["limit_id"] if m.limit.row else None,
                              "notes": m.pending_notes + m.rule_notes} for m in metrics])
    plan = allocate(ds, req, metrics, pr)
    tr.step("allocate", mode=plan.mode,
            allocations=[{"ad_id": a.ad_id, "scope_id": a.scope_id, "usd": a.amount} for a in plan.allocations],
            unallocated=plan.unallocated, excluded={f"{k[0]}@{k[1]}": v for k, v in plan.excluded.items()},
            notes=plan.notes, choice={k: v for k, v in (plan.choice or {}).items() if k != "per_pair"})

    scopes = {s["scope_id"]: s for s in ds.case_scopes(case_id)}
    scope_ids = set(scopes)
    case_ads = sorted({ad for ad, _ in pairs}, key=id_num)

    # Comparisons: completed tests in the case's scopes, then an optional proposed test.
    comparisons, later = CMP.analyzed(ds, req, pr, scope_ids)
    tr.step("comparisons_analyzed", ids=[c["comparison_id"] for c in comparisons], after_cutoff=later)

    delivery_ids = {d["delivery_id"] for sid in scope_ids for d in ds.scope_deliveries(sid)}
    creatives = {a: CR.ad_creative(ds, a, req["as_of"], delivery_ids) for a in case_ads}
    peer_ids = CR.case_peers(ds, req, case_ads) if pr.has("peer_benchmark") else []
    peers = [CR.peer_comparability(ds, req, p, case_ads, scope_ids) for p in peer_ids]
    base = _base_ad(req, pr, plan, metrics, case_ads)
    cond = _test_condition_met(ds, req, pr, metrics)
    recs = CR.recommend(ds, req, pr, base, creatives, peers) if cond is not False else []
    # A completed test that changed several elements: propose a follow-up that isolates one.
    isolate = _isolating_idea(ds, req, comparisons) if wants_test(pr) else None
    extra_held: list[str] = []
    if isolate:
        base, rec, extra_held = isolate
        recs = [rec]
    used_segments = []
    if base and recs and recs[0].get("element") == "video opening":
        c = creatives[base]
        best = c.best_later_segment()
        used_segments = c.segments_through(best) if best else []
    tr.step("creative", base_ad=base, test_condition_met=cond, recommendations=recs, peers=peers,
            segments={a: [{"id": s.segment_id, "window": s.window, "cta_per_100": s.cta_per_100}
                          for s in c.segments] for a, c in creatives.items() if c.segments})

    feas = None
    if wants_test(pr) and cond is not False and base:
        quotes = CMP.test_quotes(ds, req, pr, scope_ids)
        feas = CMP.feasibility(req, pr, quotes, plan.unallocated)
        region = scopes[plan.allocations[0].scope_id]["region"] if plan.allocations else None
        comparisons.append(T.proposed_test(req, base, recs[0] if recs else None, feas, region, extra_held))
        tr.step("comparison_proposed", base_ad=base, feasibility=feas)

    creative_ads = []
    if CR.needs_creative(pr) or pr.has("creative_requirement") or pr.has("completed_comparison"):
        creative_ads = case_ads
    for c in comparisons:
        for r in c.get("_results", []):
            creative_ads += [a for a in r.ad_ids if a not in creative_ads]
    evidence = EV.build(ds, req, plan, metrics, comparisons, recs, peers, feas, used_segments, creative_ads)
    rationale = T.rationale(req, plan, metrics, scopes, comparisons, feas, peers)
    tr.step("rationale", text=rationale)

    allocations = [
        {"ad_variant_id": a.ad_id, "scope": {"scope_id": a.scope_id}, "allocation_usd": num(a.amount)}
        for a in plan.allocations
    ]
    decision_metrics = [to_json(m, req) for m in metrics]
    for row in decision_metrics:
        row["spend_usd"] = num(row["spend_usd"])
    public_cmp = [{k: v for k, v in c.items() if not k.startswith("_")} for c in comparisons]

    result = {
        "case_id": case_id,
        "allocations_json": allocations,
        "unallocated_budget_usd": plan.unallocated,
        "decision_metrics_json": decision_metrics,
        "creative_recommendations_json": recs,
        "comparisons_json": public_cmp,
        "evidence_refs_json": evidence,
        "rationale": rationale,
        "_plan": plan,
        "_rules": pr,
        "_trace": tr,
        "_feasibility": feas,
        "_segments": {a: c.segments for a, c in creatives.items()},
        "_base_ad": base,
    }
    if llm is not None:
        from .enrich import enrich  # LLM wording only; deterministic fields stay as computed above
        rec = enrich(ds, req, result, llm, base)
        tr.step("llm", **rec)
    return result
