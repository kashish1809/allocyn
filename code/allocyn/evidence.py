"""evidence_refs_json: one source_id + detail per record relied on, deduplicated in order."""
from __future__ import annotations

from .templates import human
from .writer import num


class Evidence:
    def __init__(self) -> None:
        self._rows: list[dict] = []
        self._seen: set[str] = set()

    def add(self, source_id: str | None, detail: str) -> None:
        if source_id and source_id not in self._seen:
            self._seen.add(source_id)
            self._rows.append({"source_id": source_id, "detail": detail})

    @property
    def ids(self) -> set[str]:
        return set(self._seen)

    def rows(self) -> list[dict]:
        return list(self._rows)


def build(ds, req, plan, metrics, comparisons, creative_recs, peers, feas, used_segments,
          creative_ads: list[str] | None = None) -> list[dict]:
    ev = Evidence()
    cid = req["case_id"]
    ev.add(cid, f"Budget ${num(req['budget_usd'])}, objective {req['objective']}, "
                f"{req['secondary_metric']} {req['secondary_operator']} {num(req['secondary_limit_pct'])}%, "
                f"cutoff {req['as_of']}")
    by_pair = {(m.ad_id, m.scope_id): m for m in metrics}

    # Funded pairs: scope, delivery, outcome report, secondary report, limit in force.
    for a in plan.allocations:
        m = by_pair.get((a.ad_id, a.scope_id))
        s = ds.scopes[a.scope_id]
        ev.add(a.scope_id, f"Eligible {s['region']} scope, cap {num(s['max_spend_usd']) if s['max_spend_usd'] is not None else 'none'}")
        if not m:
            continue
        for d in m.delivery_ids:
            ev.add(d, f"{a.ad_id} delivery in {s['region']}, spend ${num(ds.deliveries[d]['spend_usd'])}")
        for rid in m.outcome_report_ids:
            ev.add(rid, f"{a.ad_id} in {s['region']}: {m.outcomes} confirmed {human(req['success_event'])}")
        for rid in m.secondary_report_ids:
            ev.add(rid, f"{a.ad_id} in {s['region']}: {human(req['secondary_metric'])} "
                        f"{m.sec_numerator}/{m.sec_denominator} = {num(m.sec_value)}%")
        if m.limit.row:
            ev.add(m.limit.row["limit_id"], f"Ad limit in force for {a.ad_id}: max ${num(m.limit.max_spend)}")

    # Every eligible scope, including $0-cap ones that explain why nothing was placed there.
    for sc in ds.case_scopes(cid):
        if sc["eligible"] == 1:
            cap = sc["max_spend_usd"]
            ev.add(sc["scope_id"], f"Eligible {sc['region']} scope, cap "
                                   f"{'$' + str(num(cap)) if cap is not None else 'none'}")

    # Every decision-metric row: the deliveries and reports behind it, pending or not.
    for m in metrics:
        region = ds.scopes[m.scope_id]["region"]
        for d in m.delivery_ids:
            ev.add(d, f"{m.ad_id} delivery in {region}, spend ${num(ds.deliveries[d]['spend_usd'])}")
        for rid in m.outcome_report_ids:
            ev.add(rid, f"{m.ad_id} in {region}: outcomes {m.primary_status}"
                        + (f" ({m.outcomes})" if m.outcomes is not None else ""))
        for rid in m.secondary_report_ids:
            ev.add(rid, f"{m.ad_id} in {region}: {human(req['secondary_metric'])} {m.sec_status}"
                        + (f" ({num(m.sec_value)}%)" if m.sec_value is not None else ""))
        if (m.ad_id, m.scope_id) in plan.excluded and m.limit.row and m.limit.max_spend == 0:
            ev.add(m.limit.row["limit_id"], f"Ad limit in force for {m.ad_id}: $0")

    for c in comparisons:
        if c["status"] == "analyzed":
            ev.add(c["comparison_id"], f"Completed comparison of {', '.join(c['arms'])}; varied: {'; '.join(c['varied'])}")
            for r in c["_results"]:
                for d in r.delivery_ids:
                    ev.add(d, f"{r.arm_id} delivery ({'/'.join(r.ad_ids)})")
    if creative_ads:
        for ad in creative_ads:
            a = ds.ads[ad]
            ev.add(ad, f"{a.get('brand') or ''} ad copy, CTA and media: {(a['ad_copy'] or '')[:80]}".strip())
    for rec in creative_recs:
        if rec.get("ad_variant_id"):
            ev.add(rec["ad_variant_id"], f"Creative reviewed: {rec.get('reference') or rec['element']}")
    for seg in used_segments:
        ev.add(seg.segment_id, f"{seg.ad_id} {seg.window}: {seg.cta_clicks} CTA clicks / {seg.playbacks} playbacks "
                               f"({num(seg.cta_per_100)} per 100)")
    for p in peers:
        ev.add(p["peer_ad_id"], "Peer creative; " + ("comparable benchmark" if p["comparable"]
                                                     else "idea source only: " + "; ".join(p["reasons"])))
        for d in p.get("delivery_ids", []):
            ev.add(d, f"Peer {p['peer_ad_id']} delivery used for comparability")
    if feas:
        for o in feas["options"]:
            if o.get("source_id"):
                ev.add(o["source_id"], f"Test quote {o['name']}: ${num(o['estimated_cost_usd'])}")
    return ev.rows()
