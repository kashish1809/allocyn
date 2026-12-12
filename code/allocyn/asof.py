"""Snapshot-in-force resolution at the request's as_of cutoff.

Rules (see plan section 2.1 / 2.5):
- Only rows with reported_on <= as_of are visible.
- Per (delivery, event) or (delivery, metric) the latest visible row is in force;
  a later signed review replaces an earlier cumulative count, never adds to it.
- A NULL count/numerator, or settles_on after as_of, means the result is pending.
- If no row is visible but one exists after the cutoff, the result is pending
  (it is still expected). If no row exists at all, it is unavailable.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

from .data import id_num

CONFIRMED = "confirmed"
PENDING = "pending"
UNAVAILABLE = "unavailable"
PARTIAL = "partial_window"


@dataclass
class Snapshot:
    status: str
    row: dict | None = None
    superseded: list[dict] = field(default_factory=list)
    after_cutoff: list[dict] = field(default_factory=list)


def _latest(rows: list[dict]) -> dict:
    return max(rows, key=lambda r: (r["reported_on"], id_num(r["report_id"])))


def _resolve(rows: list[dict], as_of: str, value_key: str) -> Snapshot:
    visible = [r for r in rows if r["reported_on"] <= as_of]
    later = sorted((r for r in rows if r["reported_on"] > as_of), key=lambda r: r["reported_on"])
    if not visible:
        return Snapshot(PENDING if later else UNAVAILABLE, None, [], later)
    row = _latest(visible)
    superseded = [r for r in visible if r is not row]
    settles = row.get("settles_on")
    if row[value_key] is None or (settles and settles > as_of):
        return Snapshot(PENDING, row, superseded, later)
    return Snapshot(CONFIRMED, row, superseded, later)


_NOT_QUALIFYING = re.compile(r"operational dashboard export|rolling \d+-day .* submissions", re.I)
_SIGNED = re.compile(r"\bsigned\b", re.I)


def is_qualifying_definition(definition: str | None) -> bool:
    """Operational dashboard exports count raw submissions, not the qualifying outcome."""
    return not (definition and _NOT_QUALIFYING.search(definition))


def outcome_snapshot(outcome_rows: list[dict], event: str, as_of: str,
                     signed_only: bool = False) -> Snapshot:
    rows = [r for r in outcome_rows
            if r["stage"] == "outcome" and r["event"] == event
            and is_qualifying_definition(r.get("measurement_definition"))]
    if signed_only:
        signed = [r for r in rows if _SIGNED.search(r.get("measurement_definition") or "")]
        rows = signed or rows
    return _resolve(rows, as_of, "count")


def funnel_snapshots(outcome_rows: list[dict], as_of: str) -> dict[str, Snapshot]:
    events = {r["event"] for r in outcome_rows if r["stage"] == "funnel"}
    return {
        e: _resolve([r for r in outcome_rows if r["stage"] == "funnel" and r["event"] == e], as_of, "count")
        for e in sorted(events)
    }


def secondary_snapshot(secondary_rows: list[dict], metric: str, as_of: str,
                       delivery_date: str | None = None) -> Snapshot:
    # Only the request's own metric counts; differently named metrics are other measures.
    rows = [r for r in secondary_rows if r["metric"] == metric]
    snap = _resolve(rows, as_of, "numerator")
    if snap.status == CONFIRMED and delivery_date and snap.row.get("window_days"):
        days = (date.fromisoformat(snap.row["reported_on"]) - date.fromisoformat(delivery_date)).days
        if days < snap.row["window_days"]:
            snap.status = PARTIAL
    if snap.status == CONFIRMED and not snap.row["denominator"]:
        snap.status = UNAVAILABLE
    return snap


def combine_status(statuses: list[str]) -> str:
    """Pool statuses across the deliveries of one (ad, scope) pair."""
    if not statuses:
        return UNAVAILABLE
    for s in (PENDING, PARTIAL, UNAVAILABLE):
        if s in statuses:
            return s
    return CONFIRMED
