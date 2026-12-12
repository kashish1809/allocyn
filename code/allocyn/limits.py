"""Ad-limit version in force at as_of, plus reason-text classification.

Rules (plan section 2.2 / 2.3):
- Candidates: reported_on <= as_of and effective_on <= as_of. Rows that take effect
  later ("next allocation window", "next release", "next-cycle revision") are ignored.
- In force: max effective_on, then max reported_on, then highest limit_id.
- remaining_capacity (units) caps spend at capacity x cost per outcome.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .data import Dataset, id_num

_TAG_PATTERNS = {
    "indivisible": re.compile(r"\bindivisible\b|no partial placement", re.I),
    "finance_terms": re.compile(r"contribution (?:is )?\$[\d.,]+", re.I),
    "creative_restriction": re.compile(
        r"only cleared render|names the other market|artwork showing|creative names", re.I),
    "non_transferable": re.compile(r"cannot be transferred|not transferable", re.I),
    "test_slot": re.compile(r"per arm|each arm|test slot", re.I),
    "provisional": re.compile(r"\bprovisional\b|\bearlier\b", re.I),
}

_CONTRIB = re.compile(r"contribution (?:is )?\$([\d.,]+)", re.I)
_BEFORE_INCENTIVE = re.compile(r"before the per-order incentive", re.I)


def reason_tags(reason: str | None) -> set[str]:
    reason = reason or ""
    return {tag for tag, pat in _TAG_PATTERNS.items() if pat.search(reason)}


@dataclass
class LimitInForce:
    row: dict | None
    tags: set[str] = field(default_factory=set)
    ignored: list[dict] = field(default_factory=list)  # superseded or not yet effective

    @property
    def max_spend(self) -> float | None:
        return None if self.row is None else self.row["max_spend_usd"]

    @property
    def capacity(self) -> int | None:
        return None if self.row is None else self.row["remaining_capacity"]

    @property
    def contribution_per_outcome(self) -> float | None:
        if self.row is None or "finance_terms" not in self.tags:
            return None
        m = _CONTRIB.search(self.row["reason"] or "")
        return float(m.group(1).replace(",", "")) if m else None

    @property
    def contribution_before_incentive(self) -> bool:
        return bool(self.row and _BEFORE_INCENTIVE.search(self.row["reason"] or ""))

    def spend_cap(self, cost_per_outcome: float | None) -> float | None:
        """Spend cap in USD from this limit; None means no ad-level cap."""
        if self.row is None:
            return None
        cap = self.max_spend
        cap_units = self.capacity
        if cap_units is not None:
            if cap_units <= 0:
                return 0.0
            if cost_per_outcome:
                unit_cap = cap_units * cost_per_outcome
                cap = unit_cap if cap is None else min(cap, unit_cap)
        return cap


def resolve(ds: Dataset, scope_id: str, ad_id: str, as_of: str) -> LimitInForce:
    rows = ds.limits_by_pair.get((scope_id, ad_id), [])
    valid = [r for r in rows if r["reported_on"] <= as_of and r["effective_on"] <= as_of]
    if not valid:
        return LimitInForce(None, set(), list(rows))
    row = max(valid, key=lambda r: (r["effective_on"], r["reported_on"], id_num(r["limit_id"])))
    return LimitInForce(row, reason_tags(row["reason"]), [r for r in rows if r is not row])
