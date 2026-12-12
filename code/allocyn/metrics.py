"""Per (ad, scope) primary and secondary metrics at the as_of cutoff."""
from __future__ import annotations

from dataclasses import dataclass, field

from . import asof as A
from . import config
from .data import Dataset
from .limits import LimitInForce, resolve
from . import request_parse as RP


@dataclass
class PairMetrics:
    ad_id: str
    scope_id: str
    delivery_ids: list[str]
    spend: float
    outcomes: int | None
    primary_status: str
    primary_value: float | None
    cost_per_outcome: float | None
    net_value: float | None
    net_per_dollar: float | None
    unit_value: float | None
    sec_numerator: int | None
    sec_denominator: int | None
    sec_value: float | None
    sec_status: str
    meets_limit: bool | None
    limit: LimitInForce
    outcome_report_ids: list[str] = field(default_factory=list)
    secondary_report_ids: list[str] = field(default_factory=list)
    pending_notes: list[str] = field(default_factory=list)  # e.g. reports that arrive after cutoff
    worst_case: dict | None = None   # bounds for a pending audit when the question supplies them
    rule_notes: list[str] = field(default_factory=list)  # question rules that changed this pair


def _meets(num: int, den: int, operator: str, limit_pct: float) -> bool:
    # Compare on exact counts so a value sitting on the limit is not lost to rounding.
    lhs = 100 * num
    rhs = limit_pct * den
    if operator == "<=":
        return lhs <= rhs + 1e-9
    if operator == ">=":
        return lhs + 1e-9 >= rhs
    raise ValueError(f"unknown operator {operator!r}")


def unit_value(req: dict, limit: LimitInForce, question_terms: dict | None = None) -> float | None:
    """Value per qualifying outcome for net_value, net of the per-outcome incentive."""
    incentive = req.get("incentive_cost_usd") or 0.0
    contrib = limit.contribution_per_outcome
    if contrib is not None:
        return contrib - (incentive if limit.contribution_before_incentive else 0.0)
    if question_terms and question_terms.get("value") is not None:
        net_of_credits = question_terms.get("net_of_incentive", False)
        return question_terms["value"] - (0.0 if net_of_credits else incentive)
    if req.get("outcome_value_usd") is not None:
        return req["outcome_value_usd"] - incentive
    return None


