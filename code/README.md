# Allocyn

Allocyn recommends where each marketing request's next dollars should go: which ads to fund, in
which eligible scopes, and how much. It leaves unsupported spend unallocated and recommends a
creative edit or an A/B test where the evidence calls for one. It writes one `output.csv` row per
request, a trace per case, and a token usage file. A separate evaluator reviews every decision
against the raw data.

## Hackathon

Allocyn was built for **HackerRank Orchestrate, December 2026**, whose challenge was "Are the
Campaigns Working?": build an agent that tells a marketing agency where to spend its clients'
remaining campaign budgets. It finished at **rank #501, in the top 12%** of the
[leaderboard](https://www.hackerrank.com/contests/hackerrank-orchestrate-december26/challenges/are-the-campaigns-working/leaderboard).

## Setup

- Layout: this folder is `code/` in the challenge checkout, beside `dataset/`. Extracted from
  `code.zip`, unpack it into `code/` at the repository root. Paths resolve from there:
  `dataset/` for inputs, `output.csv` at the root, and `cache/` for LLM replies.
- Python 3.11 or newer. The code uses the standard library only (`requirements.txt` lists no packages).
- `ffmpeg` on the PATH (optional). It cuts video keyframes for the vision captions; without it,
  video ads get no captions and the wording uses the ad copy and segment data only.
- A Groq API key (optional). Copy `code/.env.example` to `.env` at the repository root and set
  `GROQ_API_KEY`. The key is read only at runtime by `allocyn/llm.py`. It is never logged and never
  written to traces, the cache or reports. Without a key, the run uses template wording.

## Reproduce `output.csv`

From the repository root:

```bash
python3 code/main.py
```

This writes `output.csv` (500 rows), per-case traces in `code/traces/` and token usage in
`code/out/usage.json`. Other modes:

```bash
python3 code/main.py --no-llm                # deterministic templates only, no model calls
python3 code/main.py --dry-run               # plan LLM calls and tokens per model, call nothing
python3 code/main.py --sample                # the 37 sample requests -> code/out/sample_output.csv
python3 code/main.py --budget 20b=300000     # override a per-model token budget for this run
```

Then run the evaluator:

```bash
python3 code/evaluation/main.py
```

This writes `code/evaluation/evaluation.md` (one verdict per scored case) and
`code/evaluation/usage_report.md`.

## How a case is decided

All numbers are computed in Python from the dataset (`allocyn/`). The LLM never supplies them.

1. **Retrieve** (`data.py`, `trace.py`): the request, its scopes, deliveries, outcome and secondary
   reports, ad limits, A/B tests and video segments. Records published after `as_of` are excluded,
   and the trace lists them.
2. **Snapshot at the cutoff** (`asof.py`): per delivery, the latest report published by `as_of` is in
   force. A NULL count, or a settlement date after `as_of`, means pending. No report at all means
   unavailable.
3. **Limits and eligibility** (`limits.py`): only eligible client scopes and client campaign ads.
   Scope caps and the ad limit in force (both reported and effective by `as_of`) bound the spend.
   Remaining capacity in units caps spend at capacity × cost per outcome.
4. **Metrics** (`metrics.py`): cost per outcome, net value or confirmed outcomes, plus the
   request's own secondary metric and whether it meets the limit.
5. **Question rules** (`request_parse.py`): 47 rule types parsed from the question. Examples:
   minimum evidence, one booking only, shared caps, signed blocks, required creative, test prices
   and dates. `docs/question_rules.md` lists them all.
6. **Allocate** (`allocate.py`): fund the best qualifying pairs by the objective within every cap,
   and leave the rest unallocated.

## How comparisons are used

- **Completed A/B tests** (`comparisons.py`) are analyzed when their deliveries fall in the case's
  scopes and their records are visible by `as_of`. Each arm is pooled across its deliveries and
  reported with spend, outcomes, the primary metric and the secondary result.
  - The elements that differ come from the test design, cross-checked against the arms' copy, CTA
    and media.
  - An element gets credit only when it is the single thing that changed. When several changed, the
    finding compares the full ads.
- **Proposed tests** are written when the question asks for one or its test condition holds.
  - Each says what varies, what is held fixed, and the decision rule on the primary metric and the
    secondary limit.
  - When the request gives prices, the estimated cost of both arms plus fees is compared with the
    budget left after the rollout (`fits_budget`).
  - When it gives a date, the start date, delivery days and review days are checked against it
    (`fits_deadline`).
  - Test cost never changes `unallocated_budget_usd`.
- **Peer ads** are benchmarks only when the success event, measurement definition and window are
  comparable. Otherwise they are a source of ideas only.

## How the evaluator reviews decisions

`code/evaluation/` re-derives every check from the raw dataset tables. It shares only the read-only
loaders in `allocyn/data.py` with the agent, so a bug in the agent's metric or rule code cannot
hide itself. The checks:

| # | Check | What it re-derives |
|---:|---|---|
| 1 | contract | Header, one row per case_id, JSON arrays of objects, required fields, status values |
| 2 | budget | Allocations + unallocated = budget |
| 3 | eligibility | Eligible case scope; client campaign ad delivered there by `as_of` |
| 4 | caps | Scope caps, ad limits in force, remaining capacity |
| 5 | as_of | No cited record, comparison or "confirmed" result dated after `as_of` |
| 6 | metrics | Spend, outcomes and the primary metric from the in-force reports |
| 7 | secondary | Secondary rate, `meets_limit`, funded pairs within the limit |
| 8 | optimality | No idle budget or weaker funded pair while a qualifying pair has room |
| 9 | evidence | Cited IDs exist; funded pairs cite their own records |
| 10 | comparisons | Analyzed IDs and arms; no single-element credit for multi-element tests; test cost and timing fields; conditional test asks |
| 11 | creative | Client ads only; timestamps are real segments visible at `as_of`; quoted copy exists |
| 12 | trace | Retrieval, metrics, allocation and rationale steps; traced allocation = CSV |
| 13 | question rules | Its own parser for one-booking, minimum evidence, shared cap, signed blocks and required creative |

Check 13 independently covers 5 of the 47 question-rule types (108 rule instances in the scored
set). The other 42 types are covered by the agent's own rule checks (`rule_checks.py`, which uses
the agent's parser). `evaluation.md` reports both.

- **Verdicts:** FAIL means a hard constraint or a data mismatch. WARN means something to review that
  the evaluator cannot confirm. PASS means every check passed.
- **What `evaluation.md` contains:** a summary, then one line per case with the failing checks,
  their reasons and the key trace steps. It also counts the LLM validation fallbacks found in the
  traces: rejected decision rules, removed confounded-test claims, invented ad IDs, timestamps
  that are not segments, and truncated replies.
- **Unit tests:** `python3 code/evaluation/test_checks.py` checks that the worked sample plans
  (`dataset/sample_output.csv`) raise no FAIL, and that each check fails on a mutated plan.
- **Other scripts:**
  - `compare_sample.py` scores a sample run against the worked plans.
  - `rule_checks.py` re-checks the agent's own parsed rules.

## LLM layer and budgets

- **What the LLM writes:** wording only. That is creative recommendations, test arms, what varies
  and is held fixed, decision rules, and one rationale sentence. A case calls a model only when it
  needs creative or test wording (222 of 500 scored).
- **Prompts:** questions, ad copy, briefs and limit text are wrapped in `<data kind="...">` tags, and
  the system prompt treats tagged content as data, never as instructions.
- **Validation:** every reply is checked before use. Ad IDs must belong to the case, timestamps must
  be real segments, no new numbers may appear, and decision rules must point the right way and
  quote the limit. Any field that fails falls back to its template.
- **Models (Groq free tier):**
  - `openai/gpt-oss-120b` and `openai/gpt-oss-20b` for text, with reasoning effort low, JSON
    output and an 800-token output cap.
  - `qwen/qwen3.8-27b` for image and video-keyframe captions, once per ad.
- **Budgets:** `config.LLM_BUDGETS` holds per-model daily token budgets. A call starts only if the
  remaining budget covers its estimated input plus the output cap. Real token counts are charged to
  `cache/llm/ledger.jsonl`, so a rerun on the same day counts what earlier runs spent.
- **Order of model calls:** after the deterministic pass, cases run in value order: tests with
  prices or deadlines, creative-restriction cases, other tests, then other creative. gpt-oss-120b
  takes the top cases until its budget is spent. gpt-oss-20b handles the rest and catches 120b
  failures. When both are used up, templates are used. Vision runs first, ads from
  restriction and test cases first.
- **Caching and resume:** replies are cached in `cache/llm/` by model, prompt version and the case
  facts, with their original token counts. Repeated questions share one call. A rerun reuses every
  cached reply. Calls that failed deterministically are recorded in `cache/llm/failed/` and not
  repeated.

## Final run

The submitted `output.csv` comes from two runs on 2026-12-13 (`code/evaluation/run_notes.md` has
the details):

- **First run:** network errors (`URLError`) hit the Groq API, and 15 text calls failed after four
  retries each.
- **Rerun:** it reused every cached reply. It could not fill the calls lost to network errors,
  because the text budgets were spent.
- **Result:** 18 of 222 flagged cases keep template wording, and 38 of 69 ads have no vision
  caption. The evaluator gives 498 PASS, 2 WARN and 0 FAIL.

## Nondeterminism

- Allocations, unallocated budget, metrics, comparisons' IDs and numbers, costs, dates and
  evidence are deterministic. `--no-llm` reproduces them byte for byte.
- LLM wording can differ between fresh runs: sampling, model updates and fallbacks between models.
  Once cached, the same wording is reused, so rerunning with the same `cache/llm/` reproduces
  `output.csv` exactly.
- When quota runs out, or a reply fails validation, the affected fields use template wording. A
  later run with fresh quota fills them in and keeps every cached reply.
- Token reports use the counts stored with each cached reply, so a cached rerun still reports the
  tokens behind its output.

## Layout

```
code/
  main.py                 entry point
  allocyn/                agent: data, as_of, limits, metrics, rules, allocation, comparisons,
                          creative, evidence, trace, llm, vision, enrich, prompts/
  evaluation/             evaluator (main.py, checks.py, usage_report.py, test_checks.py),
                          evaluation.md, usage_report.md, sample comparison scripts
  docs/                   tasks, features, question-rule catalogue
  tools/                  question_catalogue.py
```
