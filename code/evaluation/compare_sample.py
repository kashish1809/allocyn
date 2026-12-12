"""Field-level comparison of a generated sample run against dataset/sample_output.csv.

Usage:
    python3 code/main.py --sample --no-llm
    python3 code/evaluation/compare_sample.py [--pred code/out/sample_output.csv] [-v]
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from allocyn import config  # noqa: E402

TOL = 0.011


def _rows(path: Path) -> dict[str, dict]:
    with path.open(encoding="utf-8", newline="") as fh:
        return {r["case_id"]: r for r in csv.DictReader(fh)}


def _close(a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    return abs(float(a) - float(b)) <= TOL


def _alloc_set(cell: str) -> set[tuple[str, str, float]]:
    return {(a["ad_variant_id"], a["scope"]["scope_id"], float(a["allocation_usd"])) for a in json.loads(cell)}


def _metric_map(cell: str) -> dict[tuple[str, str], dict]:
    return {(m["ad_variant_id"], m["scope"]["scope_id"]): m for m in json.loads(cell)}


METRIC_FIELDS = [
    ("spend_usd", lambda m: m.get("spend_usd")),
    ("qualifying_outcomes", lambda m: m.get("qualifying_outcomes")),
    ("primary.value", lambda m: m["primary"]["value"]),
    ("primary.status", lambda m: m["primary"]["status"]),
    ("secondary.value", lambda m: m["secondary"]["value"]),
    ("secondary.status", lambda m: m["secondary"]["status"]),
    ("secondary.meets_limit", lambda m: m["secondary"]["meets_limit"]),
]


def compare(pred: dict[str, dict], gold: dict[str, dict]) -> dict:
    report = {"cases": {}, "alloc_ok": 0, "unalloc_ok": 0, "metric_rows": 0, "metric_rows_ok": 0}
    for cid, g in gold.items():
        p = pred.get(cid)
        if p is None:
            report["cases"][cid] = {"missing": True}
            continue
        issues = []
        pa, ga = _alloc_set(p["allocations_json"]), _alloc_set(g["allocations_json"])
        alloc_ok = pa == ga
        if not alloc_ok:
            issues.append(f"alloc pred={sorted(pa)} gold={sorted(ga)}")
        unalloc_ok = _close(float(p["unallocated_budget_usd"]), float(g["unallocated_budget_usd"]))
        if not unalloc_ok:
            issues.append(f"unallocated pred={p['unallocated_budget_usd']} gold={g['unallocated_budget_usd']}")
        pm, gm = _metric_map(p["decision_metrics_json"]), _metric_map(g["decision_metrics_json"])
        if set(pm) != set(gm):
            issues.append(f"metric pairs pred-only={sorted(set(pm) - set(gm))} gold-only={sorted(set(gm) - set(pm))}")
        for key in gm:
            report["metric_rows"] += 1
            if key not in pm:
                continue
            bad = []
            for name, get in METRIC_FIELDS:
                gv = get(gm[key])
                if name in ("spend_usd", "qualifying_outcomes") and gv is None:
                    continue  # sample omits these on some rows
                pv = get(pm[key])
                same = pv == gv if isinstance(gv, str) else _close(pv, gv)
                if not same:
                    bad.append(f"{name} pred={pv} gold={gv}")
            if bad:
                issues.append(f"metric {key}: " + "; ".join(bad))
            else:
                report["metric_rows_ok"] += 1
        report["alloc_ok"] += alloc_ok
        report["unalloc_ok"] += unalloc_ok
        report["cases"][cid] = {"alloc_ok": alloc_ok, "unalloc_ok": unalloc_ok, "issues": issues}
    return report


def _numbers(text: str) -> set[float]:
    return {round(float(x), 2) for x in re.findall(r"(?<![\w_])(\d+(?:\.\d+)?)", text or "")}


def compare_phase3(pred: dict[str, dict], gold: dict[str, dict]) -> dict:
    """Comparisons, test feasibility and evidence recall against the worked sample."""
    rep = {"analyzed_ids": [0, 0], "arm_numbers": [0, 0], "proposed": [0, 0], "feasibility": [0, 0],
           "evidence": [0, 0], "evidence_by_kind": Counter(), "evidence_gold_by_kind": Counter(), "issues": []}
    for cid, g in gold.items():
        p = pred.get(cid)
        if p is None:
            continue
        gc, pc = json.loads(g["comparisons_json"]), json.loads(p["comparisons_json"])
        ga = {c["comparison_id"]: c for c in gc if c["status"] == "analyzed"}
        pa = {c["comparison_id"]: c for c in pc if c["status"] == "analyzed"}
        for k, c in ga.items():
            rep["analyzed_ids"][1] += 1
            if k not in pa:
                rep["issues"].append(f"{cid}: analyzed {k} missing")
                continue
            rep["analyzed_ids"][0] += 1
            ours = set()
            for arm in pa[k].get("arm_results", []):
                for v in (arm["spend_usd"], arm["qualifying_outcomes"], arm["primary"]["value"], arm["secondary"]["value"]):
                    if v is not None:
                        ours.add(round(float(v), 2))
            ours |= _numbers(pa[k]["finding"])
            want = {n for n in _numbers(c["finding"]) if n not in (1, 2) or n in ours}
            rep["arm_numbers"][1] += len(want)
            rep["arm_numbers"][0] += len(want & ours)
            if want - ours:
                rep["issues"].append(f"{cid}: {k} numbers not in our arm results: {sorted(want - ours)}")
        gp = [c for c in gc if c["status"] == "proposed"]
        pp = [c for c in pc if c["status"] == "proposed"]
        rep["proposed"][1] += bool(gp)
        rep["proposed"][0] += bool(gp) and bool(pp)
        if bool(gp) != bool(pp):
            rep["issues"].append(f"{cid}: proposed test gold={len(gp)} pred={len(pp)}")
        for gt in gp:
            if "estimated_cost_usd" not in gt:
                continue
            rep["feasibility"][1] += 1
            pt = next((c for c in pp if "estimated_cost_usd" in c), None)
            keys = ["estimated_cost_usd", "available_for_test_usd", "fits_budget"] + (["fits_deadline"] if "fits_deadline" in gt else [])
            if pt and all(pt.get(k) == gt[k] for k in keys):
                rep["feasibility"][0] += 1
            else:
                rep["issues"].append(f"{cid}: feasibility gold={ {k: gt.get(k) for k in keys} } pred={ {k: (pt or {}).get(k) for k in keys} }")
        gids = {e["source_id"] for e in json.loads(g["evidence_refs_json"])}
        pids = {e["source_id"] for e in json.loads(p["evidence_refs_json"])}
        rep["evidence"][1] += len(gids)
        rep["evidence"][0] += len(gids & pids)
        for i in gids:
            kind = i.rsplit("_", 1)[0]
            rep["evidence_gold_by_kind"][kind] += 1
            rep["evidence_by_kind"][kind] += i in pids
        rep.setdefault("pred_evidence", 0)
        rep["pred_evidence"] += len(pids)
    return rep


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pred", type=Path, default=config.CODE_DIR / "out" / "sample_output.csv")
    ap.add_argument("--gold", type=Path, default=config.SAMPLE_OUTPUT)
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args(argv)

    gold = _rows(args.gold)
    rep = compare(_rows(args.pred), gold)
    n = len(gold)
    print(f"allocations exact: {rep['alloc_ok']}/{n}")
    print(f"unallocated exact: {rep['unalloc_ok']}/{n}")
    print(f"metric rows exact: {rep['metric_rows_ok']}/{rep['metric_rows']}")
    p3 = compare_phase3(_rows(args.pred), gold)
    print(f"analyzed comparison ids: {p3['analyzed_ids'][0]}/{p3['analyzed_ids'][1]}")
    print(f"analyzed finding numbers found in our arm results: {p3['arm_numbers'][0]}/{p3['arm_numbers'][1]}")
    print(f"cases with a proposed test: {p3['proposed'][0]}/{p3['proposed'][1]}")
    print(f"proposed-test feasibility fields exact: {p3['feasibility'][0]}/{p3['feasibility'][1]}")
    e = p3["evidence"]
    print(f"evidence source_id recall: {e[0]}/{e[1]} = {100 * e[0] / max(e[1], 1):.1f}% "
          f"(we cite {p3.get('pred_evidence', 0)} ids in total)")
    print("  by kind: " + ", ".join(f"{k} {p3['evidence_by_kind'][k]}/{n}" for k, n in p3["evidence_gold_by_kind"].most_common()))
    for i in p3["issues"]:
        print(f"  - {i}")
    for cid, c in rep["cases"].items():
        if c.get("missing"):
            print(f"  {cid}: MISSING from prediction")
        elif c["issues"]:
            print(f"  {cid}:")
            for i in c["issues"] if args.verbose else c["issues"][:4]:
                print(f"    - {i}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