def pair_metrics(ds: Dataset, req: dict, ad_id: str, scope_id: str,
                 pr: RP.ParsedRequest | None = None) -> PairMetrics:
    as_of = req["as_of"]
    pr = pr or RP.parse(req["question"])
    signed_only = pr.has("signed_reconciliation")
    terms = RP.value_terms(pr, as_of)
    question_terms = None
    rule_notes: list[str] = []
    if terms and ad_id in terms["per_ad"]:
        question_terms = {"value": terms["per_ad"][ad_id], "net_of_incentive": terms["net_of_incentive"]}
        rule_notes.append(f"value_terms: ${terms['per_ad'][ad_id]} per outcome effective {terms['effective_on']}")
    wc_rule = RP.worst_case(pr)
    pending_rows: list[dict] = []
    deliveries = [d for d in ds.scope_deliveries(scope_id, ad_id) if d["delivery_date"] <= as_of]
    spend = float(sum(d["spend_usd"] or 0 for d in deliveries))

    out_statuses, sec_statuses = [], []
    outcomes = 0
    num = den = 0
    out_ids, sec_ids, notes = [], [], []
    for d in deliveries:
        o = A.outcome_snapshot(ds.outcomes_by_delivery[d["delivery_id"]], req["success_event"], as_of,
                               signed_only=signed_only)
        out_statuses.append(o.status)
        if o.row:
            out_ids.append(o.row["report_id"])
        if o.status == A.CONFIRMED:
            outcomes += o.row["count"]
        for r in o.after_cutoff:
            notes.append(f"{r['report_id']} outcome report published {r['reported_on']}")

        s = A.secondary_snapshot(ds.secondary_by_delivery[d["delivery_id"]],
                                 req["secondary_metric"], as_of, d["delivery_date"])
        sec_statuses.append(s.status)
        if s.row:
            sec_ids.append(s.row["report_id"])
        if s.status in (A.CONFIRMED, A.PARTIAL) and s.row["numerator"] is not None:
            num += s.row["numerator"]
            den += s.row["denominator"]
        for r in s.after_cutoff:
            notes.append(f"{r['report_id']} secondary report published {r['reported_on']}")
        if s.row and s.status == A.PENDING and s.row.get("settles_on"):
            notes.append(f"{s.row['report_id']} settles {s.row['settles_on']}")
        if s.row and s.status == A.PENDING:
            pending_rows.append(s.row)

    p_status = A.combine_status(out_statuses)
    s_status = A.combine_status(sec_statuses)
    p_outcomes = outcomes if p_status == A.CONFIRMED else None

    limit = resolve(ds, scope_id, ad_id, as_of)
    uv = unit_value(req, limit, question_terms)
    cpo = net = npd = None
    if p_outcomes:
        cpo = round(spend / p_outcomes, config.METRIC_DP)
    if p_outcomes is not None and uv is not None:
        net = round(p_outcomes * uv - spend, config.METRIC_DP)
        npd = round(net / spend, config.METRIC_DP) if spend else None

    objective = req["objective"]
    if objective == "cost_per_outcome":
        p_value = cpo
    elif objective == "net_value":
        p_value = net
    else:
        p_value = p_outcomes
    if p_status == A.CONFIRMED and p_value is None:
        p_status = A.UNAVAILABLE  # e.g. zero outcomes for CPO, or no value terms

    sec_value = meets = None
    if s_status in (A.CONFIRMED, A.PARTIAL) and den:
        sec_value = round(100 * num / den, config.METRIC_DP)
        if s_status == A.CONFIRMED:
            meets = _meets(num, den, req["secondary_operator"], req["secondary_limit_pct"])

    # Worst-case bound for a pending audit whose cohort the question describes
    # (same denominator; each unresolved item can add at most one event).
    worst = None
    if (wc_rule and s_status == A.PENDING and len(pending_rows) == 1 and len(deliveries) == 1
            and pending_rows[0]["denominator"] == wc_rule["denominator"]):
        cohort = wc_rule["denominator"]
        best_n = wc_rule["recorded_events"]
        worst_n = best_n + wc_rule["unresolved"] * wc_rule.get("max_added_per_unresolved", 1)
        worst = {
            "report_id": pending_rows[0]["report_id"],
            "best_case_pct": round(100 * best_n / cohort, config.METRIC_DP),
            "worst_case_pct": round(100 * worst_n / cohort, config.METRIC_DP),
            "numerator_range": [int(best_n), int(worst_n)],
            "denominator": int(cohort),
        }
        tolerable = (req["secondary_limit_pct"] * cohort / 100) - best_n
        worst["max_additional_events"] = max(0, int(tolerable + 1e-9))
        sec_value = worst["worst_case_pct"]
        meets = _meets(int(worst_n), int(cohort), req["secondary_operator"], req["secondary_limit_pct"])
        worst["worst_case_meets_limit"] = meets
        rule_notes.append(f"worst_case: {worst['worst_case_pct']}% at most from {pending_rows[0]['report_id']}")

    return PairMetrics(
        ad_id=ad_id, scope_id=scope_id,
        delivery_ids=[d["delivery_id"] for d in deliveries],
        spend=spend, outcomes=p_outcomes,
        primary_status=p_status, primary_value=p_value,
        cost_per_outcome=cpo, net_value=net, net_per_dollar=npd, unit_value=uv,
        sec_numerator=num if s_status in (A.CONFIRMED, A.PARTIAL) else None,
        sec_denominator=den if s_status in (A.CONFIRMED, A.PARTIAL) else None,
        sec_value=sec_value, sec_status=s_status, meets_limit=meets,
        limit=limit, outcome_report_ids=out_ids, secondary_report_ids=sec_ids,
        pending_notes=notes, worst_case=worst, rule_notes=rule_notes,
    )


def other_metric_snapshot(ds: Dataset, req: dict, m: PairMetrics, metric: str) -> dict:
    """Pooled confirmed numerator/denominator for a second metric on the same deliveries."""
    num = den = 0
    statuses, ids = [], []
    for did in m.delivery_ids:
        d = ds.deliveries[did]
        snap = A.secondary_snapshot(ds.secondary_by_delivery[did], metric, req["as_of"], d["delivery_date"])
        statuses.append(snap.status)
        if snap.row:
            ids.append(snap.row["report_id"])
        if snap.status == A.CONFIRMED:
            num += snap.row["numerator"]
            den += snap.row["denominator"]
    return {"metric": metric, "status": A.combine_status(statuses), "numerator": num,
            "denominator": den, "report_ids": ids}


def case_pairs(ds: Dataset, case_id: str) -> list[tuple[str, str]]:
    """(ad_id, scope_id) pairs with deliveries in the case's eligible scopes, campaign ads only."""
    pairs = []
    for s in ds.case_scopes(case_id):
        if s["eligible"] != 1:
            continue
        seen = []
        for d in ds.scope_deliveries(s["scope_id"]):
            ad = ds.ads.get(d["ad_id"])
            if ad and ad["ad_source"] == "campaign" and d["ad_id"] not in seen:
                seen.append(d["ad_id"])
        pairs.extend((a, s["scope_id"]) for a in seen)
    return pairs


def to_json(m: PairMetrics, req: dict) -> dict:
    objective = req["objective"]
    limit_pct = req["secondary_limit_pct"]
    return {
        "ad_variant_id": m.ad_id,
        "scope": {"scope_id": m.scope_id},
        "spend_usd": m.spend,
        "qualifying_outcomes": m.outcomes,
        "primary": {
            "name": objective,
            "value": m.primary_value,
            "unit": config.OBJECTIVE_UNITS[objective],
            "status": m.primary_status,
        },
        "secondary": {
            "name": req["secondary_metric"],
            "value": m.sec_value,
            "unit": "percent",
            "status": m.sec_status,
            "operator": req["secondary_operator"],
            "limit": limit_pct,
            "meets_limit": m.meets_limit,
        },
        **({"worst_case": m.worst_case} if m.worst_case else {}),
    }
