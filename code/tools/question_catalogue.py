"""Generate code/docs/question_rules.md from the regex parsers in request_parse.py.

Usage: python3 code/tools/question_catalogue.py
"""
from __future__ import annotations

import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from allocyn import config  # noqa: E402
from allocyn import request_parse as RP  # noqa: E402
from allocyn.data import load  # noqa: E402

# What each rule type means and where its effect is implemented.
DESCRIPTIONS = {
    "min_evidence": ("Minimum confirmed outcomes before an option can be funded.", "applied: allocate._rule_exclusions"),
    "shared_cap": ("One spend cap shared by two ads; the version in force at as_of applies.", "applied: allocate._greedy"),
    "value_terms": ("Per-ad value per qualifying outcome given in the question (net_value).", "applied: metrics.unit_value"),
    "value_terms_net_of_credits": ("Question value terms already net of returns/credits: no incentive deducted.", "applied: metrics.unit_value"),
    "full_budget_alternatives": ("Reservations are alternatives: book at most one.", "applied: allocate._single_mode"),
    "at_most_one_option": ("Book at most one block / reservation / version.", "applied: allocate._single_mode"),
    "positive_net_only": ("Leave the budget unallocated unless the booking has positive projected net value.", "applied: allocate._single_mode"),
    "hold_if_none_qualifies": ("Leave the budget open if no option qualifies.", "default: Phase 1 behaviour"),
    "no_partial_blocks": ("Blocks are all-or-nothing at their signed amount.", "applied: allocate (indivisible / single / bundle)"),
    "projection_rule": ("Projected outcomes = floor(price x historical outcomes / historical spend).", "applied: allocate._projected"),
    "net_value_formula": ("Net value = projected outcomes x (contribution - incentive) - price.", "applied: metrics.unit_value + allocate._single_mode"),
    "bundle_option": ("Fixed booking option with stated spend, outcomes and secondary counts.", "applied: allocate._bundle_mode"),
    "bundle_projection": ("Per-market projected secondary counts for a bundle option.", "applied: allocate._bundle_mode"),
    "bundle_rules": ("Option set rules: each option at most once, overlap, current caps, combined secondary.", "applied: allocate._bundle_mode"),
    "per_market_secondary_cap": ("Extra secondary cap in every funded market.", "applied: allocate._bundle_mode"),
    "second_check": ("A second safety metric that must hold (e.g. zero live-mode misroutes).", "applied: allocate._rule_exclusions"),
    "second_check_gate": ("Both checks must pass before spending.", "applied: allocate._rule_exclusions"),
    "worst_case": ("Pending audit judged on its worst case from cohort counts in the question.", "applied: metrics.pair_metrics"),
    "creative_requirement": ("Placement approval requires a named creative; match by copy/CTA/media name.", "applied: allocate._rule_exclusions"),
    "signed_reconciliation": ("Only signed reconciliations count as qualifying outcomes.", "applied: asof.outcome_snapshot(signed_only)"),
    "operational_export_not_outcome": ("Operational dashboard exports are not qualifying outcomes.", "applied: asof.is_qualifying_definition"),
    "creative_condition": ("Signed artwork/render/production conditions that need creative inspection.", "deferred: Phase 3 creative.py / Phase 4 vision"),
    "settled_secondary": ("Use the settled historical secondary rate.", "default: Phase 1 behaviour"),
    "latest_snapshot": ("Use the latest published snapshot; defer if it is pending.", "default: Phase 1 behaviour"),
    "available_room": ("Use the available room in each approved market.", "default: Phase 1 behaviour"),
    "rollout_first": ("Fund the supported rollout before any test.", "default: Phase 1 behaviour"),
    "audited_rate": ("Audited share floor (restates the request's secondary limit).", "default: request limit"),
    "audited_rate_definition": ("How the audited rate's numerator and denominator are defined.", "default: report denominators"),
    "closed_market": ("A market is closed / out of slots (encoded as a $0 cap in the data).", "default: scope caps"),
    "counting_rule": ("Which outcome counts and how it is credited (matches success_event).", "default: success_event"),
    "secondary_limit_restatement": ("Restates the secondary ceiling/floor.", "default: request limit"),
    "rollout_default": ("Allocation instruction the greedy fill already follows.", "default: Phase 1 behaviour"),
    "test_price": ("Per-arm media price and one-time fees for a proposed test.", "deferred: Phase 3 comparisons.py"),
    "test_date": ("Date a test result must be available by.", "deferred: Phase 3 comparisons.py"),
    "test_slot": ("A separate test slot or test inventory to assess.", "deferred: Phase 3 comparisons.py"),
    "test_condition": ("Condition for recommending a follow-up test.", "deferred: Phase 3 comparisons.py"),
    "test_design_rules": ("What a proposed test must hold fixed or specify.", "deferred: Phase 3 comparisons.py"),
    "creative_or_test_ask": ("Asks for a creative recommendation, brief or proposed test.", "deferred: Phase 3/4"),
    "completed_comparison": ("Asks to analyse a completed comparison or credited creative edit.", "deferred: Phase 3 comparisons.py"),
    "peer_benchmark": ("Peer or past-campaign benchmark question.", "deferred: Phase 3 creative.py"),
    "reference_extract": ("Names a delivery to cite as the reference extract.", "deferred: Phase 3 evidence.py"),
    "analysis_ask": ("Sensitivity or what-if figure the rationale must report.", "deferred: Phase 3 templates.py"),
    "objective_restatement": ("Restates objective, budget and limit.", "info"),
    "budget_statement": ("States the budget.", "info"),
    "funnel_vs_outcome": ("Funnel metric vs qualifying outcome narrative.", "info"),
    "operating_cutoff": ("Mentions the booking deadline / operating cutoff.", "info"),
    "narrative": ("Context only.", "info"),
}


