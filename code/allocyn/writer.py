"""CSV writer for the output contract: exact header, compact JSON, UTF-8, LF."""
from __future__ import annotations

import csv
import json
from pathlib import Path

from . import config


def num(x: float | int | None):
    """Render whole floats as ints (55.0 -> 55); keep None as null."""
    if isinstance(x, float) and x.is_integer():
        return int(x)
    return x


def compact(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def write_rows(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=config.OUTPUT_COLUMNS, lineterminator="\n")
        w.writeheader()
        for r in rows:
            out = {}
            for col in config.OUTPUT_COLUMNS:
                v = r[col]
                if col.endswith("_json"):
                    if not isinstance(v, list) or not all(isinstance(o, dict) for o in v):
                        raise ValueError(f"{r['case_id']}: {col} must be a list of objects")
                    v = compact(v)
                elif col == "unallocated_budget_usd":
                    v = num(v)
                out[col] = v
            w.writerow(out)
