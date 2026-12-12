"""Allocyn entry point: generate one allocation record per marketing request.

Usage:
    python3 code/main.py                       # scored requests -> ./output.csv
    python3 code/main.py --sample --no-llm     # 37 sample requests
    python3 code/main.py --cases case_01,case_02 --out /tmp/x.csv
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from allocyn import config  # noqa: E402
from allocyn.agent import run_case  # noqa: E402
from allocyn.data import load  # noqa: E402
from allocyn.writer import write_rows  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sample", action="store_true", help="run the sample requests instead of the scored set")
    ap.add_argument("--no-llm", action="store_true", help="deterministic templates only (no model calls)")
    ap.add_argument("--cases", help="comma-separated case_ids to run")
    ap.add_argument("--out", type=Path, help="output CSV path (default: repo-root output.csv)")
    ap.add_argument("--traces", type=Path, help="trace directory (default: code/traces, or code/out/traces_sample)")
    args = ap.parse_args(argv)

    ds = load()
    ids = ds.sample_ids if args.sample else ds.scored_ids
    if args.cases:
        wanted = set(args.cases.split(","))
        ids = [c for c in ids if c in wanted] or [c for c in ds.requests if c in wanted]
    out = args.out or (config.CODE_DIR / "out" / "sample_output.csv" if args.sample else config.DEFAULT_OUTPUT)

    trace_dir = args.traces or (config.CODE_DIR / "out" / "traces_sample" if args.sample else config.TRACE_DIR)
    rows = []
    for cid in ids:
        row = run_case(ds, cid)
        row["_trace"].write(trace_dir)
        rows.append(row)
    write_rows(rows, out)
    print(f"wrote {len(rows)} rows to {out}; traces in {trace_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
