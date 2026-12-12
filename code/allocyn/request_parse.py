"""Question-level rule parsing.

Each request question is split into sentences. Every sentence is offered to a
set of regex parsers; a parser that matches yields a Rule with a type, extracted
parameters and where the rule is applied:

    filter      candidate filtering (allocate.py)
    metrics     metric calculation (metrics.py)
    allocation  allocation constraints / mode (allocate.py)
    default     behaviour Phase 1 already implements; recorded for traceability
    test        proposed-test inputs (Phase 3)
    creative    creative recommendation inputs (Phase 3)
    evidence    citation-only inputs (Phase 3)
    info        restates request fields or narrative context

Sentences that match no parser but look rule-bearing (limits, caps, money,
percentages, "only", "must"...) are returned as unparsed and sent to
`extract_leftover`, a stub until the Phase 4 LLM extractor exists.

No parser references a case_id or a specific ad; parameters come from the text.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache

_MONTHS = ("January|February|March|April|May|June|July|August|September|October|"
           "November|December")
_NUMBER_WORDS = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
                 "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
_NUM = r"(\d+(?:\.\d+)?|zero|one|two|three|four|five|six|seven|eight|nine|ten)"
_MONEY = r"\$([\d,]+(?:\.\d+)?)"
_DATE = r"(\d{4}-\d{2}-\d{2})"


def _n(text: str) -> float:
    t = text.strip().lower().replace(",", "")
    return float(_NUMBER_WORDS[t]) if t in _NUMBER_WORDS else float(t)


@dataclass
class Rule:
    type: str
    applied_in: str
    sentence: str
    params: dict = field(default_factory=dict)


@dataclass
class ParsedRequest:
    rules: list[Rule]
    unparsed: list[str]
    sentences: list[str]

    def of(self, rule_type: str) -> list[Rule]:
        return [r for r in self.rules if r.type == rule_type]

    def first(self, rule_type: str) -> Rule | None:
        found = self.of(rule_type)
        return found[0] if found else None

    def has(self, rule_type: str) -> bool:
        return any(r.type == rule_type for r in self.rules)

    @property
    def types(self) -> list[str]:
        return sorted({r.type for r in self.rules})


# --------------------------------------------------------------------------- parsers
# Each parser: (rule_type, applied_in, compiled regex, extractor(match, sentence) -> params | None)

def _p_min_evidence(m, s):
    return {"min_outcomes": int(m.group(1))}


def _p_shared_cap_members(m, s):
    return {"ads": re.findall(r"ad_\d+", s)}


def _p_shared_cap_value(m, s):
    return {"effective_on": m.group(1), "cap_usd": _n(m.group(3)), "tense": m.group(2)}


def _p_value_terms(m, s):
    per_ad = {ad: _n(v) for v, ad in re.findall(_MONEY + r"(?: per qualifying \w+)? for (ad_\d+)", s)}
    return {"effective_on": m.group(1), "per_ad": per_ad} if per_ad else None


def _p_bundle_single(m, s):
    return {"name": m.group(1).strip(), "legs": [{"region": m.group(4).strip(), "ad_id": m.group(3),
            "spend_usd": _n(m.group(2)), "outcomes": _n(m.group(5))}],
            "installs": _n(m.group(6)), "secondary_events": _n(m.group(7))}


def _p_bundle_multi(m, s):
    legs = [{"region": reg.strip(), "ad_id": ad, "spend_usd": _n(amt), "outcomes": _n(out)}
            for amt, reg, ad, out in re.findall(
                _MONEY + r" on ([A-Z][\w .’'–-]*?) (ad_\d+) for " + _NUM, s)]
    return {"name": m.group(1).strip(), "legs": legs} if legs else None


def _p_bundle_projection(m, s):
    pairs = re.findall(_NUM + r"(?: \w+)? from " + _NUM + r" ([A-Z][\w .’'–-]*?) installs", s)
    return {"per_region": [{"region": reg.strip(), "secondary_events": _n(a), "installs": _n(b)}
                           for a, b, reg in pairs]}


def _p_market_cap(m, s):
    return {"limit_pct": _n(m.group(1))}


def _p_second_check(m, s):
    return {"metric_hint": m.group(2).strip(), "required_value": _n(m.group(1))}


def _p_worst_case_cohort(m, s):
    return {"cohort": _n(m.group(1)), "adjudicated": _n(m.group(2)), "unresolved": _n(m.group(3))}


def _p_worst_case_recorded(m, s):
    return {"recorded_events": _n(m.group(1)), "adjudicated": _n(m.group(2))}


def _p_worst_case_denominator(m, s):
    return {"max_added_per_unresolved": 1, "denominator": _n(m.group(1))}


def _p_creative_requirement(m, s):
    return {"phrase": m.group(1).strip()}


def _p_reference_extract(m, s):
    return {"delivery_id": m.group(1)}


def _p_audited_rate(m, s):
    return {"limit_pct": _n(m.group(1))}


def _p_test_price(m, s):
    p = {"per_arm_usd": _n(m.group(1))}
    fee = re.search(r"one-time " + _MONEY + r" setup fee", s)
    if fee:
        p["setup_fee_usd"] = _n(fee.group(1))
    return p


def _p_test_date(m, s):
    return {"date_text": m.group(1)}


def _p_test_slot(m, s):
    reg = re.search(r"test slot in ([A-Z][\w .’'–-]+?) using", s)
    return {"region": reg.group(1).strip()} if reg else {}


def _p_test_condition(m, s):
    return {"ad_id": m.group(1), "condition": "settled count of zero"}


def _p_objective_restatement(m, s):
    return {"budget_usd": _n(m.group(1)), "limit_pct": _n(m.group(2))}


def _p_budget_statement(m, s):
    return {"budget_usd": _n(m.group(1))}


_I = re.I
PARSERS: list[tuple[str, str, re.Pattern, object]] = [
    # --- allocation-changing rules
    ("min_evidence", "filter", re.compile(r"Require at least (\d+) confirmed outcomes", _I), _p_min_evidence),
    ("shared_cap", "allocation", re.compile(r"shared cap covers (ad_\d+) and (ad_\d+)", _I), _p_shared_cap_members),
    ("shared_cap", "allocation",
     re.compile(r"shared cap published and effective on " + _DATE + r" (was|is) " + _MONEY, _I), _p_shared_cap_value),
    ("value_terms", "metrics",
     re.compile(r"contribution terms published and effective on " + _DATE + r" are", _I), _p_value_terms),
    ("value_terms_net_of_credits", "metrics", re.compile(r"already reflect returns and offer credits", _I), None),
    ("full_budget_alternatives", "allocation", re.compile(r"full-budget alternatives", _I), None),
    ("at_most_one_option", "allocation",
     re.compile(r"Use at most one|Book at most one complete block|book just one|buy one .{0,40}block|"
                r"Choose one of the two current fixed|room for one paid media reservation|reserved one .{0,40}block|"
                r"can reserve only one|^Pick the block|choose the better economic booking|compare the whole bookings|"
                r"Compare the two signed reservations|choose which version to reserve|must reserve one|"
                r"pick the lowest-cost eligible cut", _I),
     None),
    ("positive_net_only", "allocation",
     re.compile(r"leave the budget unallocated if neither offers positive net|"
                r"leave the money open if neither has positive value", _I), None),
    ("hold_if_none_qualifies", "default", re.compile(r"leave the budget open if neither qualifies", _I), None),
    ("no_partial_blocks", "allocation", re.compile(r"No partial blocks|cannot be prorated", _I), None),
    ("projection_rule", "allocation",
     re.compile(r"project whole qualifying outcomes|Round the projected count down|divide its quoted budget", _I), None),
    ("net_value_formula", "metrics",
     re.compile(r"subtract the per-order incentive|signed contribution for each form of the ad|"
                r"signed contribution terms for each ad|signed basket contribution|published offer credit|"
                r"product mix contribution and offer credit|maximize the contribution from", _I), None),
    ("bundle_option", "allocation",
     re.compile(r"^([A-Z][\w ]+?): spend " + _MONEY + r" on (ad_\d+) in ([A-Z][\w .’'–-]*?) for " + _NUM +
                r" qualifying \w+ from " + _NUM + r" installs with " + _NUM + r" expected", _I), _p_bundle_single),
    ("bundle_option", "allocation",
     re.compile(r"^([A-Z][\w -]+?bundle): spend ", _I), _p_bundle_multi),
    ("bundle_projection", "allocation", re.compile(r"^The bundle projects ", _I), _p_bundle_projection),
    ("bundle_rules", "allocation",
     re.compile(r"Buy each option at most once|bundle overlaps both standalone|fixed booking options|"
                r"Use the SQLite scope and current ad caps|combined projected|account-wide \d+% rate", _I), None),
    ("per_market_secondary_cap", "allocation",
     re.compile(r"also a " + _NUM + r"% \w+ cap in every funded market", _I), _p_market_cap),
    ("second_check", "filter",
     re.compile(r"Require " + _NUM + r" ([\w -]+?) in the separate", _I), _p_second_check),
    ("second_check_gate", "filter",
     re.compile(r"Spend only if both safety checks pass|clean live-mode audit|apply separately", _I), None),
    ("worst_case", "metrics",
     re.compile(r"fixed " + _NUM + r"-\w+ cohort: " + _NUM + r" have been adjudicated and " + _NUM + r" are unresolved", _I),
     _p_worst_case_cohort),
    ("worst_case", "metrics",
     re.compile(r"records " + _NUM + r" \w+ among the " + _NUM + r" adjudicated", _I), _p_worst_case_recorded),
    ("worst_case", "metrics",
     re.compile(r"each unresolved \w+ can add at most one \w+ and that the denominator stays " + _NUM, _I),
     _p_worst_case_denominator),
    ("worst_case", "metrics", re.compile(r"worst-case rate|assume no new reports after the request cutoff", _I), None),
    ("creative_requirement", "filter",
     re.compile(r"Placement approval requires the shipped creative to use (.+?)\.?$", _I), _p_creative_requirement),
    ("signed_reconciliation", "metrics",
     re.compile(r"latest signed [\w -]*reconciliation available at the cutoff replaces", _I), None),
    ("operational_export_not_outcome", "metrics",
     re.compile(r"dashboard export marked operational|dashboard has a newer result", _I), None),

    # --- creative/vision conditions: parsed, applied once creative inspection exists (Phase 3/4)
    ("creative_condition", "creative",
     re.compile(r"signed conditions|production rule|must run in full|placement crop|shows the correct location|"
                r"no other store address|signed render|signed creative and destination|trafficking note|"
                r"production sign-off|production note|signed storefront artwork|art and button|inventory note|"
                r"inventory requirement|approved SKU presentation|required screen|keep visible|must be displayed|"
                r"must survive|must be retained|No other asset changes|No alternate artwork|signed placement note|"
                r"If the placement is blocked|Identify the matching image", _I), None),

    # --- secondary-limit restatements (the request's operator and limit already drive the check)
    ("secondary_limit_restatement", "default",
     re.compile(r"\b(?:ceiling|floor)\b|protect the verification limit|Apply the operator in the request|"
                r"minimum share of relevant companies|pass the floor", _I), None),
    # --- allocation instructions the Phase 1 greedy already follows
    ("rollout_default", "default",
     re.compile(r"Commit only to the strongest eligible|Reserve the new inventory for the prompts|"
                r"Commit the dollars that can be backed now|Show a spending order|order in which to reserve|"
                r"leave room where a booking cap binds|Commit the current budget by market|"
                r"Reserve the ad that buys .{0,80} most efficiently|to reserve the next slot|reserve the supported spend|"
                r"keep the .{0,30}creative the same across both bookings if the local evidence|"
                r"Using only today's evidence|must commit today|Rank ads that pass", _I), None),

    # --- defaults already implemented in Phase 1
    ("settled_secondary", "default", re.compile(r"settled historical secondary rate", _I), None),
    ("latest_snapshot", "default",
     re.compile(r"latest published snapshot even if|If the latest audit is pending, defer", _I), None),
    ("available_room", "default", re.compile(r"Use the available room in each approved market", _I), None),
    ("rollout_first", "default",
     re.compile(r"rollout .{0,60}first|First book|fund the approved rollout placements|"
                r"fully booked up to the signed cap|After reserving the eligible", _I), None),
    ("audited_rate", "default", re.compile(r"The audited rate must be at least " + _NUM + "%", _I), _p_audited_rate),
    ("audited_rate_definition", "default",
     re.compile(r"^Divide audited|includes (?:starts|people|sessions)|excludes failed deliveries|"
                r"corrected retry|audit combines|audit includes", _I), None),
    ("closed_market", "default",
     re.compile(r"is closed for this buy|out of .{0,30}slots|stopped taking appointments|has ended|"
                r"already assigned the .{0,30}spend|has no remaining", _I), None),
    ("counting_rule", "default",
     re.compile(r"^(?:Count|Credit|Treat)\b|\bcounts? (?:once|after)\b|\bis one success\b|^Only .{0,80} count\.?$|"
                r"^Use (?:paid, fulfilled|fulfilled orders|retained orders|the first paid)|^Give the ad credit only|"
                r"^The account counts|^A rollout success is|^Billing will credit|each count only when", _I), None),

    # --- test inputs (Phase 3)
    ("test_price", "test", re.compile(_MONEY + r" of media (?:per|for each) arm", _I), _p_test_price),
    ("test_price", "test", re.compile(r"experiment at " + _MONEY + r" of media for each arm", _I), _p_test_price),
    ("test_price", "test", re.compile(_MONEY + r"-per-arm minimum", _I), _p_test_price),
    ("test_date", "test",
     re.compile(r"((?:report|settle|result|readout|review)[\w ]{0,20} (?:by|on) (?:the )?(?:" + _MONTHS + r") \d+|"
                r"settled result by (?:" + _MONTHS + r") \d+|(?:" + _MONTHS + r") \d+ result deadline|"
                r"by the (?:" + _MONTHS + r") \d+ readout)", _I), _p_test_date),
    ("test_slot", "test",
     re.compile(r"separate test slot|signed test inventory|approved slot quotes|enrollment roster|"
                r"price the (?:test|London video experiment)|Choose the larger sample", _I), _p_test_slot),
    ("test_condition", "test",
     re.compile(r"follow-up creative test for (ad_\d+) only if the current cohort has a settled count of zero", _I),
     _p_test_condition),
    ("test_design_rules", "test",
     re.compile(r"Keep the currently approved cue|Specify the comparison, what would justify switching|"
                r"Preserve the PDF|Keep the general PDF", _I), None),

    # --- creative / comparison / evidence asks (Phase 3)
    ("creative_or_test_ask", "creative",
     re.compile(r"\b(?:propose|recommend|suggest|design|draft|sketch|specify|write)\b.{0,80}"
                r"\b(?:test|comparison|edit|brief|idea|cut|change|sentence)\b|timestamp|draft creative question|"
                r"brief for|new still|opening edit|A/B|test is awaiting approval|"
                r"\b(?:specify|propose|design)\b.{0,60}\b(?:follow-up|rerun)\b|next test need|"
                r"reserve the .{0,40}follow-up", _I), None),
    ("completed_comparison", "creative",
     re.compile(r"completed (?:comparison|test|arms|trial)|finished test|A/B report|existing experiment|"
                r"reconstruct the .{0,30}experiment|past readout|finished A/B|assigned-arm readout|"
                r"delivery blocks behind the reported|credits a single creative edit|credits one creative", _I), None),
    ("peer_benchmark", "creative",
     re.compile(r"\bpeer\b|to set an engagement target|usable benchmark|overseas|competitor|borrow that angle|"
                r"past campaign report looks stronger|Ford Pro UK", _I), None),
    ("reference_extract", "evidence", re.compile(r"Use (delivery_\d+) as the reference extract", _I),
     _p_reference_extract),

    # --- analysis the rationale must report (Phase 3 templates)
    ("analysis_ask", "rationale",
     re.compile(r"largest number of .{0,40} could tolerate|calculate the rate if one|dollar impact if one|"
                r"whether a second \w+ inside the same|highest .{0,40}count in the archive|how close .{0,60}ceiling|"
                r"would still have room|could still expand|pending (?:variant|candidate) would|claims per \$100|"
                r"treating a result exactly at the quality floor|reached the intended buyers|"
                r"what to wait for if the edit is not ready|propose one way to reduce", _I), None),
    ("completed_comparison", "creative",
     re.compile(r"Reconcile the assignment audit|Compare what the two delivered cuts actually show", _I), None),

    # --- restatements and narrative context
    ("objective_restatement", "info", re.compile(r"This request is to maximize the contribution", _I), None),
    ("narrative", "info", re.compile(r"wants to reserve the .{0,40} before the review closes", _I), None),
    ("objective_restatement", "info",
     re.compile(r"earns the next " + _MONEY + r" when the client is optimizing for .+ caps .+ at " + _NUM + "%", _I),
     _p_objective_restatement),
    ("budget_statement", "info",
     re.compile(r"(?:commit the last|has|next|one more|split|with|the|existing|today's) " + _MONEY, _I),
     _p_budget_statement),
    ("funnel_vs_outcome", "info", re.compile(r"and the final result disagree|ranks ads by installs|counts individual|"
                                             r"form-submission story|install chart", _I), None),
    ("operating_cutoff", "info", re.compile(r"before the next operating cutoff|before the booking deadline", _I), None),
]

# A sentence with any of these and no parser is treated as possibly rule-bearing.
_RULE_TRIGGER = re.compile(
    r"\b(?:at least|at most|only|must|require[sd]?|cap|caps|limit|ceiling|floor|reserve|split|exclude[sd]?|"
    r"no more than|per arm|fee|minimum|maximum|never|do not|cannot|unless|if)\b|\$\d|\d+%", re.I)

_SENT_SPLIT = re.compile(r"(?<=[.?!’”])\s+(?=[A-Z“\"‘])")


def split_sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENT_SPLIT.split(text.strip()) if s.strip()]


def extract_leftover(sentence: str) -> dict:
    """Phase 4 hook: LLM (gpt-oss-20b) extraction for sentences no regex handles."""
    return {"status": "unparsed", "sentence": sentence}


@lru_cache(maxsize=None)
def parse(question: str) -> ParsedRequest:
    rules: list[Rule] = []
    unparsed: list[str] = []
    sentences = split_sentences(question)
    for s in sentences:
        matched = False
        for rtype, where, pat, fn in PARSERS:
            m = pat.search(s)
            if not m:
                continue
            params = fn(m, s) if fn else {}
            if params is None:
                continue
            rules.append(Rule(rtype, where, s, params))
            matched = True
        if not matched and not s.endswith("?") and _RULE_TRIGGER.search(s):
            unparsed.append(s)
    return ParsedRequest(rules, unparsed, sentences)


# --------------------------------------------------------------------------- derived views

def shared_caps(pr: ParsedRequest, as_of: str) -> list[dict]:
    """Shared caps in force at as_of: [{'ads': [...], 'cap_usd': x, 'effective_on': d}]."""
    members = [r.params["ads"] for r in pr.of("shared_cap") if "ads" in r.params]
    values = [r.params for r in pr.of("shared_cap") if "cap_usd" in r.params]
    if not members or not values:
        return []
    in_force = [v for v in values if v["effective_on"] <= as_of]
    if not in_force:
        return []
    cur = max(in_force, key=lambda v: v["effective_on"])
    return [{"ads": members[0], "cap_usd": cur["cap_usd"], "effective_on": cur["effective_on"]}]


def value_terms(pr: ParsedRequest, as_of: str) -> dict | None:
    """Per-ad value per qualifying outcome from the question, if published by as_of."""
    for r in pr.of("value_terms"):
        if r.params["effective_on"] <= as_of:
            return {"per_ad": r.params["per_ad"], "effective_on": r.params["effective_on"],
                    "net_of_incentive": pr.has("value_terms_net_of_credits")}
    return None


def worst_case(pr: ParsedRequest) -> dict | None:
    if not pr.has("worst_case"):
        return None
    merged: dict = {}
    for r in pr.of("worst_case"):
        merged.update(r.params)
    needed = {"unresolved", "recorded_events", "denominator"}
    return merged if needed <= merged.keys() else None


def bundle_options(pr: ParsedRequest) -> dict | None:
    opts = [dict(r.params) for r in pr.of("bundle_option")]
    if not opts:
        return None
    proj = pr.first("bundle_projection")
    for o in opts:
        if "installs" not in o and proj:
            o["per_region"] = proj.params["per_region"]
    market = pr.first("per_market_secondary_cap")
    return {"options": opts, "per_market_limit_pct": market.params["limit_pct"] if market else None}


def single_choice(pr: ParsedRequest) -> bool:
    return pr.has("at_most_one_option") or pr.has("full_budget_alternatives")
