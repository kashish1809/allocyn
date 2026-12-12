"""Candidate filtering and budget allocation per objective (plan section 3)."""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from itertools import product

from . import asof as A
from .data import Dataset, id_num
from .metrics import PairMetrics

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


def _exclusion(m: PairMetrics, objective: str) -> str | None:
    if m.primary_status != A.CONFIRMED:
        return f"primary {m.primary_status}"
    if not m.outcomes:
        return "no confirmed qualifying outcomes"
    if m.sec_status != A.CONFIRMED:
        return f"secondary {m.sec_status}"
    if m.meets_limit is not True:
        return "secondary limit missed"
    if objective == "net_value" and (m.net_value is None or m.net_value <= 0):
        return "no positive net value"
    return None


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


def _greedy(cands: list[Candidate], budget: float, scope_room: dict[str, float],
            objective: str, fixed: list[Allocation]) -> list[Allocation]:
    room = dict(scope_room)
    left = budget
    allocs = list(fixed)
    for a in fixed:
        room[a.scope_id] -= a.amount
        left -= a.amount
    for c in sorted(cands, key=lambda c: _rank_key(c, objective)):
        amt = math.floor(min(left, room[c.m.scope_id], c.ad_cap) + 1e-9)
        if amt <= 0:
            continue
        allocs.append(Allocation(c.m.ad_id, c.m.scope_id, float(amt)))
        room[c.m.scope_id] -= amt
        left -= amt
    return allocs


def allocate(ds: Dataset, req: dict, metrics: list[PairMetrics]) -> Plan:
    objective = req["objective"]
    budget = float(req["budget_usd"] or 0.0)
    scope_room: dict[str, float] = {}
    for s in ds.case_scopes(req["case_id"]):
        if s["eligible"] == 1:
            scope_room[s["scope_id"]] = INF if s["max_spend_usd"] is None else float(s["max_spend_usd"])

    cands: list[Candidate] = []
    excluded: dict[tuple[str, str], str] = {}
    for m in metrics:
        reason = _exclusion(m, objective)
        cap = m.limit.spend_cap(m.cost_per_outcome)
        cap = INF if cap is None else cap
        if reason is None and cap <= 0:
            reason = "ad limit in force is $0"
        if reason is None and scope_room.get(m.scope_id, 0) <= 0:
            reason = "scope spend cap is $0"
        if reason:
            excluded[(m.ad_id, m.scope_id)] = reason
            continue
        cands.append(Candidate(m, cap, "indivisible" in m.limit.tags))

    divisible = [c for c in cands if not c.indivisible]
    blocks = [c for c in cands if c.indivisible]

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
        allocs = _greedy(divisible, budget, scope_room, objective, fixed)
        lookup = {(c.m.ad_id, c.m.scope_id): c for c in cands}
        score = sum(_value(lookup[(a.ad_id, a.scope_id)], a.amount, objective) for a in allocs)
        if score > best_score + 1e-9:
            best, best_score = allocs, score

    spent = sum(a.amount for a in best)
    return Plan(best, round(budget - spent, 2), cands, excluded)
