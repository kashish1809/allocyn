"""Paths and constants shared by the agent and the evaluator."""
from __future__ import annotations

from pathlib import Path

CODE_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = CODE_DIR.parent
DATASET_DIR = REPO_ROOT / "dataset"
CACHE_DIR = REPO_ROOT / "cache"
TRACE_DIR = CODE_DIR / "traces"
DEFAULT_OUTPUT = REPO_ROOT / "output.csv"

SCORED_REQUESTS = DATASET_DIR / "marketing_requests.csv"
SAMPLE_REQUESTS = DATASET_DIR / "sample_marketing_requests.csv"
SAMPLE_OUTPUT = DATASET_DIR / "sample_output.csv"
OUTPUT_TEMPLATE = DATASET_DIR / "output.csv"
BRIEFS_DIR = DATASET_DIR / "campaign_briefs"

SQLITE_FILES = {
    "ads": "ads.sqlite",
    "case_scopes": "case_scopes.sqlite",
    "delivery_report": "delivery_report.sqlite",
    "outcome_reports": "outcome_reports.sqlite",
    "secondary_reports": "secondary_reports.sqlite",
    "ad_limits": "ad_limits.sqlite",
    "ab_tests": "ab_tests.sqlite",
    "video_segment_metrics": "video_segment_metrics.sqlite",
}

OUTPUT_COLUMNS = [
    "case_id",
    "allocations_json",
    "unallocated_budget_usd",
    "decision_metrics_json",
    "creative_recommendations_json",
    "comparisons_json",
    "evidence_refs_json",
    "rationale",
]

OBJECTIVE_UNITS = {
    "cost_per_outcome": "USD",
    "net_value": "USD",
    "max_confirmed_outcomes": "count",
}

# Rounding for reported metric values.
METRIC_DP = 2
