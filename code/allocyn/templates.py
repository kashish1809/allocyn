"""Deterministic wording: comparison findings, decision rules, proposed tests and rationales.

These texts are the no-LLM fallback and the default for non-creative cases. Every number
comes from computed facts; the LLM layer (Phase 4) may reword, never re-compute.
"""
from __future__ import annotations

from .writer import num


def human(name: str | None) -> str:
    return (name or "").replace("_", " ")


def _op_words(op: str) -> str:
    return "at or below" if op == "<=" else "at or above"


def primary_phrase(req: dict) -> str:
    event = human(req["success_event"])
    if req["objective"] == "net_value":
        return f"net value per dollar on {event}"
    return f"cost per {event}"


def limit_phrase(req: dict) -> str:
    return f"{human(req['secondary_metric'])} stays {_op_words(req['secondary_operator'])} {num(req['secondary_limit_pct'])}%"


def decision_rule(req: dict, edit: str = "the edit") -> str:
    return (f"Switch to {edit} if it lowers {primary_phrase(req)} and {limit_phrase(req)} "
            f"after both arms settle. Otherwise keep the current version.")


def _arm_sentence(req: dict, r) -> str:
    ads = "/".join(r.ad_ids)
    parts = [f"{r.arm_id} ({ads}) spent ${num(round(r.spend, 2))}"]
    if r.outcomes is not None:
        parts.append(f"for {r.outcomes} qualifying outcomes"
                     + (f" at ${num(r.cost_per_outcome)} each" if r.cost_per_outcome is not None else ""))
    else:
        parts.append(f"with outcomes {r.primary_status}")
    if r.sec_value is not None and r.meets_limit is not None:
        verdict = "meets" if r.meets_limit else "misses"
        parts.append(f"and {num(r.sec_value)}% {human(req['secondary_metric'])} ({verdict} the "
                     f"{req['secondary_operator']} {num(req['secondary_limit_pct'])}% limit)")
    else:
        parts.append(f"and {human(req['secondary_metric'])} {r.sec_status}")
    return " ".join(parts) + "."


def comparison_finding(req: dict, results: list, varied: list[str], isolated: bool) -> str:
    out = [_arm_sentence(req, r) for r in results]
    met = [r for r in results if r.meets_limit]
    if met:
        best = min((r for r in met if r.cost_per_outcome is not None), key=lambda r: r.cost_per_outcome, default=None)
        names = "Both arms" if len(met) == len(results) == 2 else ", ".join(r.arm_id for r in met)
        out.append(f"{names} met the limit." + (f" {best.arm_id} is the cheaper passing arm." if best and len(met) > 1 else ""))
    elif all(r.meets_limit is False for r in results):
        out.append("No arm meets the limit.")
    if len(results) == 2 and all(r.outcomes for r in results) and abs(results[0].spend - results[1].spend) < 0.01:
        hi, lo = sorted(results, key=lambda r: -r.outcomes)
        if hi.outcomes != lo.outcomes:
            lift = round(100 * (hi.outcomes - lo.outcomes) / lo.outcomes, 2)
            out.append(f"At equal spend, {hi.arm_id} drew {num(lift)}% more qualifying outcomes "
                       f"({hi.outcomes} vs {lo.outcomes}).")
    pend = [p for r in results for p in r.pending]
    if pend:
        out.append("Pending: " + "; ".join(pend) + ".")
    if isolated:
        out.append(f"Only one element changed ({varied[0]}), so the result can be credited to that change.")
    else:
        out.append(f"Several elements changed ({'; '.join(varied)}), so the result compares the full ads, "
                   f"not a single element.")
    return " ".join(out)


def proposed_test(req: dict, base_ad: str, creative: dict | None, feas: dict | None,
                  region: str | None, extra_held: list[str] | None = None) -> dict:
    element = (creative or {}).get("element", "opening line of copy")
    change = (creative or {}).get("proposed_change", "a new opening line")
    held = [f"{region} audience" if region else "audience", "offer", "placement", "spend per arm"]
    if "copy" not in element:
        held.insert(1, "copy")
    if "cta" not in element.lower():
        held.insert(2, "CTA")
    held = list(extra_held or []) + held
    test = {
        "status": "proposed",
        "comparison_id": None,
        "arms": [f"current {element} ({base_ad})", f"{base_ad} edit: {change.rstrip('.')}"],
        "varied": [element],
        "held_fixed": held,
        "decision_rule": decision_rule(req),
    }
    if feas:
        ch = feas["chosen"]
        test["estimated_cost_usd"] = num(ch["estimated_cost_usd"])
        test["available_for_test_usd"] = num(feas["available_for_test_usd"])
        test["fits_budget"] = bool(ch["fits_budget"])
        if feas["deadline"] and "fits_deadline" in ch:
            test["fits_deadline"] = bool(ch["fits_deadline"])
    return test


