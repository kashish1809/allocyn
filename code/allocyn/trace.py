"""Per-case JSONL traces: what was retrieved, what the cutoff hid, and each decision step."""
from __future__ import annotations

import json
from pathlib import Path


class Trace:
    def __init__(self, case_id: str) -> None:
        self.case_id = case_id
        self.events: list[dict] = []

    def step(self, name: str, **data) -> None:
        self.events.append({"case_id": self.case_id, "step": name, **data})

    def write(self, directory: Path) -> Path:
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{self.case_id}.jsonl"
        with path.open("w", encoding="utf-8", newline="\n") as fh:
            for e in self.events:
                fh.write(json.dumps(e, ensure_ascii=False, default=str, separators=(",", ":")) + "\n")
        return path


def retrieval(ds, req) -> tuple[dict, list[dict]]:
    """Records retrieved for the case, and every record hidden by the as_of cutoff."""
    as_of = req["as_of"]
    scopes = ds.case_scopes(req["case_id"])
    got = {"scopes": [], "deliveries": [], "outcome_reports": [], "secondary_reports": [], "ad_limits": [],
           "ab_tests": [], "video_segments": []}
    hidden: list[dict] = []
    for s in scopes:
        got["scopes"].append({"scope_id": s["scope_id"], "region": s["region"], "eligible": s["eligible"],
                              "max_spend_usd": s["max_spend_usd"]})
        for (sid, ad), rows in ds.limits_by_pair.items():
            if sid != s["scope_id"]:
                continue
            for r in rows:
                rec = {"limit_id": r["limit_id"], "ad_id": ad, "reported_on": r["reported_on"],
                       "effective_on": r["effective_on"]}
                if r["reported_on"] > as_of or r["effective_on"] > as_of:
                    hidden.append({"source_id": r["limit_id"], "kind": "ad_limit",
                                   "reason": f"effective {r['effective_on']} / reported {r['reported_on']} after {as_of}"})
                else:
                    got["ad_limits"].append(rec)
        for d in ds.scope_deliveries(s["scope_id"]):
            did = d["delivery_id"]
            got["deliveries"].append({"delivery_id": did, "ad_id": d["ad_id"], "date": d["delivery_date"]})
            for kind, rows, key in (("outcome_reports", ds.outcomes_by_delivery[did], "report_id"),
                                    ("secondary_reports", ds.secondary_by_delivery[did], "report_id"),
                                    ("video_segments", ds.segments_by_delivery.get(did, []), "segment_report_id"),
                                    ("ab_tests", ds.ab_by_delivery.get(did, []), "comparison_id")):
                for r in rows:
                    if r["reported_on"] > as_of:
                        hidden.append({"source_id": r[key], "kind": kind, "delivery_id": did,
                                       "reason": f"reported {r['reported_on']} after {as_of}"})
                    elif r[key] not in got[kind]:
                        got[kind].append(r[key])
    return got, hidden
