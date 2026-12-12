"""Creative facts per case: ad copy, media paths, video segment engagement, peer comparability.

Everything here is deterministic. Image and video *content* (what a frame shows) is read
by the vision model in Phase 4; this module only works from records and file names.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import request_parse as RP
from .data import Dataset, id_num

_SENT = re.compile(r"(?<=[.!?])\s+|\n")
_IDS = re.compile(r"\b(ad_\d+|delivery_\d+)\b")


def fmt_ms(ms: int) -> str:
    """mm:ss from the start of the linked original video; exact milliseconds only when not whole.

    7800 -> 00:07.8, 3212 -> 00:03.212, 4000 -> 00:04 (no rounding, so bounds match the segment table).
    """
    sec, rem = divmod(int(ms), 1000)
    m, s = divmod(sec, 60)
    base = f"{m:02d}:{s:02d}"
    return base if rem == 0 else f"{base}.{rem:03d}".rstrip("0")


def window(start_ms: int, end_ms: int) -> str:
    return f"{fmt_ms(start_ms)}–{fmt_ms(end_ms)}"


def copy_lines(ad: dict) -> list[str]:
    return [s.strip() for s in _SENT.split(ad.get("ad_copy") or "") if s.strip()]


@dataclass
class Segment:
    segment_id: str
    delivery_id: str
    ad_id: str
    scope_id: str
    start_ms: int
    end_ms: int
    playbacks: int
    cta_clicks: int
    reported_on: str

    @property
    def cta_per_100(self) -> float | None:
        return round(100 * self.cta_clicks / self.playbacks, 2) if self.playbacks else None

    @property
    def window(self) -> str:
        return window(self.start_ms, self.end_ms)


@dataclass
class AdCreative:
    ad_id: str
    source: str
    brand: str | None
    copy: list[str]
    cta: str | None
    images: list[str]
    videos: list[str]
    segments: list[Segment] = field(default_factory=list)  # visible at as_of, case deliveries only

    @property
    def opening(self) -> Segment | None:
        return min(self.segments, key=lambda s: (s.start_ms, id_num(s.segment_id)), default=None)

    def segments_through(self, seg: Segment) -> list[Segment]:
        """Opening through `seg` in the same delivery: the window an opening edit would replace."""
        return [s for s in self.segments if s.delivery_id == seg.delivery_id and s.start_ms <= seg.start_ms]

    def best_later_segment(self) -> Segment | None:
        """Highest CTA-per-100-playbacks segment after the opening, if it beats the opening."""
        op = self.opening
        later = [s for s in self.segments if op and s.start_ms > op.start_ms and s.cta_per_100 is not None]
        if not op or not later:
            return None
        best = max(later, key=lambda s: (s.cta_per_100, -s.start_ms))
        return best if (op.cta_per_100 or 0) < best.cta_per_100 else None


def ad_creative(ds: Dataset, ad_id: str, as_of: str | None = None,
                delivery_ids: set[str] | None = None) -> AdCreative:
    ad = ds.ads[ad_id]
    paths = ad["media_paths"]
    segs = []
    for did in sorted(delivery_ids or ()):
        d = ds.deliveries[did]
        if d["ad_id"] != ad_id:
            continue
        for v in ds.segments_by_delivery.get(did, []):
            if as_of and v["reported_on"] > as_of:
                continue
            segs.append(Segment(v["segment_report_id"], did, ad_id, d["scope_id"], v["segment_start_ms"],
                                v["segment_end_ms"], v["playbacks_at_start"] or 0, v["cta_clicks"] or 0,
                                v["reported_on"]))
    segs.sort(key=lambda s: (s.delivery_id, s.start_ms))
    return AdCreative(
        ad_id=ad_id, source=ad["ad_source"], brand=ad.get("brand"), copy=copy_lines(ad), cta=ad.get("cta"),
        images=[p for p in paths if not p.lower().endswith((".mp4", ".mov", ".webm"))],
        videos=[p for p in paths if p.lower().endswith((".mp4", ".mov", ".webm"))],
        segments=segs,
    )


# --------------------------------------------------------------------------- peers

def _norm(text: str | None) -> str:
    return re.sub(r"\W+", " ", (text or "").lower()).strip()


def outcome_profile(ds: Dataset, ad_id: str, event: str, as_of: str, scope_ids: set[str] | None = None) -> dict:
    """Measurement definitions and windows behind an ad's outcome and secondary reports."""
    defs, windows, events = set(), set(), set()
    for d in ds.deliveries.values():
        if d["ad_id"] != ad_id or (scope_ids and d["scope_id"] not in scope_ids):
            continue
        for o in ds.outcomes_by_delivery[d["delivery_id"]]:
            if o["stage"] == "outcome" and o["reported_on"] <= as_of:
                events.add(o["event"])
                if o["measurement_definition"]:
                    defs.add(o["measurement_definition"])
        for s in ds.secondary_by_delivery[d["delivery_id"]]:
            if s["reported_on"] <= as_of and s["window_days"] is not None:
                windows.add(int(s["window_days"]))
    return {"events": sorted(events), "definitions": sorted(defs), "windows": sorted(windows)}