def main() -> int:
    ds = load()
    questions: dict[str, list[str]] = defaultdict(list)
    for cid in ds.scored_ids + ds.sample_ids:
        questions[ds.requests[cid]["question"]].append(cid)

    by_type_q: Counter = Counter()
    by_type_cases: Counter = Counter()
    examples: dict[str, list[str]] = defaultdict(list)
    unparsed_q = 0
    for q, cids in questions.items():
        pr = RP.parse(q)
        types = set(pr.types)
        for t in types:
            by_type_q[t] += 1
            by_type_cases[t] += sum(1 for c in cids if c in set(ds.scored_ids))
        for r in pr.rules:
            if len(examples[r.type]) < 2 and r.sentence not in examples[r.type]:
                examples[r.type].append(r.sentence)
        unparsed_q += bool(pr.unparsed)

    n_scored_q = len({ds.requests[c]["question"] for c in ds.scored_ids})
    lines = [
        "# Question-level rules",
        "",
        "Generated by `python3 code/tools/question_catalogue.py` from the regex parsers in",
        "`code/allocyn/request_parse.py`. Do not edit by hand.",
        "",
        f"- Distinct questions: {len(questions)} ({n_scored_q} scored, {len(ds.sample_ids)} sample).",
        f"- Questions with at least one unparsed rule-bearing sentence: {unparsed_q}.",
        f"- Questions with no rule type: {sum(1 for q in questions if not RP.parse(q).rules)}.",
        "",
        "Status column: **applied** = changes metrics or allocation now; **default** = Phase 1 behaviour",
        "already does this; **deferred** = parsed now, used by a later phase; **info** = context only.",
        "",
        "## Rule types",
        "",
        "| Rule type | Distinct questions | Scored cases | Meaning | Status |",
        "|---|---:|---:|---|---|",
    ]
    for t, nq in sorted(by_type_q.items(), key=lambda kv: (-kv[1], kv[0])):
        desc, status = DESCRIPTIONS.get(t, ("(undocumented)", "?"))
        lines.append(f"| `{t}` | {nq} | {by_type_cases[t]} | {desc} | {status} |")

    lines += [
        "",
        "## Requested categories",
        "",
        "| Category | Rule types | Notes |",
        "|---|---|---|",
        "| Minimum evidence | `min_evidence` | In all scored cases, the option below the threshold is also pending, so the rule never changes the plan. |",
        "| Counting / credit rules | `counting_rule`, `signed_reconciliation`, `operational_export_not_outcome` | Counting text matches `success_event`; only the signed-reconciliation wording changes which snapshot counts. |",
        "| Only / exclude market or ad | `creative_requirement`, `closed_market`, `at_most_one_option` | Closed markets are already $0 scope caps. \"Only\" otherwise appears in counting rules. |",
        "| Reserves | `rollout_first`, `rollout_default`, `test_slot` | Reserve the rollout first, then assess a test from the balance. |",
        "| At-most caps | `shared_cap`, `at_most_one_option`, `bundle_rules` | Shared two-ad caps; at most one block or option. |",
        "| Splits | none | No question fixes a split ratio. \"How should we split $N across the two approved markets?\" is an ask the greedy fill answers. |",
        "| Value terms for net_value | `value_terms`, `value_terms_net_of_credits`, `net_value_formula` | Question terms published by as_of; signed finance terms come from ad_limits. |",
        "| Multi-check secondary conditions | `second_check`, `second_check_gate`, `worst_case`, `per_market_secondary_cap` | Second metric must be zero; worst case of a pending audit; per-market cap in bundles. |",
        "| Test prices / fees / dates | `test_price`, `test_date`, `test_slot`, `test_condition` | Parsed now; feasibility arithmetic in Phase 3. |",
    ]
    lines += ["", "## Examples (verbatim sentences)", ""]
    for t in sorted(examples):
        lines.append(f"### `{t}`")
        for ex in examples[t]:
            lines.append(f"- “{ex}”")
        lines.append("")

    lines += ["## Every distinct question", "",
              "Case IDs sharing the question text, then its rule types (\"no rule\" if none).", "",
              "| Case IDs | Rule types |", "|---|---|"]
    for q, cids in sorted(questions.items(), key=lambda kv: min(int(c.split("_")[1]) for c in kv[1])):
        pr = RP.parse(q)
        types = ", ".join(pr.types) if pr.rules else "no rule"
        if pr.unparsed:
            types += f" + unparsed({len(pr.unparsed)})"
        lines.append(f"| {', '.join(cids)} | {types} |")

    out = config.CODE_DIR / "docs" / "question_rules.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {out} ({len(questions)} questions, {len(by_type_q)} rule types)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
