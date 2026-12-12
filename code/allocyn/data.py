"""Read-only loaders for the kickoff dataset, indexed for per-case retrieval."""
from __future__ import annotations

import csv
import sqlite3
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from . import config


def _read_table(db_file: Path, table: str) -> list[dict]:
    # mode=ro guarantees the dataset is never written.
    conn = sqlite3.connect(f"file:{db_file}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in conn.execute(f'SELECT * FROM "{table}"')]
    finally:
        conn.close()


def _num(value: str) -> float | None:
    value = (value or "").strip()
    return float(value) if value else None


def _load_requests(path: Path, source: str) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    out = []
    for r in rows:
        out.append({
            **r,
            "source": source,
            "budget_usd": _num(r["budget_usd"]) or 0.0,
            "outcome_value_usd": _num(r["outcome_value_usd"]),
            "incentive_cost_usd": _num(r["incentive_cost_usd"]),
            "secondary_limit_pct": _num(r["secondary_limit_pct"]),
        })
    return out


def id_num(identifier: str) -> int:
    """Numeric suffix of IDs like 'outcome-report_1713' for stable tie-breaks."""
    tail = identifier.rsplit("_", 1)[-1]
    return int(tail) if tail.isdigit() else -1


@dataclass
class Dataset:
    requests: dict[str, dict] = field(default_factory=dict)
    scored_ids: list[str] = field(default_factory=list)
    sample_ids: list[str] = field(default_factory=list)
    ads: dict[str, dict] = field(default_factory=dict)
    scopes: dict[str, dict] = field(default_factory=dict)
    scopes_by_case: dict[str, list[dict]] = field(default_factory=lambda: defaultdict(list))
    deliveries: dict[str, dict] = field(default_factory=dict)
    deliveries_by_scope: dict[str, list[dict]] = field(default_factory=lambda: defaultdict(list))
    outcomes_by_delivery: dict[str, list[dict]] = field(default_factory=lambda: defaultdict(list))
    secondary_by_delivery: dict[str, list[dict]] = field(default_factory=lambda: defaultdict(list))
    limits_by_pair: dict[tuple[str, str], list[dict]] = field(default_factory=lambda: defaultdict(list))
    ab_by_comparison: dict[str, list[dict]] = field(default_factory=lambda: defaultdict(list))
    ab_by_delivery: dict[str, list[dict]] = field(default_factory=lambda: defaultdict(list))
    segments_by_delivery: dict[str, list[dict]] = field(default_factory=lambda: defaultdict(list))

    def case_scopes(self, case_id: str) -> list[dict]:
        return self.scopes_by_case.get(case_id, [])

    def scope_deliveries(self, scope_id: str, ad_id: str | None = None) -> list[dict]:
        rows = self.deliveries_by_scope.get(scope_id, [])
        return [d for d in rows if ad_id is None or d["ad_id"] == ad_id]


def load(dataset_dir: Path | None = None) -> Dataset:
    base = dataset_dir or config.DATASET_DIR
    ds = Dataset()

    scored = _load_requests(base / config.SCORED_REQUESTS.name, "scored")
    sample = _load_requests(base / config.SAMPLE_REQUESTS.name, "sample")
    for r in scored + sample:
        ds.requests[r["case_id"]] = r
    ds.scored_ids = [r["case_id"] for r in scored]
    ds.sample_ids = [r["case_id"] for r in sample]

    def table(name: str) -> list[dict]:
        return _read_table(base / config.SQLITE_FILES[name], name)

    for a in table("ads"):
        paths = [p.strip() for p in (a["media_path"] or "").split("\n") if p.strip()]
        a["media_paths"] = paths
        ds.ads[a["ad_id"]] = a
    for s in table("case_scopes"):
        ds.scopes[s["scope_id"]] = s
        if s["case_id"] is not None:
            ds.scopes_by_case[s["case_id"]].append(s)
    for d in table("delivery_report"):
        ds.deliveries[d["delivery_id"]] = d
        ds.deliveries_by_scope[d["scope_id"]].append(d)
    for o in table("outcome_reports"):
        ds.outcomes_by_delivery[o["delivery_id"]].append(o)
    for s in table("secondary_reports"):
        ds.secondary_by_delivery[s["delivery_id"]].append(s)
    for lim in table("ad_limits"):
        ds.limits_by_pair[(lim["scope_id"], lim["ad_id"])].append(lim)
    for t in table("ab_tests"):
        ds.ab_by_comparison[t["comparison_id"]].append(t)
        ds.ab_by_delivery[t["delivery_id"]].append(t)
    for v in table("video_segment_metrics"):
        ds.segments_by_delivery[v["delivery_id"]].append(v)

    # Deterministic ordering everywhere downstream.
    for lst in ds.scopes_by_case.values():
        lst.sort(key=lambda s: id_num(s["scope_id"]))
    for lst in ds.deliveries_by_scope.values():
        lst.sort(key=lambda d: (d["delivery_date"], id_num(d["delivery_id"])))
    return ds
