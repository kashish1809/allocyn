"""Unit tests for the evaluator: each check passes on a worked sample plan and fails on a mutation.

Run: python3 code/evaluation/test_checks.py
The worked plans come from dataset/sample_output.csv (read-only input).
"""
from __future__ import annotations

import copy
import csv
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from allocyn.data import load  # noqa: E402

import checks as C  # noqa: E402

DS = load()
IX = C.Index(DS)
with (HERE.parent.parent / "dataset" / "sample_output.csv").open(encoding="utf-8", newline="") as fh:
    GOLD = {r["case_id"]: r for r in csv.DictReader(fh)}


def run(row: dict, events: list[dict] | None = None) -> list[C.Finding]:
    req = DS.requests[row["case_id"]]
    p, f = C.parse_row(row)
    f += C.check_budget(req, p) + C.check_eligibility(DS, req, p) + C.check_caps(DS, req, p)
    f += C.check_as_of(IX, req, p)
    f6, f7 = C.check_metrics(DS, req, p)
    f += f6 + f7 + C.check_optimality(DS, req, p) + C.check_evidence(IX, req, p)
    f += C.check_comparisons(DS, req, p) + C.check_creative(DS, IX, req, p)
    if events is not None:
        f += C.check_trace(events, p)
    f += C.check_question_rules(DS, req, p)[0]
    return f


def levels(findings: list[C.Finding], check: int) -> set[str]:
    return {x.level for x in findings if x.check == check}


def mutate(case_id: str, **cols) -> dict:
    row = copy.deepcopy(GOLD[case_id])
    for k, v in cols.items():
        row[k] = v if isinstance(v, str) else json.dumps(v)
    return row


def col(case_id: str, name: str):
    return json.loads(GOLD[case_id][name])


def plan(case_id: str, allocs: list[dict]) -> dict:
    """A minimal output row for a request that has no worked plan."""
    budget = DS.requests[case_id]["budget_usd"]
    return {"case_id": case_id, "allocations_json": json.dumps(allocs),
            "unallocated_budget_usd": str(budget - sum(a["allocation_usd"] for a in allocs)),
            "decision_metrics_json": "[]", "creative_recommendations_json": "[]", "comparisons_json": "[]",
            "evidence_refs_json": "[]", "rationale": "x"}


def trace_for(row: dict) -> list[dict]:
    allocs = [{"ad_id": a["ad_variant_id"], "scope_id": a["scope"]["scope_id"], "usd": a["allocation_usd"]}
              for a in json.loads(row["allocations_json"])]
    return [{"step": "retrieve", "records": {}}, {"step": "metrics", "rows": []},
            {"step": "allocate", "allocations": allocs}, {"step": "rationale", "text": row["rationale"]}]


class GoldPasses(unittest.TestCase):
    def test_every_worked_plan_has_no_fail(self):
        for cid, row in GOLD.items():
            fails = [x for x in run(row, trace_for(row)) if x.level == C.FAIL]
            self.assertEqual(fails, [], cid)