def case_peers(ds: Dataset, req: dict, case_ads: list[str]) -> list[str]:
    """Peer ads named in the question (by ad or delivery id), else peers sharing the case's campaign."""
    q = req["question"]
    named = []
    for tok in _IDS.findall(q):
        ad = ds.deliveries[tok]["ad_id"] if tok.startswith("delivery_") and tok in ds.deliveries else tok
        if ad in ds.ads and ds.ads[ad]["ad_source"] == "peer" and ad not in named:
            named.append(ad)
    if named:
        return named
    campaigns = {ds.ads[a]["campaign_id"] for a in case_ads}
    return [a["ad_id"] for a in ds.ads.values()
            if a["ad_source"] == "peer" and (a["campaign_id"] in campaigns or (a.get("brand") and a["brand"] in q))]


def peer_comparability(ds: Dataset, req: dict, peer_id: str, client_ads: list[str], client_scopes: set[str]) -> dict:
    """A peer is a benchmark only when outcome event, measurement definition and window all match."""
    client = {"events": set(), "definitions": set(), "windows": set()}
    for a in client_ads:
        p = outcome_profile(ds, a, req["success_event"], req["as_of"], client_scopes)
        for k in client:
            client[k] |= set(p[k])
    peer = outcome_profile(ds, peer_id, req["success_event"], req["as_of"])
    reasons = []
    if req["success_event"] not in peer["events"]:
        reasons.append(f"peer reports {', '.join(peer['events']) or 'no outcome event'}, not {req['success_event']}")
    cdefs = {_norm(d) for d in client["definitions"]}
    pdefs = {_norm(d) for d in peer["definitions"]}
    if pdefs and cdefs and not (pdefs & cdefs):
        reasons.append("measurement definitions differ")
    if peer["windows"] and client["windows"] and not (set(peer["windows"]) & client["windows"]):
        reasons.append(f"window {peer['windows']} days vs client {sorted(client['windows'])} days")
    if not peer["events"]:
        reasons.append("no peer outcome report by the cutoff")
    named = set(_IDS.findall(req["question"]))
    peer_deliveries = sorted((d["delivery_id"] for d in ds.deliveries.values()
                              if d["ad_id"] == peer_id and d["delivery_date"] <= req["as_of"]), key=id_num)
    cited = [d for d in peer_deliveries if d in named] or peer_deliveries[:1]
    return {"peer_ad_id": peer_id, "comparable": not reasons, "reasons": reasons, "delivery_ids": cited,
            "peer_definitions": peer["definitions"], "peer_windows": peer["windows"]}


# --------------------------------------------------------------------------- recommendations

def needs_creative(pr: RP.ParsedRequest) -> bool:
    return any(pr.has(t) for t in ("creative_or_test_ask", "peer_benchmark", "creative_condition",
                                    "test_price", "test_slot", "test_date", "test_design_rules"))


def recommend(ds: Dataset, req: dict, pr: RP.ParsedRequest, base_ad: str | None,
              creatives: dict[str, AdCreative], peers: list[dict]) -> list[dict]:
    """Deterministic creative ideas. Phase 4 may rewrite the wording, never the references."""
    if not base_ad or not needs_creative(pr):
        return []
    c = creatives[base_ad]
    best = c.best_later_segment()
    if best:
        op = c.opening
        return [{
            "ad_variant_id": base_ad,
            "element": "video opening",
            "proposed_change": f"Open with the {best.window} segment instead of the current opening.",
            "reference": best.window,
            "reason": (f"That segment drew {best.cta_clicks} CTA clicks from {best.playbacks} playbacks "
                       f"({best.cta_per_100:g} per 100) versus {op.cta_per_100:g} per 100 in the opening "
                       f"{op.window}."),
            "source_id": best.segment_id,
        }]
    if c.copy:
        return [{
            "ad_variant_id": base_ad,
            "element": "opening line of copy",
            "proposed_change": "Test a first line that names the qualifying step before the current opening line.",
            "reference": c.copy[0],
            "reason": "Copy changes can be tested with audience, CTA, offer and placement held fixed.",
            "source_id": base_ad,
        }]
    return []
