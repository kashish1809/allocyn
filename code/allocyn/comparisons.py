"""Completed A/B comparisons and proposed-test feasibility (deterministic)."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import date, timedelta

from . import asof as A
from . import request_parse as RP
from .data import Dataset, id_num
from .limits import reason_tags, resolve
from .metrics import _meets

_MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
     "november", "december"], start=1)}
_WORDS = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
          "nine": 9, "ten": 10}


def _int(tok: str) -> int:
    return _WORDS[tok.lower()] if tok.lower() in _WORDS else int(tok)


def parse_date(text: str, as_of: str) -> date | None:
    """ISO date, or 'Month D' resolved to the first such date on or after the cutoff's year start."""
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", text)
    if m:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    m = re.search(r"(" + "|".join(_MONTHS) + r")\s+(\d{1,2})", text, re.I)
    if not m:
        return None
    ref = date.fromisoformat(as_of)
    d = date(ref.year, _MONTHS[m.group(1).lower()], int(m.group(2)))
    return d if d >= ref - timedelta(days=60) else date(ref.year + 1, d.month, d.day)


# --------------------------------------------------------------------------- analyzed comparisons

@dataclass
class ArmResult:
    arm_id: str
    ad_ids: list[str]
    scope_ids: list[str]
    delivery_ids: list[str]
    spend: float
    outcomes: int | None
    primary_status: str
    cost_per_outcome: float | None
    sec_numerator: int | None
    sec_denominator: int | None
    sec_value: float | None
    sec_status: str
    meets_limit: bool | None
    report_ids: list[str] = field(default_factory=list)
    pending: list[str] = field(default_factory=list)

    def to_json(self) -> dict:
        return {
            "arm_id": self.arm_id, "ad_variant_ids": self.ad_ids, "delivery_ids": self.delivery_ids,
            "spend_usd": round(self.spend, 2), "qualifying_outcomes": self.outcomes,
            "primary": {"name": "cost_per_outcome", "value": self.cost_per_outcome, "unit": "USD",
                        "status": self.primary_status},
            "secondary": {"value": self.sec_value, "unit": "percent", "status": self.sec_status,
                          "meets_limit": self.meets_limit},
        }


def _pool_arm(ds: Dataset, req: dict, arm_id: str, delivery_ids: list[str], pr: RP.ParsedRequest) -> ArmResult:
    as_of = req["as_of"]
    spend, outcomes, num, den = 0.0, 0, 0, 0
    p_st, s_st, ids, pending = [], [], [], []
    for did in delivery_ids:
        d = ds.deliveries[did]
        spend += d["spend_usd"] or 0.0
        o = A.outcome_snapshot(ds.outcomes_by_delivery[did], req["success_event"], as_of,
                               signed_only=pr.has("signed_reconciliation"))
        p_st.append(o.status)
        if o.row:
            ids.append(o.row["report_id"])
        if o.status == A.CONFIRMED:
            outcomes += o.row["count"]
        elif o.row and o.row.get("settles_on"):
            pending.append(f"{arm_id} outcomes settle {o.row['settles_on']}")
        elif o.after_cutoff:
            pending.append(f"{arm_id} outcomes arrive {o.after_cutoff[0]['reported_on']}")
        s = A.secondary_snapshot(ds.secondary_by_delivery[did], req["secondary_metric"], as_of, d["delivery_date"])
        s_st.append(s.status)
        if s.row:
            ids.append(s.row["report_id"])
        if s.status in (A.CONFIRMED, A.PARTIAL) and s.row["numerator"] is not None:
            num += s.row["numerator"]
            den += s.row["denominator"]
        elif s.row and s.row.get("settles_on"):
            pending.append(f"{arm_id} {req['secondary_metric']} settles {s.row['settles_on']}")
        elif s.after_cutoff:
            pending.append(f"{arm_id} {req['secondary_metric']} arrives {s.after_cutoff[0]['reported_on']}")
    p_status, s_status = A.combine_status(p_st), A.combine_status(s_st)
    if s_status == A.CONFIRMED and not den:
        s_status = A.UNAVAILABLE
    confirmed_out = outcomes if p_status == A.CONFIRMED else None
    cpo = round(spend / confirmed_out, 2) if confirmed_out else None
    sec_value = round(100 * num / den, 2) if s_status in (A.CONFIRMED, A.PARTIAL) and den else None
    meets = (_meets(num, den, req["secondary_operator"], req["secondary_limit_pct"])
             if s_status == A.CONFIRMED and den else None)
    ads = sorted({ds.deliveries[d]["ad_id"] for d in delivery_ids}, key=id_num)
    scopes = sorted({ds.deliveries[d]["scope_id"] for d in delivery_ids}, key=id_num)
    return ArmResult(arm_id, ads, scopes, list(delivery_ids), spend, confirmed_out, p_status, cpo,
                     num if s_status == A.CONFIRMED else None, den if s_status == A.CONFIRMED else None,
                     sec_value, s_status, meets, ids, pending)


