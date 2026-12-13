"""Evaluator checks 1-13, re-derived from the raw dataset.

Independence: this module imports only the read-only loaders in `allocyn.data` (and the
path constants they use). Metrics, snapshots, limits, eligibility, comparisons and question
rules are recomputed here from the raw tables with their own code, so a bug in the agent's
modules does not hide itself in the evaluation.

Each check returns findings: FAIL (the output breaks a hard constraint or the data),
WARN (likely problem or something the evaluator cannot confirm), with a reason.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date

from allocyn.data import Dataset

FAIL, WARN = "FAIL", "WARN"
TOL = 0.011          # money and percent values are reported at 2 dp
COLUMNS = ["case_id", "allocations_json", "unallocated_budget_usd", "decision_metrics_json",
           "creative_recommendations_json", "comparisons_json", "evidence_refs_json", "rationale"]
STATUSES = {"confirmed", "pending", "unavailable", "partial_window", "projected"}
CHECK_NAMES = {
    1: "contract", 2: "budget", 3: "eligibility", 4: "caps", 5: "as_of", 6: "metrics",
    7: "secondary", 8: "optimality", 9: "evidence", 10: "comparisons", 11: "creative",
    12: "trace", 13: "question rules",
}


@dataclass
class Finding:
    check: int
    level: str
    reason: str

    def label(self) -> str:
        return f"{self.check}.{CHECK_NAMES[self.check]}"


def _num(x) -> float | None:
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) else None


def _close(a, b, tol: float = TOL) -> bool:
    return a is not None and b is not None and abs(float(a) - float(b)) <= tol


def _idn(s: str) -> int:
    t = s.rsplit("_", 1)[-1]
    return int(t) if t.isdigit() else -1


# --------------------------------------------------------------------------- raw-data index

class Index:
    """Lookups by source ID over the raw tables (built once per evaluation)."""

    def __init__(self, ds: Dataset) -> None:
        self.ds = ds
        self.outcome = {o["report_id"]: o for rows in ds.outcomes_by_delivery.values() for o in rows}
        self.secondary = {s["report_id"]: s for rows in ds.secondary_by_delivery.values() for s in rows}
        self.limit = {lim["limit_id"]: lim for rows in ds.limits_by_pair.values() for lim in rows}
        self.segment = {v["segment_report_id"]: v for rows in ds.segments_by_delivery.values() for v in rows}
        self.campaigns = {a["campaign_id"] for a in ds.ads.values()} | {r["campaign_id"] for r in ds.requests.values()}

    def source_date(self, sid: str) -> tuple[bool, str | None]:
        """(exists, date the record became visible). Records without a publication date give None."""
        ds = self.ds
        if sid in ds.requests or sid in ds.ads or sid in ds.scopes or sid in self.campaigns:
            return True, None
        if sid in ds.deliveries:
            return True, ds.deliveries[sid]["delivery_date"]
        for table in (self.outcome, self.secondary, self.limit, self.segment):
            if sid in table:
                return True, table[sid]["reported_on"]
        if sid in ds.ab_by_comparison:
            return True, max(r["reported_on"] for r in ds.ab_by_comparison[sid])
        return False, None


# --------------------------------------------------------------------------- independent metrics

_DASHBOARD = re.compile(r"dashboard export|rolling \d+-day", re.I)


def _in_force(rows: list[dict], as_of: str, value_key: str) -> tuple[str, dict | None]:
    """Latest row published by as_of; NULL value or later settlement means pending."""
    seen = [r for r in rows if r["reported_on"] <= as_of]
    if not seen:
        return ("pending" if rows else "unavailable"), None
    row = max(seen, key=lambda r: (r["reported_on"], _idn(r["report_id"])))
    if row[value_key] is None or (row.get("settles_on") and row["settles_on"] > as_of):
        return "pending", row
    return "confirmed", row


def _pool(statuses: list[str]) -> str:
    for s in ("pending", "partial_window", "unavailable"):
        if s in statuses:
            return s
    return "confirmed" if statuses else "unavailable"


@dataclass
class PairResult:
    deliveries: list[str]
    spend: float
    outcomes: int | None
    p_status: str
    sec_num: int
    sec_den: int
    s_status: str
    outcome_ids: list[str]
    secondary_ids: list[str]


def pair_result(ds: Dataset, req: dict, ad: str, scope: str) -> PairResult:
    as_of = req["as_of"]
    dels = [d for d in ds.deliveries_by_scope.get(scope, []) if d["ad_id"] == ad and d["delivery_date"] <= as_of]
    spend = round(sum(d["spend_usd"] for d in dels), 2)
    outs, p_st, num, den, s_st, oids, sids = 0, [], 0, 0, [], [], []
    for d in dels:
        rows = [o for o in ds.outcomes_by_delivery.get(d["delivery_id"], [])
                if o["stage"] == "outcome" and o["event"] == req["success_event"]
                and not _DASHBOARD.search(o.get("measurement_definition") or "")]
        st, row = _in_force(rows, as_of, "count")
        p_st.append(st)
        if row:
            oids.append(row["report_id"])
        if st == "confirmed":
            outs += row["count"]
        srows = [s for s in ds.secondary_by_delivery.get(d["delivery_id"], []) if s["metric"] == req["secondary_metric"]]
        st, row = _in_force(srows, as_of, "numerator")
        if row:
            sids.append(row["report_id"])
        if st == "confirmed" and row["window_days"] and \
                (date.fromisoformat(row["reported_on"]) - date.fromisoformat(d["delivery_date"])).days < row["window_days"]:
            st = "partial_window"
        if st == "confirmed" and not row["denominator"]:
            st = "unavailable"
        s_st.append(st)
        if st == "confirmed":
            num += row["numerator"]
            den += row["denominator"]
    p = _pool(p_st)
    return PairResult([d["delivery_id"] for d in dels], spend, outs if p == "confirmed" else None, p,
                      num, den, _pool(s_st), oids, sids)


def meets(value: float, op: str, limit: float) -> bool:
    return value <= limit + 1e-9 if op == "<=" else value >= limit - 1e-9


def limit_in_force(ds: Dataset, scope: str, ad: str, as_of: str) -> dict | None:
    rows = [r for r in ds.limits_by_pair.get((scope, ad), []) if r["reported_on"] <= as_of and r["effective_on"] <= as_of]
    return max(rows, key=lambda r: (r["effective_on"], r["reported_on"], _idn(r["limit_id"]))) if rows else None


def eligible_pairs(ds: Dataset, req: dict) -> list[tuple[str, str]]:
    out = []
    for s in ds.scopes_by_case.get(req["case_id"], []):
        if s["eligible"] != 1:
            continue
        for d in ds.deliveries_by_scope.get(s["scope_id"], []):
            a = ds.ads.get(d["ad_id"])
            if a and a["ad_source"] == "campaign" and d["delivery_date"] <= req["as_of"] \
                    and (d["ad_id"], s["scope_id"]) not in out:
                out.append((d["ad_id"], s["scope_id"]))
    return out


# --------------------------------------------------------------------------- the checks

def parse_row(row: dict) -> tuple[dict, list[Finding]]:
    """Check 1 (contract): JSON cells parse to arrays of objects with the documented fields."""
    f: list[Finding] = []
    parsed: dict = {}
    for col in COLUMNS[1:]:
        if col in ("unallocated_budget_usd", "rationale"):
            continue
        try:
            v = json.loads(row.get(col) or "")
        except json.JSONDecodeError:
            f.append(Finding(1, FAIL, f"{col} is not valid JSON"))
            v = []
        if not isinstance(v, list) or not all(isinstance(x, dict) for x in v):
            f.append(Finding(1, FAIL, f"{col} is not an array of objects"))
            v = [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []
        parsed[col] = v
    try:
        parsed["unallocated"] = float(row.get("unallocated_budget_usd"))
    except (TypeError, ValueError):
        f.append(Finding(1, FAIL, "unallocated_budget_usd is not a number"))
        parsed["unallocated"] = None
    if not (row.get("rationale") or "").strip():
        f.append(Finding(1, FAIL, "rationale is empty"))
    for a in parsed["allocations_json"]:
        if not (isinstance(a.get("ad_variant_id"), str) and isinstance(a.get("scope"), dict)
                and isinstance(a["scope"].get("scope_id"), str) and _num(a.get("allocation_usd")) is not None):
            f.append(Finding(1, FAIL, f"allocation entry malformed: {json.dumps(a)[:80]}"))
    for m in parsed["decision_metrics_json"]:
        p, s = m.get("primary"), m.get("secondary")
        if not (isinstance(p, dict) and isinstance(s, dict)):
            f.append(Finding(1, FAIL, "decision metric without primary/secondary objects"))
            continue
        for part in (p, s):
            if not {"name", "value", "unit", "status"} <= part.keys() or part["status"] not in STATUSES:
                f.append(Finding(1, FAIL, f"metric field missing or bad status: {json.dumps(part)[:80]}"))
        if not {"operator", "limit", "meets_limit"} <= s.keys():
            f.append(Finding(1, FAIL, "secondary metric lacks operator/limit/meets_limit"))
    for c in parsed["comparisons_json"]:
        if c.get("status") not in ("analyzed", "proposed"):
            f.append(Finding(1, FAIL, f"comparison status {c.get('status')!r}"))
        for k in ("arms", "varied", "held_fixed"):
            if not (isinstance(c.get(k), list) and all(isinstance(x, str) for x in c[k])):
                f.append(Finding(1, FAIL, f"comparison {k} is not a list of strings"))
    for e in parsed["evidence_refs_json"]:
        if not isinstance(e.get("source_id"), str) or not isinstance(e.get("detail"), str):
            f.append(Finding(1, FAIL, "evidence entry lacks source_id/detail"))
    return parsed, f


def check_budget(req: dict, p: dict) -> list[Finding]:
    f = []
    allocs = [a["allocation_usd"] for a in p["allocations_json"] if _num(a.get("allocation_usd")) is not None]
    if any(x <= 0 for x in allocs):
        f.append(Finding(2, FAIL, "non-positive allocation"))
    total = round(sum(allocs), 2)
    if total > req["budget_usd"] + 0.005:
        f.append(Finding(2, FAIL, f"allocations ${total:g} exceed budget ${req['budget_usd']:g}"))
    if p["unallocated"] is not None:
        if p["unallocated"] < -0.005:
            f.append(Finding(2, FAIL, "negative unallocated budget"))
        if not _close(total + p["unallocated"], req["budget_usd"], 0.015):
            f.append(Finding(2, FAIL, f"allocated ${total:g} + unallocated ${p['unallocated']:g} != budget ${req['budget_usd']:g}"))
    return f


def check_eligibility(ds: Dataset, req: dict, p: dict) -> list[Finding]:
    f = []
    case_scopes = {s["scope_id"]: s for s in ds.scopes_by_case.get(req["case_id"], [])}
    seen = set()
    for a in p["allocations_json"]:
        ad, sid = a.get("ad_variant_id"), (a.get("scope") or {}).get("scope_id")
        if (ad, sid) in seen:
            f.append(Finding(3, WARN, f"{ad}@{sid} listed twice"))
        seen.add((ad, sid))
        s = case_scopes.get(sid)
        if s is None:
            f.append(Finding(3, FAIL, f"{sid} is not a scope of {req['case_id']}"))
        elif s["eligible"] != 1:
            f.append(Finding(3, FAIL, f"{sid} is not eligible"))
        info = ds.ads.get(ad)
        if info is None:
            f.append(Finding(3, FAIL, f"unknown ad {ad}"))
            continue
        if info["ad_source"] != "campaign" or info["campaign_id"] != req["campaign_id"]:
            f.append(Finding(3, FAIL, f"{ad} is not a {req['campaign_id']} campaign ad"))
        if not any(d["ad_id"] == ad and d["delivery_date"] <= req["as_of"] for d in ds.deliveries_by_scope.get(sid, [])):
            f.append(Finding(3, FAIL, f"{ad} has no delivery in {sid} by {req['as_of']}"))
    for m in p["decision_metrics_json"]:
        sid = (m.get("scope") or {}).get("scope_id")
        if sid not in case_scopes:
            f.append(Finding(3, WARN, f"metric row for {sid}, not a scope of the case"))
    return f


def check_caps(ds: Dataset, req: dict, p: dict) -> list[Finding]:
    f = []
    by_scope: dict[str, float] = {}
    for a in p["allocations_json"]:
        ad, sid, amt = a.get("ad_variant_id"), (a.get("scope") or {}).get("scope_id"), _num(a.get("allocation_usd")) or 0
        by_scope[sid] = by_scope.get(sid, 0) + amt
        lim = limit_in_force(ds, sid, ad, req["as_of"])
        if lim is None:
            continue
        if lim["max_spend_usd"] is not None and amt > lim["max_spend_usd"] + 0.005:
            f.append(Finding(4, FAIL, f"{ad}@{sid} ${amt:g} > ad limit {lim['limit_id']} ${lim['max_spend_usd']:g}"))
        cap_units = lim["remaining_capacity"]
        if cap_units is not None:
            if cap_units == 0:
                f.append(Finding(4, FAIL, f"{ad}@{sid} funded but {lim['limit_id']} leaves 0 capacity"))
            else:
                r = pair_result(ds, req, ad, sid)
                if r.outcomes:
                    unit_cap = cap_units * r.spend / r.outcomes
                    if amt > unit_cap + 0.02:
                        f.append(Finding(4, WARN, f"{ad}@{sid} ${amt:g} > {cap_units} units x ${r.spend / r.outcomes:.2f}"))
    for sid, total in by_scope.items():
        s = ds.scopes.get(sid)
        if s and s["max_spend_usd"] is not None and total > s["max_spend_usd"] + 0.005:
            f.append(Finding(4, FAIL, f"{sid} total ${total:g} > scope cap ${s['max_spend_usd']:g}"))
    return f


def check_as_of(ix: Index, req: dict, p: dict) -> list[Finding]:
    f = []
    for e in p["evidence_refs_json"]:
        ok, when = ix.source_date(e.get("source_id", ""))
        if ok and when and when > req["as_of"]:
            f.append(Finding(5, FAIL, f"cites {e['source_id']} dated {when}, after as_of {req['as_of']}"))
    for c in p["comparisons_json"]:
        cid = c.get("comparison_id")
        if c.get("status") == "analyzed" and cid in ix.ds.ab_by_comparison:
            late = max(r["reported_on"] for r in ix.ds.ab_by_comparison[cid])
            if late > req["as_of"]:
                f.append(Finding(5, FAIL, f"analyzes {cid} reported {late}, after as_of"))
    return f


def _value_terms(ds: Dataset, req: dict, ad: str, scope: str) -> set[float]:
    """Dollar figures that may serve as value per outcome: request terms, question, ad-limit reasons."""
    vals = set()
    inc = req["incentive_cost_usd"] or 0.0
    if req["outcome_value_usd"] is not None:
        vals |= {req["outcome_value_usd"], req["outcome_value_usd"] - inc}
    texts = [req["question"]] + [r["reason"] or "" for r in ds.limits_by_pair.get((scope, ad), [])]
    for t in texts:
        for m in re.findall(r"\$([\d,]+(?:\.\d+)?)", t):
            v = float(m.replace(",", ""))
            vals |= {v, round(v - inc, 2)}
    return vals


def check_metrics(ds: Dataset, req: dict, p: dict) -> tuple[list[Finding], list[Finding]]:
    """Checks 6 (primary metric) and 7 (secondary limit); 5 (as_of) when a later result is used."""
    f6, f7 = [], []
    rows = {(m.get("ad_variant_id"), (m.get("scope") or {}).get("scope_id")): m for m in p["decision_metrics_json"]}
    funded = {(a.get("ad_variant_id"), (a.get("scope") or {}).get("scope_id")) for a in p["allocations_json"]}
    for pair in funded - rows.keys():
        f6.append(Finding(6, FAIL, f"funded {pair[0]}@{pair[1]} has no decision metric row"))
    obj = req["objective"]
    for (ad, sid), m in rows.items():
        prim, sec = m.get("primary") or {}, m.get("secondary") or {}
        if prim.get("name") != obj:
            f6.append(Finding(6, FAIL, f"{ad}@{sid} primary {prim.get('name')!r} is not the objective {obj}"))
        if ad not in ds.ads or sid not in ds.scopes:
            continue
        r = pair_result(ds, req, ad, sid)
        st = prim.get("status")
        if st == "projected":
            pass
        elif st == "confirmed" and r.p_status != "confirmed":
            f6.append(Finding(5, FAIL, f"{ad}@{sid} primary reported confirmed; evaluator sees {r.p_status} at as_of"))
        elif st != r.p_status and not (st == "unavailable" and r.p_status == "confirmed" and not r.outcomes):
            f6.append(Finding(6, WARN, f"{ad}@{sid} primary status {st}, evaluator {r.p_status}"))
        if "spend_usd" in m and not _close(m["spend_usd"], r.spend):
            f6.append(Finding(6, FAIL, f"{ad}@{sid} spend {m['spend_usd']} != raw {r.spend}"))
        if st == "confirmed" and r.p_status == "confirmed":
            v = _num(prim.get("value"))
            if "qualifying_outcomes" in m and m["qualifying_outcomes"] != r.outcomes:
                f6.append(Finding(6, FAIL, f"{ad}@{sid} outcomes {m['qualifying_outcomes']} != raw {r.outcomes}"))
            if obj == "cost_per_outcome" and r.outcomes and not _close(v, r.spend / r.outcomes):
                f6.append(Finding(6, FAIL, f"{ad}@{sid} cost per outcome {v} != {r.spend / r.outcomes:.2f}"))
            elif obj == "max_confirmed_outcomes" and v != r.outcomes:
                f6.append(Finding(6, FAIL, f"{ad}@{sid} outcomes {v} != {r.outcomes}"))
            elif obj == "net_value" and v is not None and r.outcomes:
                implied = round((v + r.spend) / r.outcomes, 2)
                if not any(_close(implied, t, 0.02) for t in _value_terms(ds, req, ad, sid)):
                    f6.append(Finding(6, WARN, f"{ad}@{sid} net value {v} implies ${implied}/outcome, "
                                               "not a value term in the request, question or limit"))
        # secondary
        if sec.get("name") != req["secondary_metric"] or sec.get("operator") != req["secondary_operator"] \
                or not _close(sec.get("limit"), req["secondary_limit_pct"]):
            f7.append(Finding(7, FAIL, f"{ad}@{sid} secondary name/operator/limit differ from the request"))
        sst, sv = sec.get("status"), _num(sec.get("value"))
        if sst == "confirmed" and r.s_status != "confirmed":
            f7.append(Finding(5, FAIL, f"{ad}@{sid} secondary reported confirmed; evaluator sees {r.s_status}"))
        elif sst != r.s_status and sst != "projected":
            f7.append(Finding(7, WARN, f"{ad}@{sid} secondary status {sst}, evaluator {r.s_status}"))
        if sst == "confirmed" and r.s_status == "confirmed" and r.sec_den:
            raw = 100 * r.sec_num / r.sec_den
            if not _close(sv, raw):
                f7.append(Finding(7, FAIL, f"{ad}@{sid} secondary {sv} != raw {raw:.2f} ({r.sec_num}/{r.sec_den})"))
        ml = sec.get("meets_limit")
        if sv is not None and sst == "confirmed" and ml is not None and \
                ml != meets(sv, req["secondary_operator"], req["secondary_limit_pct"]):
            f7.append(Finding(7, FAIL, f"{ad}@{sid} meets_limit={ml} contradicts {sv} {req['secondary_operator']} "
                                       f"{req['secondary_limit_pct']:g}"))
        if (ad, sid) in funded:
            wc = m.get("worst_case") or {}
            wc_ok = _num(wc.get("worst_case_pct")) is not None and meets(
                wc["worst_case_pct"], req["secondary_operator"], req["secondary_limit_pct"])
            if ml is False:
                f7.append(Finding(7, FAIL, f"funded {ad}@{sid} fails the secondary limit"))
            elif ml is None and not wc_ok and sst != "projected":
                f7.append(Finding(7, WARN, f"funded {ad}@{sid} has no settled secondary result ({sst})"))
            if st not in ("confirmed", "projected"):
                f6.append(Finding(6, WARN, f"funded {ad}@{sid} has a {st} primary result"))
    return f6, f7


def _better(obj: str, a: float, b: float) -> bool:
    return a < b - 1e-9 if obj == "cost_per_outcome" else a > b + 1e-9


def check_optimality(ds: Dataset, req: dict, p: dict) -> list[Finding]:
    """WARN when a qualifying pair beats a funded one (or idle budget) and still has room."""
    obj = req["objective"]
    if obj == "net_value" or p["unallocated"] is None or _ONE.search(req["question"]) or _NO_PARTIAL.search(req["question"]):
        return []   # net value depends on question terms; one-booking and block rules are check 13
    funded = {(a["ad_variant_id"], a["scope"]["scope_id"]): a["allocation_usd"] for a in p["allocations_json"]}
    by_scope: dict[str, float] = {}
    for (ad, sid), amt in funded.items():
        by_scope[sid] = by_scope.get(sid, 0) + amt
    score = {}
    for ad, sid in eligible_pairs(ds, req):
        r = pair_result(ds, req, ad, sid)
        if r.p_status != "confirmed" or not r.outcomes or r.s_status != "confirmed" or not r.sec_den:
            continue
        if not meets(100 * r.sec_num / r.sec_den, req["secondary_operator"], req["secondary_limit_pct"]):
            continue
        score[(ad, sid)] = r.spend / r.outcomes if obj == "cost_per_outcome" else r.outcomes

    def room(ad, sid) -> float:
        s = ds.scopes[sid]
        rem = float("inf") if s["max_spend_usd"] is None else s["max_spend_usd"] - by_scope.get(sid, 0)
        lim = limit_in_force(ds, sid, ad, req["as_of"])
        if lim and lim["max_spend_usd"] is not None:
            rem = min(rem, lim["max_spend_usd"] - funded.get((ad, sid), 0))
        if lim and lim["remaining_capacity"] == 0:
            rem = 0
        return rem

    f = []
    worst_funded = [score[k] for k in funded if k in score]
    for k, v in sorted(score.items(), key=lambda kv: kv[1], reverse=obj != "cost_per_outcome"):
        if k in funded or room(*k) < 1:
            continue
        if p["unallocated"] >= 1:
            f.append(Finding(8, WARN, f"${p['unallocated']:g} left while qualifying {k[0]}@{k[1]} has room"))
            break
        if worst_funded and _better(obj, v, max(worst_funded) if obj == "cost_per_outcome" else min(worst_funded)):
            f.append(Finding(8, WARN, f"unfunded {k[0]}@{k[1]} beats a funded pair and has room"))
            break
    return f


def check_evidence(ix: Index, req: dict, p: dict) -> list[Finding]:
    f = []
    cited = {e.get("source_id") for e in p["evidence_refs_json"]}
    for sid in sorted(x for x in cited if isinstance(x, str)):
        if not ix.source_date(sid)[0]:
            f.append(Finding(9, FAIL, f"cites unknown source {sid}"))
    if req["case_id"] not in cited:
        f.append(Finding(9, WARN, "does not cite the case request"))
    for a in p["allocations_json"]:
        ad, sid = a["ad_variant_id"], a["scope"]["scope_id"]
        if ad not in ix.ds.ads or sid not in ix.ds.scopes:
            continue
        r = pair_result(ix.ds, req, ad, sid)
        if not cited & set(r.deliveries + r.outcome_ids + r.secondary_ids):
            f.append(Finding(9, FAIL, f"funded {ad}@{sid} cites none of its deliveries or reports"))
        if r.outcome_ids and not cited & set(r.outcome_ids):
            f.append(Finding(9, WARN, f"funded {ad}@{sid} cites no outcome report in force"))
        if r.secondary_ids and not cited & set(r.secondary_ids):
            f.append(Finding(9, WARN, f"funded {ad}@{sid} cites no secondary report in force"))
    for c in p["comparisons_json"]:
        if c.get("status") == "analyzed" and c.get("comparison_id") not in cited:
            f.append(Finding(9, WARN, f"analyzed {c.get('comparison_id')} is not cited"))
    return f


_TEST_ASK = re.compile(r"\b(?:propose|recommend|design|specify|suggest)\b[^.?]{0,80}\b(?:test|comparison|rerun|follow-up)\b|"
                       r"\bwhat (?:should|would) (?:we|you) test\b|\bhow would you test\b|\bnext test\b", re.I)
_PRICE = re.compile(r"\$[\d,.]+\s*(?:per arm|each arm|for each arm|-per-arm)|per-arm|setup fee|one-time fee", re.I)
_DEADLINE = re.compile(r"\b(?:result|readout|answer)s?\b[^.]{0,60}\bby\b[^.]{0,30}"
                       r"(?:\d{4}-\d{2}-\d{2}|(?:January|February|March|April|May|June|July|August|September|October|"
                       r"November|December) \d{1,2})", re.I)
_TEST_IF_ZERO = re.compile(r"test for (ad_\d+) only if the current cohort has a settled count of zero", re.I)
_ISOLATE = re.compile(r"\bisolat\w*|\bcredit(?:s|ed)? (?:the|this|that) (?:change|element)\b", re.I)


def _changed_elements(text: str) -> list[str]:
    return [x for x in re.split(r"\s*(?:,|;|\band\b|\bplus\b|\+|&)\s*", text or "") if x.strip()]


def check_comparisons(ds: Dataset, req: dict, p: dict) -> list[Finding]:
    f = []
    scopes = {s["scope_id"] for s in ds.scopes_by_case.get(req["case_id"], [])}
    q = req["question"]
    for c in p["comparisons_json"]:
        if c.get("status") == "analyzed":
            cid = c.get("comparison_id")
            rows = ds.ab_by_comparison.get(cid)
            if not rows:
                f.append(Finding(10, FAIL, f"analyzed comparison {cid} does not exist"))
                continue
            arms = sorted({r["arm_id"] for r in rows})
            if sorted(c.get("arms") or []) != arms:
                f.append(Finding(10, FAIL, f"{cid} arms {c.get('arms')} != recorded {arms}"))
            if not any(ds.deliveries[r["delivery_id"]]["scope_id"] in scopes for r in rows if r["delivery_id"] in ds.deliveries):
                f.append(Finding(10, WARN, f"{cid} has no delivery in the case's scopes"))
            if not c.get("finding"):
                f.append(Finding(10, FAIL, f"{cid} has no finding"))
            n_changed = len(_changed_elements(rows[0]["changed_element"]))
            fin = c.get("finding") or ""
            if n_changed > 1 and _ISOLATE.search(fin) and not re.search(r"\bnot\b|\bcannot\b|n't", fin):
                f.append(Finding(10, FAIL, f"{cid} changed {n_changed} elements but the finding credits one"))
        elif c.get("status") == "proposed":
            if c.get("comparison_id") is not None:
                f.append(Finding(10, FAIL, "proposed test has a comparison_id"))
            if not (c.get("decision_rule") or "").strip():
                f.append(Finding(10, FAIL, "proposed test has no decision_rule"))
            if len(c.get("arms") or []) < 2:
                f.append(Finding(10, FAIL, "proposed test has fewer than two arms"))
            if not c.get("varied"):
                f.append(Finding(10, WARN, "proposed test does not say what varies"))
            if "estimated_cost_usd" in c:
                cost, avail = _num(c.get("estimated_cost_usd")), _num(c.get("available_for_test_usd"))
                if avail is not None and p["unallocated"] is not None and not _close(avail, p["unallocated"]):
                    f.append(Finding(10, FAIL, f"available_for_test ${avail:g} != unallocated ${p['unallocated']:g}"))
                if cost is not None and avail is not None and "fits_budget" in c and c["fits_budget"] != (cost <= avail + 1e-9):
                    f.append(Finding(10, FAIL, f"fits_budget={c['fits_budget']} contradicts ${cost:g} vs ${avail:g}"))
            elif _PRICE.search(q):
                f.append(Finding(10, WARN, "question gives test prices but the proposed test has no cost estimate"))
            if "fits_deadline" in c and not _DEADLINE.search(q) and not re.search(r"\bby\b|\bbefore\b|\bdeadline\b", q, re.I):
                f.append(Finding(10, WARN, "fits_deadline given but the question names no result date"))
    proposed = any(c.get("status") == "proposed" for c in p["comparisons_json"])
    cond = _TEST_IF_ZERO.search(q)
    if cond:   # "recommend a follow-up test for ad_N only if the current cohort has a settled count of zero"
        ad = cond.group(1)
        rs = [pair_result(ds, req, ad, s["scope_id"]) for s in ds.scopes_by_case.get(req["case_id"], [])]
        rs = [r for r in rs if r.deliveries]
        settled_zero = bool(rs) and all(r.p_status == "confirmed" for r in rs) and sum(r.outcomes or 0 for r in rs) == 0
        if settled_zero and not proposed:
            f.append(Finding(10, FAIL, f"{ad} has a settled count of zero, but no follow-up test is proposed"))
        elif proposed and not settled_zero:
            f.append(Finding(10, WARN, f"test proposed although {ad}'s cohort is not a settled zero"))
    elif _TEST_ASK.search(q) and not proposed:
        f.append(Finding(10, WARN, "question asks for a test design but none is proposed"))
    return f


_WIN = re.compile(r"(\d{1,2}):(\d{2})(?:\.(\d{1,3}))?\s*[–-]\s*(\d{1,2}):(\d{2})(?:\.(\d{1,3}))?")


def _ms(m: str, s: str, frac: str | None) -> int:
    return (int(m) * 60 + int(s)) * 1000 + (int((frac or "0").ljust(3, "0")) if frac else 0)


def check_creative(ds: Dataset, ix: Index, req: dict, p: dict) -> list[Finding]:
    f = []
    cited = {e.get("source_id") for e in p["evidence_refs_json"]}
    for c in p["creative_recommendations_json"]:
        ad = c.get("ad_variant_id")
        if ad is not None:
            info = ds.ads.get(ad)
            if info is None:
                f.append(Finding(11, FAIL, f"creative names unknown ad {ad}"))
                continue
            if info["ad_source"] != "campaign" or info["campaign_id"] != req["campaign_id"]:
                f.append(Finding(11, FAIL, f"creative edits {ad}, not a client campaign ad"))
        if not (c.get("element") and c.get("proposed_change")):
            f.append(Finding(11, FAIL, "creative item lacks element or proposed_change"))
        ref = c.get("reference") or ""
        segs = [v for d in ds.deliveries.values() if d["ad_id"] == ad
                for v in ds.segments_by_delivery.get(d["delivery_id"], []) if v["reported_on"] <= req["as_of"]]
        for m in _WIN.finditer(ref):
            lo, hi = _ms(*m.group(1, 2, 3)), _ms(*m.group(4, 5, 6))
            if not any(v["segment_start_ms"] == lo and v["segment_end_ms"] == hi for v in segs):
                f.append(Finding(11, FAIL, f"{ad} reference {m.group(0)} is not a segment visible at as_of"))
        for quote in re.findall(r"[\"“]([^\"”]{12,})[\"”]", ref):
            copy = (ds.ads.get(ad) or {}).get("ad_copy") or ""
            if quote.strip() not in copy:
                f.append(Finding(11, WARN, f"quoted line is not in {ad}'s copy"))
        src = c.get("source_id")
        if src:
            if src.startswith("video-segment"):
                v = ix.segment.get(src)
                if v is None or ds.deliveries.get(v["delivery_id"], {}).get("ad_id") != ad:
                    f.append(Finding(11, FAIL, f"source {src} is not a segment of {ad}"))
            if src not in cited:
                f.append(Finding(11, WARN, f"creative source {src} is not in evidence_refs"))
    return f


def check_trace(events: list[dict] | None, p: dict) -> list[Finding]:
    if events is None:
        return [Finding(12, WARN, "no trace file")]
    f = []
    steps = {e.get("step") for e in events}
    for need in ("retrieve", "metrics", "allocate", "rationale"):
        if need not in steps:
            f.append(Finding(12, FAIL, f"trace lacks the {need} step"))
    alloc = next((e for e in events if e.get("step") == "allocate"), None)
    if alloc:
        traced = sorted((a["ad_id"], a["scope_id"], round(a["usd"], 2)) for a in alloc.get("allocations", []))
        out = sorted((a["ad_variant_id"], a["scope"]["scope_id"], round(a["allocation_usd"], 2)) for a in p["allocations_json"])
        if traced != out:
            f.append(Finding(12, FAIL, "trace allocation differs from the CSV"))
    return f


# --------------------------------------------------------------------------- check 13: question rules

_ONE = re.compile(r"\b(?:book|use|fund|choose|take|pick)\s+(?:at most|just|only)\s+one\b|full-budget alternatives|"
                  r"\bcan (?:book|take|fund) (?:just |only )?one\b", re.I)
_MIN_EVIDENCE = re.compile(r"at least (\d+) confirmed outcomes before funding", re.I)
_SHARED = re.compile(r"shared cap covers (ad_\d+) and (ad_\d+)", re.I)
_SHARED_V = re.compile(r"shared cap published and effective on (\d{4}-\d{2}-\d{2}) (?:was|is) \$([\d,.]+)", re.I)
_NO_PARTIAL = re.compile(r"no partial blocks|all-or-nothing", re.I)
_REQUIRES = re.compile(r"requires the shipped creative to use (.+?)\.?(?:\s|$)(?=[A-Z]|$)", re.I)
_STOP = {"the", "a", "an", "and", "or", "of", "to", "with", "for", "use", "creative", "copy", "ad", "in", "on"}


def _words(t: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", (t or "").lower()) if w not in _STOP and len(w) > 2}


def check_question_rules(ds: Dataset, req: dict, p: dict) -> tuple[list[Finding], list[str]]:
    """Independent parse of the most common allocation rules. Returns findings and rules checked."""
    q, f, checked = req["question"], [], []
    funded = [(a["ad_variant_id"], a["scope"]["scope_id"], a["allocation_usd"]) for a in p["allocations_json"]]
    if _ONE.search(q):
        checked.append("at_most_one")
        if len(funded) > 1:
            f.append(Finding(13, FAIL, f"question allows one booking; {len(funded)} funded"))
    m = _MIN_EVIDENCE.search(q)
    if m:
        checked.append("min_evidence")
        n = int(m.group(1))
        for ad, sid, _ in funded:
            r = pair_result(ds, req, ad, sid)
            if (r.outcomes or 0) < n:
                f.append(Finding(13, FAIL, f"{ad}@{sid} has {r.outcomes} confirmed outcomes < required {n}"))
    m = _SHARED.search(q)
    if m:
        checked.append("shared_cap")
        versions = [(d, float(v.replace(",", ""))) for d, v in _SHARED_V.findall(q) if d <= req["as_of"]]
        if versions:
            cap = max(versions)[1]
            total = sum(amt for ad, _, amt in funded if ad in m.groups())
            if total > cap + 0.005:
                f.append(Finding(13, FAIL, f"{'+'.join(m.groups())} total ${total:g} > shared cap ${cap:g}"))
    if _NO_PARTIAL.search(q):
        checked.append("no_partial_blocks")
        for ad, sid, amt in funded:
            lim = limit_in_force(ds, sid, ad, req["as_of"])
            signed = {lim["max_spend_usd"]} if lim and lim["max_spend_usd"] is not None else set()
            signed |= {float(x.replace(",", "")) for x in re.findall(r"\$([\d,]+(?:\.\d+)?)", q)}
            if not any(_close(amt, s) for s in signed):
                f.append(Finding(13, WARN, f"{ad}@{sid} ${amt:g} is not a signed block amount"))
    m = _REQUIRES.search(q)
    if m and funded:
        checked.append("creative_requirement")
        want = _words(m.group(1))
        ads = {ad for ad, _ in eligible_pairs(ds, req)}

        def score(ad: str) -> int:
            a = ds.ads[ad]
            return len(want & _words(" ".join([a["ad_copy"] or "", a["cta"] or "", a["media_path"] or ""])))
        best = max((score(a) for a in ads), default=0)
        top = {a for a in ads if score(a) == best}
        if best > 0 and len(top) == 1:
            for ad, sid, _ in funded:
                if ad not in top:
                    f.append(Finding(13, FAIL, f"{ad} funded but {next(iter(top))} best matches the required creative"))
    return f, checked


# --------------------------------------------------------------------------- LLM validation report

LLM_CATEGORIES = {
    "decision rule rejected (wrong direction or missing limit phrase)": re.compile(r"test\.decision_rule"),
    "confounded-test claim removed": re.compile(r"confounded test isolated"),
    "invented ad ID": re.compile(r"unknown ad"),
    "timestamp not a segment": re.compile(r"is not a segment"),
    "numbers not in facts": re.compile(r"numbers not in facts|contains numbers"),
    "test fields rejected": re.compile(r"test\.(arms|varied|held_fixed): invalid|test: missing"),
}


def llm_events(events: list[dict] | None) -> dict:
    """Summarize the trace's llm step: model, cache, applied fields and validation fallbacks."""
    rec = next((e for e in events or [] if e.get("step") == "llm"), None)
    if rec is None or not rec.get("called"):
        return {"called": False}
    meta = rec.get("meta") or {}
    errors = meta.get("errors") or []
    cats = [name for name, pat in LLM_CATEGORIES.items() for i in rec.get("issues") or [] if pat.search(i)]
    if any("finish_reason=length" in e for e in errors):
        cats.append("truncated output (fell back)")
    if any("budget used up" in e for e in errors):
        cats.append("model budget used up")
    return {"called": True, "model": meta.get("model"), "cached": meta.get("cached"),
            "templates": meta.get("model") is None, "applied": rec.get("applied") or [], "categories": cats,
            "vision": bool(rec.get("vision"))}