def feasibility_sentence(feas: dict | None) -> str:
    if not feas:
        return ""
    ch = feas["chosen"]
    cost, avail = ch["estimated_cost_usd"], feas["available_for_test_usd"]
    s = f"The test costs ${num(cost)} against ${num(avail)} left after rollout"
    if ch["fits_budget"]:
        s += f", leaving ${num(round(avail - cost, 2))}"
    else:
        s += f", a ${num(round(cost - avail, 2))} shortfall (${num(round(avail / 2, 2))} per arm affordable)"
    if len(feas["options"]) > 1:
        s += f"; slot: {ch['name']}"
    if ch.get("enough_people") is False:
        s += f"; only {ch['available_per_arm']} of {ch['need_per_arm']} people per arm are available"
    if "result_date" in ch:
        s += f"; result {ch['result_date']}"
        if feas["deadline"]:
            s += f" vs deadline {feas['deadline']}" + (" (fits)" if ch.get("fits_deadline") else " (too late)")
    return s + "."


def rationale(req: dict, plan, metrics: list, scopes: dict, comparisons: list[dict], feas: dict | None,
              peers: list[dict]) -> str:
    by_pair = {(m.ad_id, m.scope_id): m for m in metrics}
    out = []
    if plan.allocations:
        bits = []
        for a in plan.allocations:
            m = by_pair.get((a.ad_id, a.scope_id))
            region = scopes[a.scope_id]["region"]
            if m and m.cost_per_outcome is not None:
                sec = f", {num(m.sec_value)}% {human(req['secondary_metric'])}" if m.sec_value is not None else ""
                metric = (f"net ${num(round(m.net_value, 2))}" if req["objective"] == "net_value" and m.net_value is not None
                          else f"${num(m.cost_per_outcome)} per {human(req['success_event'])}")
                bits.append(f"{a.ad_id} in {region} ${num(a.amount)} ({metric}{sec})")
            else:
                bits.append(f"{a.ad_id} in {region} ${num(a.amount)}")
        out.append("Fund " + "; ".join(bits) + ".")
    elif not req["budget_usd"]:
        out.append("There is no budget left to allocate; the spend is already assigned.")
    else:
        out.append(f"Fund nothing today: no eligible option has a confirmed result that meets the "
                   f"{req['secondary_operator']} {num(req['secondary_limit_pct'])}% {human(req['secondary_metric'])} limit"
                   + (" and the question's rules" if plan.notes else "") + ".")
    excl = [(k, v) for k, v in plan.excluded.items()]
    if excl:
        shown = "; ".join(f"{ad} in {scopes[sid]['region']}: {why}" for (ad, sid), why in excl[:3])
        out.append(f"Not funded: {shown}.")
    pend = sorted({n for m in metrics for n in m.pending_notes})
    if pend:
        out.append("After the cutoff: " + "; ".join(pend[:3]) + ".")
    for n in plan.notes:
        if n.startswith(("shared_cap", "single: chose", "bundle: chose", "second_check", "min_evidence")):
            out.append(n.split(": ", 1)[1].rstrip(".") + ".")
    if plan.unallocated > 0 and plan.allocations:
        out.append(f"${num(plan.unallocated)} stays unallocated because the remaining options are capped or not supported.")
    for c in comparisons:
        if c["status"] == "analyzed":
            met = [r.arm_id for r in c["_results"] if r.meets_limit]
            said = ("both arms met the limit" if len(met) == len(c["_results"]) == 2 else
                    f"only {', '.join(met)} met the limit" if met else "no arm met the limit")
            out.append(f"{c['comparison_id']}: {said}"
                       + ("" if c["_isolated"] else "; several elements changed") + ".")
    for p in peers:
        if not p["comparable"]:
            out.append(f"Peer {p['peer_ad_id']} is an idea source only ({'; '.join(p['reasons'])}).")
    fs = feasibility_sentence(feas)
    if fs:
        out.append(fs)
    return " ".join(out)
