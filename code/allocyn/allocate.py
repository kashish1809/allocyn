"""Candidate filtering and budget allocation per objective (plan section 3).

Modes, chosen from the parsed question rules:
- bundle:  the question lists fixed booking options; pick the best feasible set.
- single:  "at most one" option or full-budget alternatives; pick one booking.
- greedy:  default; fill the best candidates up to scope, ad, shared and budget caps,
           with all-or-nothing indivisible blocks solved by subset enumeration.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from itertools import combinations, product

from . import asof as A
from . import request_parse as RP
from .data import Dataset, id_num
from .metrics import PairMetrics, _meets, other_metric_snapshot
from .textmatch import best_match, stems

INF = float("inf")


@dataclass
class Candidate:
    m: PairMetrics
    ad_cap: float           # USD cap from the ad limit (INF when none)
    indivisible: bool


@dataclass
class Allocation:
    ad_id: str
    scope_id: str
    amount: float


@dataclass
class Plan:
    allocations: list[Allocation]
    unallocated: float
    candidates: list[Candidate]
    excluded: dict[tuple[str, str], str] = field(default_factory=dict)  # pair -> reason
    mode: str = "greedy"
    notes: list[str] = field(default_factory=list)       # rule effects for trace / rationale
    choice: dict | None = None                            # chosen option details (single / bundle)


# --------------------------------------------------------------------------- filters

def _exclusion(m: PairMetrics, objective: str, check_net: bool = True) -> str | None:
    if m.primary_status != A.CONFIRMED:
        return f"primary {m.primary_status}"
    if not m.outcomes:
        return "no confirmed qualifying outcomes"
    worst_ok = m.worst_case is not None and m.meets_limit is True
    if m.sec_status != A.CONFIRMED and not worst_ok:
        return f"secondary {m.sec_status}"
    if m.meets_limit is not True:
        return "secondary limit missed (worst case)" if m.worst_case else "secondary limit missed"
    if objective == "net_value" and m.unit_value is None:
        return "no value terms for net value"
    if check_net and objective == "net_value" and (m.net_value is None or m.net_value <= 0):
        return "no positive net value"
    return None


def _second_check_metric(ds: Dataset, req: dict, metrics: list[PairMetrics], hint: str) -> str | None:
    """Pick the case's other secondary metric whose name best matches the question's wording."""
    names = set()
    for m in metrics:
        for did in m.delivery_ids:
            names.update(r["metric"] for r in ds.secondary_by_delivery[did])
    names.discard(req["secondary_metric"])
    want = stems(hint)
    scored = sorted(((len(want & stems(n.replace("_", " "))), n) for n in names), reverse=True)
    return scored[0][1] if scored and scored[0][0] > 0 else None


def _rule_exclusions(ds: Dataset, req: dict, metrics: list[PairMetrics],
                     pr: RP.ParsedRequest, notes: list[str]) -> dict[tuple[str, str], str]:
    out: dict[tuple[str, str], str] = {}

    rule = pr.first("min_evidence")
    if rule:
        n = rule.params["min_outcomes"]
        for m in metrics:
            if (m.outcomes or 0) < n:
                out[(m.ad_id, m.scope_id)] = f"min_evidence: {m.outcomes or 0} < {n} confirmed outcomes"
        notes.append(f"min_evidence: options need at least {n} confirmed outcomes")

    for rule in pr.of("second_check"):
        metric = _second_check_metric(ds, req, metrics, rule.params["metric_hint"])
        if metric is None:
            notes.append(f"second_check: no report matches '{rule.params['metric_hint']}'")
            continue
        need = rule.params["required_value"]
        for m in metrics:
            snap = other_metric_snapshot(ds, req, m, metric)
            if snap["status"] != A.CONFIRMED:
                out.setdefault((m.ad_id, m.scope_id), f"second_check: {metric} {snap['status']}")
            elif snap["numerator"] != need:
                out.setdefault((m.ad_id, m.scope_id),
                               f"second_check: {metric} {snap['numerator']}/{snap['denominator']} (needs {int(need)})")
        notes.append(f"second_check: {metric} must be {int(need)}")

    rule = pr.first("creative_requirement")
    if rule:
        ads = [ds.ads[a] for a in sorted({m.ad_id for m in metrics})]
        best, scores = best_match(rule.params["phrase"], ads)
        if len(best) == 1:
            for m in metrics:
                if m.ad_id not in best:
                    out.setdefault((m.ad_id, m.scope_id),
                                   f"creative_requirement: creative does not use '{rule.params['phrase']}'")
            notes.append(f"creative_requirement: '{rule.params['phrase']}' matches {best[0]} (scores {scores})")
        else:
            notes.append(f"creative_requirement: '{rule.params['phrase']}' ambiguous (scores {scores}); "
                         f"needs creative inspection")
    return out


# --------------------------------------------------------------------------- objective helpers

def _rank_key(c: Candidate, objective: str):
    m = c.m
    tie = (-(m.outcomes or 0), id_num(m.scope_id), id_num(m.ad_id))
    if objective == "net_value":
        return (-(m.net_per_dollar or -INF),) + tie
    # cost_per_outcome and max_confirmed_outcomes both rank by cost per outcome:
    # for a fixed budget, cheaper outcomes maximise projected confirmed outcomes.
    return (m.cost_per_outcome,) + tie


def _value(c: Candidate, amount: float, objective: str) -> float:
    """Projected objective contribution of spending `amount` on a candidate."""
    if objective == "net_value":
        return amount * (c.m.net_per_dollar or 0.0)
    return amount / c.m.cost_per_outcome  # projected outcomes


def _projected(m: PairMetrics, price: float, floor: bool) -> float:
    raw = price * m.outcomes / m.spend if m.spend else 0.0
    return math.floor(raw + 1e-9) if floor else raw


# --------------------------------------------------------------------------- greedy mode

def _greedy(cands: list[Candidate], budget: float, scope_room: dict[str, float],
            groups: list[dict], objective: str, fixed: list[Allocation]) -> list[Allocation]:
    room = dict(scope_room)
    group_room = [g["cap_usd"] for g in groups]
    left = budget
    allocs = list(fixed)

    def take(ad_id: str, scope_id: str, amt: float) -> None:
        nonlocal left
        room[scope_id] -= amt
        left -= amt
        for i, g in enumerate(groups):
            if ad_id in g["ads"]:
                group_room[i] -= amt

    for a in fixed:
        take(a.ad_id, a.scope_id, a.amount)
    for c in sorted(cands, key=lambda c: _rank_key(c, objective)):
        limit = min(left, room[c.m.scope_id], c.ad_cap,
                    *[group_room[i] for i, g in enumerate(groups) if c.m.ad_id in g["ads"]])
        amt = math.floor(limit + 1e-9)
        if amt <= 0:
            continue
        allocs.append(Allocation(c.m.ad_id, c.m.scope_id, float(amt)))
        take(c.m.ad_id, c.m.scope_id, amt)
    return allocs


def _greedy_mode(cands, budget, scope_room, groups, objective) -> list[Allocation]:
    divisible = [c for c in cands if not c.indivisible]
    blocks = [c for c in cands if c.indivisible]
    lookup = {(c.m.ad_id, c.m.scope_id): c for c in cands}
    best: list[Allocation] = []
    best_score = -INF
    # Indivisible blocks are all-or-nothing: enumerate subsets (few per case), fill the rest greedily.
    for choice in product([False, True], repeat=len(blocks)):
        fixed = [Allocation(c.m.ad_id, c.m.scope_id, float(c.ad_cap))
                 for c, take in zip(blocks, choice) if take]
        if sum(a.amount for a in fixed) > budget + 1e-9:
            continue
        per_scope: dict[str, float] = {}
        for a in fixed:
            per_scope[a.scope_id] = per_scope.get(a.scope_id, 0) + a.amount
        if any(v > scope_room[s] + 1e-9 for s, v in per_scope.items()):
            continue
        if any(sum(a.amount for a in fixed if a.ad_id in g["ads"]) > g["cap_usd"] + 1e-9 for g in groups):
            continue
        allocs = _greedy(divisible, budget, scope_room, groups, objective, fixed)
        score = sum(_value(lookup[(a.ad_id, a.scope_id)], a.amount, objective) for a in allocs)
        if score > best_score + 1e-9:
            best, best_score = allocs, score
    return best


# --------------------------------------------------------------------------- single-choice mode

def _single_mode(cands, budget, scope_room, objective, pr, notes) -> tuple[list[Allocation], dict | None]:
    floor = pr.has("projection_rule")
    require_positive = objective == "net_value" or pr.has("positive_net_only")
    options = []
    for c in cands:
        m = c.m
        fixed_price = c.indivisible or "finance_terms" in m.limit.tags
        price = c.ad_cap if fixed_price else min(budget, scope_room[m.scope_id], c.ad_cap)
        price = math.floor(price + 1e-9) if price != INF else math.floor(budget)
        if price <= 0 or price > budget + 1e-9 or price > scope_room[m.scope_id] + 1e-9:
            notes.append(f"single: {m.ad_id}@{m.scope_id} price ${price} does not fit budget/scope")
            continue
        proj = _projected(m, price, floor)
        opt = {"ad_id": m.ad_id, "scope_id": m.scope_id, "price_usd": price, "projected_outcomes": proj}
        if objective == "net_value":
            opt["unit_value"] = m.unit_value
            opt["projected_net_value"] = round(proj * (m.unit_value or 0.0) - price, 2)
            score = opt["projected_net_value"]
            if require_positive and score <= 0:
                notes.append(f"single: {m.ad_id}@{m.scope_id} projected net ${score} is not positive")
                continue
        elif objective == "max_confirmed_outcomes":
            score = proj
        else:
            score = -(price / proj) if proj else -INF
        options.append((score, -price, -id_num(m.scope_id), -id_num(m.ad_id), opt))
    if not options:
        return [], None
    options.sort(key=lambda t: t[:4], reverse=True)
    chosen = options[0][4]
    chosen["alternatives"] = [o[4] for o in options[1:]]
    notes.append(f"single: chose {chosen['ad_id']}@{chosen['scope_id']} at ${chosen['price_usd']}")
    return [Allocation(chosen["ad_id"], chosen["scope_id"], float(chosen["price_usd"]))], chosen


# --------------------------------------------------------------------------- bundle mode

def _region_scope(ds: Dataset, case_id: str, region: str) -> str | None:
    for s in ds.case_scopes(case_id):
        if s["eligible"] == 1 and s["region"].lower() == region.lower():
            return s["scope_id"]
    return None


def _bundle_mode(ds, req, metrics, scope_room, bundle, notes) -> tuple[list[Allocation], dict | None]:
    case_id = req["case_id"]
    by_pair = {(m.ad_id, m.scope_id): m for m in metrics}
    options = []
    for o in bundle["options"]:
        legs = []
        for leg in o["legs"]:
            sid = _region_scope(ds, case_id, leg["region"])
            if sid is None:
                notes.append(f"bundle: '{o['name']}' leg in {leg['region']} has no eligible scope")
                legs = None
                break
            legs.append({**leg, "scope_id": sid})
        if legs is None:
            continue
        if "per_region" in o:
            sec = [{"region": p["region"], "events": p["secondary_events"], "installs": p["installs"]}
                   for p in o["per_region"]]
        else:
            sec = [{"region": legs[0]["region"], "events": o["secondary_events"], "installs": o["installs"]}]
        options.append({"name": o["name"], "legs": legs, "secondary": sec})

    op, limit = req["secondary_operator"], req["secondary_limit_pct"]
    market_limit = bundle.get("per_market_limit_pct")
    best, best_key = None, None
    for k in range(len(options) + 1):
        for combo in combinations(options, k):
            spend = sum(l["spend_usd"] for o in combo for l in o["legs"])
            if spend > req["budget_usd"] + 1e-9:
                continue
            per_pair: dict[tuple[str, str], float] = {}
            for o in combo:
                for l in o["legs"]:
                    per_pair[(l["ad_id"], l["scope_id"])] = per_pair.get((l["ad_id"], l["scope_id"]), 0) + l["spend_usd"]
            ok = True
            for (ad, sid), amt in per_pair.items():
                m = by_pair.get((ad, sid))
                cap = m.limit.spend_cap(m.cost_per_outcome) if m else None
                if cap is not None and amt > cap + 1e-9:
                    ok = False
            per_scope: dict[str, float] = {}
            for (ad, sid), amt in per_pair.items():
                per_scope[sid] = per_scope.get(sid, 0) + amt
            if any(v > scope_room.get(s, 0) + 1e-9 for s, v in per_scope.items()):
                ok = False
            events = sum(x["events"] for o in combo for x in o["secondary"])
            installs = sum(x["installs"] for o in combo for x in o["secondary"])
            if combo and (not installs or not _meets(int(events), int(installs), op, limit)):
                ok = False
            if combo and market_limit is not None:
                per_region: dict[str, list[float]] = {}
                for o in combo:
                    for x in o["secondary"]:
                        e, i = per_region.setdefault(x["region"], [0, 0])
                        per_region[x["region"]] = [e + x["events"], i + x["installs"]]
                if any(not _meets(int(e), int(i), op, market_limit) for e, i in per_region.values()):
                    ok = False
            if not ok:
                continue
            outcomes = sum(l["outcomes"] for o in combo for l in o["legs"])
            key = (outcomes, -spend)
            if best_key is None or key > best_key:
                best_key = key
                best = {"options": [o["name"] for o in combo], "projected_outcomes": outcomes,
                        "spend_usd": spend, "secondary_events": events, "installs": installs,
                        "per_pair": per_pair}
    if not best or not best["options"]:
        notes.append("bundle: no feasible option set")
        return [], best
    notes.append(f"bundle: chose {best['options']} for {best['projected_outcomes']:g} projected outcomes")
    allocs = [Allocation(ad, sid, float(amt)) for (ad, sid), amt in best["per_pair"].items()]
    return allocs, best


# --------------------------------------------------------------------------- entry point

def allocate(ds: Dataset, req: dict, metrics: list[PairMetrics], pr: RP.ParsedRequest | None = None) -> Plan:
    pr = pr or RP.parse(req["question"])
    objective = req["objective"]
    budget = float(req["budget_usd"] or 0.0)
    notes: list[str] = []
    scope_room: dict[str, float] = {}
    for s in ds.case_scopes(req["case_id"]):
        if s["eligible"] == 1:
            scope_room[s["scope_id"]] = INF if s["max_spend_usd"] is None else float(s["max_spend_usd"])

    rule_out = _rule_exclusions(ds, req, metrics, pr, notes)
    bundle = RP.bundle_options(pr)
    single = bundle is None and RP.single_choice(pr)
    cands: list[Candidate] = []
    excluded: dict[tuple[str, str], str] = {}
    for m in metrics:
        key = (m.ad_id, m.scope_id)
        # Single-choice bookings judge net value on the projected booking, not history.
        reason = _exclusion(m, objective, check_net=not single) or rule_out.get(key)
        cap = m.limit.spend_cap(m.cost_per_outcome)
        cap = INF if cap is None else cap
        if reason is None and cap <= 0:
            reason = "ad limit in force is $0"
        if reason is None and scope_room.get(m.scope_id, 0) <= 0:
            reason = "scope spend cap is $0"
        if reason:
            excluded[key] = reason
            continue
        cands.append(Candidate(m, cap, "indivisible" in m.limit.tags))

    groups = RP.shared_caps(pr, req["as_of"])
    for g in groups:
        notes.append(f"shared_cap: {' + '.join(g['ads'])} <= ${g['cap_usd']:g} (effective {g['effective_on']})")

    choice = None
    if bundle:
        mode = "bundle"
        allocs, choice = _bundle_mode(ds, req, metrics, scope_room, bundle, notes)
    elif single:
        mode = "single"
        allocs, choice = _single_mode(cands, budget, scope_room, objective, pr, notes)
    else:
        mode = "greedy"
        allocs = _greedy_mode(cands, budget, scope_room, groups, objective)

    spent = sum(a.amount for a in allocs)
    return Plan(allocs, round(budget - spent, 2), cands, excluded, mode, notes, choice)
