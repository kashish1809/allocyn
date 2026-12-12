# Allocyn task list

Checkboxes track progress. Each task names the file(s) it touches and its "done when" check.
Notes record scope changes. Updated at the end of every turn.

Guardrails: no special-casing of case_ids, ad_ids or sample answers. Every rule is derived from the data or the question text. `dataset/` is read-only. `output.csv` is only ever produced by running the solution.

## Phase 0 · Setup
- [x] `CLAUDE.md`, `.gitignore`, `log.txt` at repo root. Done when: all three exist and log has SESSION START plus a turn entry.
- [x] Architecture plan approved. Done when: user approval recorded in `log.txt`.
- [x] `code/docs/tasks.md`, `code/docs/features.md`. Done when: both exist with every phase and feature listed.

## Phase 1 · Deterministic core (sample, no LLM)
- [x] `code/allocyn/config.py`: paths, constants. Done when: modules import paths from it and nothing else hardcodes `dataset/`.
- [x] `code/allocyn/data.py`: read-only SQLite and CSV loaders, indexes by case, scope, delivery, ad. Done when: loads all 8 tables and both request CSVs; row counts match the profile (e.g. 2155 deliveries, 4571 outcome rows).
- [x] `code/allocyn/asof.py`: snapshot in force at `as_of` for outcome and secondary reports. Done when: reproduces sample spend and qualifying outcomes for all 270 decision_metrics rows.
- [x] `code/allocyn/limits.py`: ad_limit version in force, reason tags (indivisible, finance_terms, creative_restriction, non_transferable, test_slot), capacity-to-spend cap. Done when: the provisional/signed/next-window chains resolve to the signed or updated row.
- [x] `code/allocyn/metrics.py`: per (ad, scope) primary, secondary, status, meets_limit. Done when: sample primary value, secondary value, status and meets_limit match on all 270 rows.
- [x] `code/allocyn/allocate.py`: candidate filter, greedy per objective, knapsack for indivisible blocks, unallocated. Done when: sample allocations match, or each mismatch is explained and tagged.
- [x] `code/allocyn/writer.py`: exact header, compact JSON, LF, UTF-8. Done when: written CSV re-parses, and the header equals `dataset/output.csv`.
- [x] `code/main.py`: CLI `--sample`, `--no-llm`, `--cases`, `--out`. Done when: `python3 code/main.py --sample --no-llm --out <scratch>` writes 37 rows.
- [x] `code/evaluation/compare_sample.py`: field-level comparison with `sample_output.csv`. Done when: prints per-case allocation/unallocated/metric match and a mismatch list.
- [x] Phase 1 report: mismatch list with reasons, Phase 2 tags. Done when: recorded below and in `log.txt`.
- [x] Commit point 1.

Phase 1 notes (2026-12-13):
- Sample: allocations 37/37, unallocated 37/37, decision_metrics rows 270/270 exact. No Phase 2 tags needed on the sample.
- Scored dry run (`code/out/scored_phase1.csv`, not the submission file): 500 rows, header and case order OK, no budget, eligibility, scope-cap, ad-cap or indivisible violations.
- 8 scored cases fund nothing; all are tagged for Phase 2:
  - 6 net_value cases whose per-product contribution terms are only in the question text: case_36, case_44, case_158, case_296, case_532, case_569.
  - case_470: "full-budget alternatives … use at most" rule.
  - case_429: "spend only if both safety checks pass" (second check in question text).
- Scope additions: `code/allocyn/agent.py` (per-case pipeline) added; Phase 1 evidence and rationale are minimal placeholders until Phase 3. `code/out/` added to `.gitignore` for dev outputs.

## Phase 2 · Question-level rules
- [ ] `code/docs/question_rules.md`: catalogue every rule type across the 329 distinct scored questions plus the sample, with counts and examples. Done when: every distinct question is either tagged with ≥1 rule type or explicitly marked "no rule".
- [ ] `code/allocyn/request_parse.py`: regex parsers per rule type (min outcomes, counting rule, only/exclude market or ad, reserve, at-most cap, split, value terms, test prices/fees/dates). Done when: each catalogued rule type has a parser and a coverage count.
- [ ] Leftover extraction via gpt-oss-20b, cached per normalized question (stub until Phase 4). Done when: leftovers are listed, and the stub returns "unparsed".
- [ ] Apply rules in filtering, metrics and allocation. Done when: sample re-verified; Phase 2-tagged mismatches resolved or explained.
- [ ] Commit point 2.

## Phase 3 · Comparisons, creative, evidence, trace
- [ ] `code/allocyn/comparisons.py`: analyzed A/B (pooled arms) and proposed-test feasibility (cost, available, fits_budget, fits_deadline). Done when: sample analyzed comparisons match ab-test IDs and arm metrics; feasibility arithmetic matches the sample cases with prices.
- [ ] `code/allocyn/creative.py`: copy, image paths, ffmpeg keyframes, segment CTA-per-100 math, peer comparability (measurement_definition and window). Done when: sample creative cases get a reference that exists in the segment table.
- [ ] `code/allocyn/templates.py`: rationale, finding and decision_rule text. Done when: every case gets a non-empty rationale with no LLM.
- [ ] `code/allocyn/evidence.py`: source_id plus detail for every record used. Done when: sample evidence source_id recall is reported, and funded pairs always cite delivery, outcome and secondary.
- [ ] `code/allocyn/trace.py`: per-case JSONL trace in `code/traces/`. Done when: each case trace lists retrieved, excluded-after-cutoff and decision steps.
- [ ] Commit point 3.

## Phase 4 · LLM layer
- [ ] `code/allocyn/llm.py`: urllib Groq client, TPM limiter, disk cache, token accounting, retries, fallback. Done when: `--no-llm` and LLM runs both produce valid CSVs, and a rerun has a 100% cache hit.
- [ ] `code/allocyn/prompts/*.txt`: data wrapped in `<data kind=…>` tags with a data-not-instructions rule. Done when: every prompt template wraps all external text.
- [ ] Output validation: ad IDs and timestamps checked against facts; template fallback per field. Done when: invalid LLM fields are replaced and logged in the trace.
- [ ] `code/.env.example`, `code/requirements.txt`. Done when: no secrets in repo files.
- [ ] Commit point 4.

## Phase 5 · Evaluator and reports
- [ ] `code/evaluation/checks.py`: checks 1–13 (contract, budget, eligibility, caps, as_of, metrics, secondary, optimality, evidence, comparisons, creative, trace, question rules). Done when: each check has a pass and a fail unit case.
- [ ] `code/evaluation/main.py`: writes `evaluation/evaluation.md` (one verdict per scored case) and `evaluation/usage_report.md`. Done when: 500 verdict lines and usage totals from the final run.
- [ ] `code/README.md`: setup, one-command reproduction, comparison usage, evaluator approach, nondeterminism. Done when: a clean checkout reproduces `output.csv` from the README.
- [ ] Full scored run → root `output.csv`. Done when: contract check passes (header, 500 rows, case coverage, JSON).
- [ ] Commit point 5.