_CHANGE_PATTERNS = [
    (re.compile(r"The ([\w -]+?) changed from (.+?) to (.+?)\.(?:\s|$)"), lambda m: [f"{m.group(1)}: {m.group(2)} versus {m.group(3)}"]),
    (re.compile(r"The ([\w -]+?) changed in both ([\w -]+?) and ([\w -]+?)\."), lambda m: [m.group(2), m.group(3)]),
    (re.compile(r"([\w ]*language) from (\w+) to (\w+)", re.I), lambda m: [f"{m.group(1).lower()}: {m.group(2)} versus {m.group(3)}"]),
    (re.compile(r"Added an opening line to the existing ad copy|The caption adds .+? before the original first sentence"),
     lambda m: ["opening line added before the original copy"]),
]
_MEDIA_WORDS = re.compile(r"attachment|image|media|video|still|cut|scene|composition", re.I)


def _varied(ds: Dataset, rows: list[dict], arms: dict[str, list[str]]) -> tuple[list[str], bool]:
    """(what differs between arms, whether a single element is isolated)."""
    varied: list[str] = []
    text = " ".join(r["changed_element"] for r in rows)
    for rx, fn in _CHANGE_PATTERNS:
        for m in rx.finditer(text):
            for v in fn(m):
                if v not in varied:
                    varied.append(v)
    # Cross-check against the served ads so unlisted differences are not missed.
    ads = [ds.ads[ds.deliveries[ids[0]]["ad_id"]] for ids in arms.values()]
    if len(ads) >= 2:
        a, b = ads[0], ads[1]
        joined = " ".join(varied).lower()
        if (a["ad_copy"] or "") != (b["ad_copy"] or "") and not re.search(r"copy|line|language|caption", joined):
            varied.append("ad copy")
        if (a["cta"] or "") != (b["cta"] or "") and "cta" not in joined:
            varied.append(f"CTA: {a['cta'] or 'no label'} versus {b['cta'] or 'no label'}")
        if a["media_paths"] != b["media_paths"] and not _MEDIA_WORDS.search(joined):
            varied.append("media")
    isolated = len(varied) == 1
    return varied or ["not stated in the test record"], isolated


_HELD_MAP = {"cta label": "CTA", "total arm spend": "spend", "platform and placement": "placement"}


def _held_fixed(rows: list[dict], varied: list[str]) -> list[str]:
    text = rows[0]["held_fixed"]
    m = (re.search(r"shared (.+?)\.", text) or re.search(r"conditions were (.+?)\.", text)
         or re.search(r"kept (.+?) fixed", text) or re.search(r"observed settings: (.+?)\.", text)
         or re.search(r"^Same (.+?)\.", text))
    items = []
    if m:
        for part in re.split(r",\s*(?:and\s+)?|\s+and\s+", m.group(1)):
            part = part.strip()
            if part:
                items.append(_HELD_MAP.get(part.lower(), part))
    if re.search(r"Offer and destination held fixed", text):
        items += ["offer", "destination"]
    vtext = " ".join(varied).lower()
    out = []
    for it in items:
        key = it.lower()
        if ("cta" in key and "cta" in vtext) or ("copy" in key and re.search(r"copy|line", vtext)):
            continue
        if it not in out:
            out.append(it)
    return out