class EachCheckFails(unittest.TestCase):
    def test_1_contract(self):
        self.assertIn(C.FAIL, levels(run(mutate("case_01", allocations_json="{bad")), 1))

    def test_2_budget(self):
        row = mutate("case_01", unallocated_budget_usd=str(float(GOLD["case_01"]["unallocated_budget_usd"]) + 5))
        self.assertIn(C.FAIL, levels(run(row), 2))

    def test_3_eligibility(self):
        allocs = col("case_01", "allocations_json")
        other = next(s for s in DS.scopes.values() if s["case_id"] not in (None, "case_01"))
        allocs[0]["scope"]["scope_id"] = other["scope_id"]
        self.assertIn(C.FAIL, levels(run(mutate("case_01", allocations_json=allocs)), 3))

    def test_4_caps(self):
        req = DS.requests["case_01"]
        allocs = col("case_01", "allocations_json")
        a = allocs[0]
        lim = C.limit_in_force(DS, a["scope"]["scope_id"], a["ad_variant_id"], req["as_of"])
        self.assertIsNotNone(lim)
        extra = lim["max_spend_usd"] + 1 - a["allocation_usd"]
        a["allocation_usd"] += extra
        un = float(GOLD["case_01"]["unallocated_budget_usd"]) - extra
        self.assertIn(C.FAIL, levels(run(mutate("case_01", allocations_json=allocs, unallocated_budget_usd=str(un))), 4))

    def test_5_as_of(self):
        req = DS.requests["case_01"]
        late = next(r for r in IX.outcome.values() if r["reported_on"] > req["as_of"])
        ev = col("case_01", "evidence_refs_json") + [{"source_id": late["report_id"], "detail": "late"}]
        self.assertIn(C.FAIL, levels(run(mutate("case_01", evidence_refs_json=ev)), 5))

    def test_6_metrics(self):
        for cid in GOLD:
            if DS.requests[cid]["objective"] != "cost_per_outcome":
                continue
            rows = col(cid, "decision_metrics_json")
            confirmed = [m for m in rows if m["primary"]["status"] == "confirmed"]
            if confirmed:
                confirmed[0]["primary"]["value"] = (confirmed[0]["primary"]["value"] or 0) + 1
                self.assertIn(C.FAIL, levels(run(mutate(cid, decision_metrics_json=rows)), 6))
                return
        self.fail("no confirmed cost_per_outcome row in the sample")

    def test_7_secondary(self):
        rows = col("case_01", "decision_metrics_json")
        m = next(m for m in rows if m["secondary"]["meets_limit"] is not None)
        m["secondary"]["meets_limit"] = not m["secondary"]["meets_limit"]
        self.assertIn(C.FAIL, levels(run(mutate("case_01", decision_metrics_json=rows)), 7))

    def test_8_optimality(self):
        for cid in GOLD:
            allocs = col(cid, "allocations_json")
            if not allocs or DS.requests[cid]["objective"] == "net_value":
                continue
            un = float(GOLD[cid]["unallocated_budget_usd"]) + sum(a["allocation_usd"] for a in allocs)
            row = mutate(cid, allocations_json=[], unallocated_budget_usd=str(un))
            if C.WARN in levels(run(row), 8):
                return
        self.fail("dropping every allocation never triggered an optimality warning")

    def test_9_evidence(self):
        ev = col("case_01", "evidence_refs_json") + [{"source_id": "outcome-report_999999", "detail": "x"}]
        self.assertIn(C.FAIL, levels(run(mutate("case_01", evidence_refs_json=ev)), 9))

    def test_10_comparisons(self):
        cmp_ = col("case_01", "comparisons_json")
        a = next(c for c in cmp_ if c["status"] == "analyzed")
        a["arms"] = [a["arms"][0], "arm_999"]
        self.assertIn(C.FAIL, levels(run(mutate("case_01", comparisons_json=cmp_)), 10))

    def test_11_creative(self):
        recs = col("case_01", "creative_recommendations_json")
        recs[0]["reference"] = "00:00–00:01.5"
        self.assertIn(C.FAIL, levels(run(mutate("case_01", creative_recommendations_json=recs)), 11))

    def test_12_trace(self):
        row = GOLD["case_01"]
        self.assertEqual(levels(run(row, trace_for(row)), 12), set())
        bad = [e for e in trace_for(row) if e["step"] != "allocate"]
        self.assertIn(C.FAIL, levels(run(row, bad), 12))

    def test_13_one_booking_on_a_scored_request(self):
        # The sample has no one-booking rule; fund two pairs for a scored request that allows one.
        for cid in DS.scored_ids:
            req = DS.requests[cid]
            pairs = C.eligible_pairs(DS, req)
            if C._ONE.search(req["question"]) and len(pairs) >= 2:
                allocs = [{"ad_variant_id": ad, "scope": {"scope_id": sid}, "allocation_usd": 1} for ad, sid in pairs[:2]]
                self.assertIn(C.FAIL, levels(run(plan(cid, allocs)), 13))
                self.assertNotIn(C.FAIL, levels(run(plan(cid, allocs[:1])), 13))
                return
        self.fail("no scored request with a one-booking rule")

    def test_13_min_evidence_on_a_scored_request(self):
        # The sample has no minimum-evidence rule; build a one-line plan for a scored request instead.
        for cid in DS.scored_ids:
            m = C._MIN_EVIDENCE.search(DS.requests[cid]["question"])
            if not m:
                continue
            req = DS.requests[cid]
            weak = next(((ad, sid) for ad, sid in C.eligible_pairs(DS, req)
                         if (C.pair_result(DS, req, ad, sid).outcomes or 0) < int(m.group(1))), None)
            if weak:
                row = plan(cid, [{"ad_variant_id": weak[0], "scope": {"scope_id": weak[1]}, "allocation_usd": 1}])
                self.assertIn(C.FAIL, levels(run(row), 13))
                return
        self.fail("no scored request with a minimum-evidence rule and a weak pair")


if __name__ == "__main__":
    unittest.main()
