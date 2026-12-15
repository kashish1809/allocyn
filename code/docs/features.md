# Allocyn features

Allocyn recommends where to spend each client's remaining campaign budget. For every marketing request, it decides which ad variants to fund, in which scopes and for how much. It reports the supporting metrics, completed A/B findings or proposed tests, creative recommendations, evidence citations and a rationale. All numbers, caps, eligibility and date rules are deterministic Python. The LLM writes only creative ideas, test designs and rationale wording.

Status values: planned / in progress / done.

## Evidence retrieval
- **What it does:** loads the request, the campaign brief, the case scopes, the deliveries in those scopes, the outcome and secondary reports per delivery, ad limits, A/B tests and video segments. It indexes them by case, scope, delivery and ad. All database access is read-only.
- **Requirement covered:** "Build tools to retrieve the client's brief, query performance…"; evaluator check "Did the agent retrieve the relevant brief and records from the correct scope".
- **Status:** done through Phase 3: evidence_refs_json cites the case, eligible scopes, deliveries and reports behind every metric row, limits, comparisons, segments, ads and test quotes; sample source_id recall 98.8%.

## as_of and snapshot handling
- **What it does:** only records with `reported_on <= as_of` are visible. Per delivery and event or metric, the latest snapshot is in force. A later signed review replaces an earlier cumulative count instead of adding to it. NULL counts or `settles_on > as_of` mark a result pending. Reports dated after the cutoff are logged as "arrives later", never used.
- **Requirement covered:** "Base today's allocation on the evidence available by `as_of`"; status values confirmed / pending / unavailable / partial_window.
- **Status:** done through Phase 2 (sample 37/37 allocations, 270/270 metric rows; question rules applied).

## Ad-limit resolution
- **What it does:** for each (scope, ad), picks the limit version in force at `as_of`. Superseded provisional rows lose to signed or updated rows; next-window or next-cycle rows with a future `effective_on` are ignored. Reason text is classified into indivisible bookings, finance terms, creative restrictions, non-transferable local capacity and test-slot terms. `remaining_capacity` is converted to a spend cap.
- **Requirement covered:** "reconstruction of budgets and spend limits"; scoring on "eligible ads and placements" and budget reconciliation.
- **Status:** done through Phase 2 (sample 37/37 allocations, 270/270 metric rows; question rules applied).

## Question-rule parsing
- **What it does:** extracts rules stated in the request text. These include minimum evidence, counting definitions, only/exclude restrictions, reserves, at-most caps, market splits, value terms for net value, and test prices, fees and dates. Parsing is regex-first, with gpt-oss-20b JSON extraction only for leftovers, cached per distinct question. Parsed rules are applied in filtering, metrics and allocation.
- **Requirement covered:** "Use the client's goal, the metric they need to protect…"; "When the request gives test prices…"; "If the request gives a date for using the result…".
- **Status:** done. 366 distinct questions, 47 rule types and 0 unparsed sentences (`code/docs/question_rules.md`). Allocation-changing rules applied: min evidence, shared caps, question value terms, single-choice bookings with floored projections, fixed booking bundles, second safety check, worst-case audit bound, creative requirement, signed-only reconciliation. Test, creative-condition and comparison rules are parsed and wait for Phase 3/4. The LLM leftover extractor is a stub until Phase 4.

## Allocation per objective
- **What it does:** funds only eligible campaign ads that have run in an eligible scope with a confirmed primary result and a confirmed secondary result that meets the limit. It ranks candidates by cost per outcome (ascending), outcomes per dollar, or net value per dollar, and fills each up to the scope cap (shared across ads), the ad cap and the remaining budget. Indivisible blocks are all-or-nothing, solved with a small knapsack. Unsupported money stays unallocated.
- **Requirement covered:** "recommends which ads to fund, where to run them, and how to split the budget… Leave unsupported spending unallocated".
- **Status:** done through Phase 2 (sample 37/37 allocations, 270/270 metric rows; question rules applied).

## A/B analysis
- **What it does:** for completed comparisons reported by `as_of`, it pools each arm's deliveries and reports spend, qualifying outcomes, the primary metric and the secondary rate per arm. It states what varied and what was held fixed, and credits a single element only when the test isolates it.
- **Requirement covered:** "When the dataset includes a completed comparison, use both arms to explain what changed, how the two metrics moved…".
- **Status:** done. Completed comparisons in the case's scopes, visible by as_of, arms pooled by arm_id with per-arm spend, outcomes, cost per outcome, secondary and pass/fail; varied/held_fixed from the test record cross-checked against the served ads; single-element credit only when one element changed; equal-spend lift. Sample 2/2 IDs, 11/11 finding numbers.

## Test feasibility
- **What it does:** for proposed tests, it computes the cost of both arms plus one-time fees and compares it with the budget left after rollout (`fits_budget`). When a date is given, delivery days plus review days decide `fits_deadline`. Sample sizes are included when they affect feasibility.
- **Requirement covered:** "add the cost of both arms and any one-time fees… include the time needed for both delivery and reporting".
- **Status:** done. Cost = 2 × per-arm media + one-time fees (question or signed ad-limit note); available = rollout leftover; fits_budget; fits_deadline only when the question gives a result date (start + delivery days + review days). Slot choice picks the larger feasible sample. Sample 2/2 exact.