def analyzed(ds: Dataset, req: dict, pr: RP.ParsedRequest, case_scope_ids: set[str]) -> tuple[list[dict], list[dict]]:
    """Completed comparisons whose deliveries sit in the case's scopes and were reported by as_of.

    Returns (comparisons_json entries, after-cutoff comparisons for the trace).
    """
    as_of = req["as_of"]
    found: dict[str, list[dict]] = {}
    for sid in sorted(case_scope_ids, key=id_num):
        for d in ds.scope_deliveries(sid):
            for t in ds.ab_by_delivery.get(d["delivery_id"], []):
                found.setdefault(t["comparison_id"], [])
    out, later = [], []
    for cid in sorted(found, key=id_num):
        rows = ds.ab_by_comparison[cid]
        if any(r["reported_on"] > as_of for r in rows):
            later.append({"comparison_id": cid, "reported_on": max(r["reported_on"] for r in rows)})
            continue
        arms: dict[str, list[str]] = {}
        for r in sorted(rows, key=lambda r: (r["arm_id"], id_num(r["delivery_id"]))):
            arms.setdefault(r["arm_id"], []).append(r["delivery_id"])
        results = [_pool_arm(ds, req, arm, ids, pr) for arm, ids in arms.items()]
        varied, isolated = _varied(ds, rows, arms)
        held = _held_fixed(rows, varied)
        from .templates import comparison_finding  # local import: templates imports this module's types
        out.append({
            "status": "analyzed",
            "comparison_id": cid,
            "arms": list(arms),
            "varied": varied,
            "held_fixed": held,
            "finding": comparison_finding(req, results, varied, isolated),
            "arm_results": [r.to_json() for r in results],
            "_results": results,
            "_isolated": isolated,
        })
    return out, later


# --------------------------------------------------------------------------- proposed-test feasibility

@dataclass
class SlotQuote:
    name: str
    cost_usd: float
    need_per_arm: int | None = None
    available_per_arm: int | None = None
    per_day: int | None = None
    start: date | None = None
    review_days: int | None = None
    source_id: str | None = None
    notes: list[str] = field(default_factory=list)


def _limit_quotes(text: str, as_of: str, source_id: str) -> list[SlotQuote]:
    """Test pricing written in an ad-limit reason (signed placement notes)."""
    start = None
    m = re.search(r"test slot is ((?:" + "|".join(_MONTHS) + r") \d+)", text, re.I) \
        or re.search(r"clearance for the new [\w ]+ begins (\d{4}-\d{2}-\d{2})", text) \
        or re.search(r"Start ((?:" + "|".join(_MONTHS) + r") \d+)", text, re.I)
    if m:
        start = parse_date(m.group(1), as_of)
    rv = re.search(r"allow (\w+) (?:more )?days after delivery", text, re.I)
    review = _int(rv.group(1)) if rv else None
    quotes = []
    for name, body in re.findall(r"\b(Standard|Accelerated) (costs .+?)(?=\b(?:Standard|Accelerated) costs|The slots|$)", text):
        cost = re.search(r"costs \$([\d.]+) total", body)
        need = re.search(r"needs (\d+)", body)
        avail = re.search(r"(?:has|and has) (\d+) (?:approved unique users |available )?per arm", body)
        per_day = re.search(r"(?:delivers|deliver) (\d+) per arm per day", body)
        quotes.append(SlotQuote(name.lower(), float(cost.group(1)), int(need.group(1)) if need else None,
                                int(avail.group(1)) if avail else None, int(per_day.group(1)) if per_day else None,
                                start, review, source_id))
    if quotes:
        return quotes
    per_arm = re.search(r"(?:media floor is|Media is) \$([\d.]+) (?:for each|per) arm", text)
    if per_arm:
        fee = re.search(r"setup is \$([\d.]+) once", text)
        need = re.search(r"(?:book|takes) (\d+) (?:distinct|unique) eligible \w+", text)
        avail = re.search(r"(\d+) available per arm", text)
        per_day = re.search(r"(\d+) (?:assigned )?per arm (?:per|each) day|assign (\d+) per arm each day", text)
        pd = None
        if per_day:
            pd = int(per_day.group(1) or per_day.group(2))
        cost = 2 * float(per_arm.group(1)) + (float(fee.group(1)) if fee else 0.0)
        quotes.append(SlotQuote("quoted slot", cost, int(need.group(1)) if need else None,
                                int(avail.group(1)) if avail else None, pd, start, review, source_id))
    return quotes


def test_quotes(ds: Dataset, req: dict, pr: RP.ParsedRequest, case_scope_ids: set[str]) -> list[SlotQuote]:
    """Quotes from the question (per-arm media + fees) or from test notes in ad limits in force."""
    rule = pr.first("test_price")
    if rule:
        p = rule.params
        cost = 2 * p["per_arm_usd"] + p.get("setup_fee_usd", 0.0)
        return [SlotQuote("question quote", cost, notes=[f"${p['per_arm_usd']:g} per arm"
                          + (f" + ${p['setup_fee_usd']:g} setup" if p.get("setup_fee_usd") else "")])]
    quotes: list[SlotQuote] = []
    seen = set()
    for (sid, ad), rows in ds.limits_by_pair.items():
        if sid not in case_scope_ids:
            continue
        for row in rows:
            if row["reported_on"] > req["as_of"] or row["effective_on"] > req["as_of"]:
                continue
            if "test_slot" not in reason_tags(row["reason"]) or row["reason"] in seen:
                continue
            if re.search(r"^Provisional|too late to use", row["reason"]):
                continue
            seen.add(row["reason"])
            quotes.extend(_limit_quotes(row["reason"], req["as_of"], row["limit_id"]))
    # When several dated versions quote the same slots, keep the latest signed note only.
    return quotes


def feasibility(req: dict, pr: RP.ParsedRequest, quotes: list[SlotQuote], available: float) -> dict | None:
    if not quotes:
        return None
    deadline = None
    rule = pr.first("test_date")
    if rule:
        deadline = parse_date(rule.params["date_text"], req["as_of"])
    options = []
    for q in quotes:
        o = {"name": q.name, "estimated_cost_usd": round(q.cost_usd, 2), "source_id": q.source_id,
             "fits_budget": q.cost_usd <= available + 1e-9}
        if q.need_per_arm is not None and q.available_per_arm is not None:
            o["enough_people"] = q.need_per_arm <= q.available_per_arm
            o["need_per_arm"], o["available_per_arm"] = q.need_per_arm, q.available_per_arm
        if q.start and q.per_day and q.need_per_arm is not None and q.review_days is not None:
            days = math.ceil(q.need_per_arm / q.per_day)
            o["result_date"] = (q.start + timedelta(days=days + q.review_days)).isoformat()
            o["delivery_days"], o["review_days"], o["start"] = days, q.review_days, q.start.isoformat()
        if deadline is not None and "result_date" in o:
            o["fits_deadline"] = o["result_date"] <= deadline.isoformat()
        o["feasible"] = o["fits_budget"] and o.get("enough_people", True) and o.get("fits_deadline", True)
        options.append(o)
    feasible = [o for o in options if o["feasible"]]
    # "Choose the larger sample if both fit"; otherwise the cheapest quote explains the gap.
    chosen = (max(feasible, key=lambda o: (o.get("need_per_arm") or 0, -o["estimated_cost_usd"])) if feasible
              else min(options, key=lambda o: o["estimated_cost_usd"]))
    return {"chosen": chosen, "options": options, "available_for_test_usd": round(available, 2),
            "deadline": deadline.isoformat() if deadline else None}