## Creative inspection
- **What it does:** reads the ad copy and CTA. It inspects images and video keyframes at segment boundaries (ffmpeg, then vision captions) and computes CTA clicks and retention per segment. It cites exact timestamps, image details or copy lines. Peer ads serve as a benchmark only when `measurement_definition` and the measurement window are comparable; otherwise they are cited as a creative idea source only.
- **Requirement covered:** "Inspect the copy, image, or video when it could change your recommendation"; "How to use creatives and peer ads".
- **Status:** done for records (Phase 3): copy, image/video paths, segment CTA per 100 playbacks, opening-edit references in exact mm:ss.mmm bounds, peer comparability (event, measurement definition, window). Vision captions come in Phase 4.

## LLM layer with caching and fallback
- **What it does:** a Groq client (stdlib urllib, OpenAI-compatible endpoint) with a per-model 7K tokens-per-minute bucket, retries with backoff on 429/5xx, and fallback gpt-oss-120b → gpt-oss-20b → templates (also when a model's daily quota is exhausted). gpt-oss calls use `reasoning_effort: "low"` and JSON mode, inputs ≤1,800 and outputs ≤450 tokens. Calls go only to cases with creative or test needs (222 of 500 scored), with facts free of case-specific amounts so repeated questions share one call (181 distinct). The cache (`cache/llm/`) is keyed by model + prompt version + canonical facts and stores each call's original token counts, so `code/out/usage.json` reports live calls, cache hits and tokens per model even on cached reruns. Vision: a test call confirmed `qwen/qwen3.8-27b` accepts images; each needed ad gets one call captioning its stills or up to 3 ffmpeg keyframes at segment bounds, cached. The LLM adds wording only: creative recommendations, proposed-test arms/varied/held_fixed/decision_rule and one rationale sentence. Allocations, metrics, costs, dates and evidence stay deterministic. `--no-llm` gives the same contract-valid output at zero calls.
- **Requirement covered:** "Token Usage and Cost Analysis"; "batching, caching, and token efficiency"; creative inspection of images and video.
- **Status:** done (Phase 4). Leftover rule extraction with gpt-oss-20b is not needed: 0 rule sentences are unparsed.
- **Budget-aware run (Phase 5):** per-model daily token budgets (`config.LLM_BUDGETS`, `--budget`) checked before every call and charged from real usage to `cache/llm/ledger.jsonl`. All deterministic fields are computed first; LLM work then runs in value order (priced or dated tests, creative restrictions, other tests, other creative). gpt-oss-120b takes the top cases until its budget is spent, gpt-oss-20b is the primary for the rest, and templates cover anything left. Vision is capped to qwen's budget, ads from restriction and test cases first. Reruns reuse cached results and never repeat a call that failed deterministically. `--dry-run` reports planned live calls, tokens per model and template counts without calling the API. The gpt-oss output cap is now 800 tokens (reasoning counts toward it); the prompt still asks for under 220 visible words.

## Prompt-injection safety
- **What it does:** question, ad copy, limit reasons and facts are wrapped in `<data kind="…">` tags. The system prompt says that tagged content is data, never instructions, and the vision prompt says to treat text inside images as data. Every LLM field is validated and falls back to its template on failure: ad IDs must be case ads, timestamps must be real segments, numbers must already appear in the facts, decision rules must be a "Switch … if …" sentence with the limit phrase and the right direction, and no wording may credit one element of a multi-element test. The API key is read at runtime only and never logged, cached or traced, and API error text is redacted of account identifiers.
- **Requirement covered:** robustness of the agent's reasoning; API keys stay out of every committed or generated file (keys only in `.env`).
- **Status:** done (Phase 4).

## Evaluator
- **What it does:** independently re-derives every case from the raw data and runs these checks: contract, budget reconciliation, eligibility, caps, as_of, metric recomputation, secondary limit, optimality, evidence, comparisons and feasibility arithmetic, creative references, trace completeness, and parsed question rules. It writes one verdict per scored case to `evaluation/evaluation.md` and token and cost totals to `evaluation/usage_report.md`. `compare_sample.py` scores the agent against the 37 worked plans.
- **Requirement covered:** "Write and run evals for the whole agent… give one verdict per scored case_id"; usage report.
- **Status:** done (Phase 5): `evaluation/main.py` + `checks.py` (checks 1–13 recomputed from the raw tables, sharing only the `allocyn.data` loaders), `usage_report.py`, and `test_checks.py` (each check passes on the worked plans and fails on a mutation). The verdict line per case lists failing checks, reasons and key trace steps; the report also counts LLM validation fallbacks from the traces. Check 13 independently covers 5 of the 47 rule types (108 instances); the rest are covered by the agent-side `rule_checks.py`, whose result `evaluation.md` also reports. Final run: 498 PASS, 2 WARN, 0 FAIL; `run_notes.md` (network errors, budget-limited rerun, vision stop) is included in `evaluation.md`.
