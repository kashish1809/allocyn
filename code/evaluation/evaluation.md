# Allocyn evaluation

- Output evaluated: `output.csv` (500 scored cases)
- Traces: `code/traces`
- Generated: 2026-12-13 11:39 +0530 by `python3 code/evaluation/main.py`
- Method: every check is recomputed from the raw dataset tables (`code/evaluation/checks.py`); the evaluator shares only the read-only loaders with the agent. FAIL = a hard constraint or data mismatch; WARN = something to review that the evaluator cannot confirm; PASS = every check passed.

## Summary

| Verdict | Cases |
|---|---:|
| PASS | 498 |
| WARN | 2 |
| FAIL | 0 |

File-level contract: passed (header, one row per case_id).

### Checks

| # | Check | What it re-derives | Cases with FAIL | Cases with WARN |
|---:|---|---|---:|---:|
| 1 | contract | Header, case coverage, JSON arrays of objects, required fields and status values | 0 | 0 |
| 2 | budget | Allocations + unallocated = budget; no negative or zero amounts | 0 | 0 |
| 3 | eligibility | Scope belongs to the case and is eligible; ad is a client campaign ad delivered there by as_of | 0 | 0 |
| 4 | caps | Scope caps, ad limits in force at as_of (reported and effective), remaining capacity | 0 | 0 |
| 5 | as_of | No cited record, comparison or confirmed result dated after as_of | 0 | 0 |
| 6 | metrics | Spend, outcomes and primary metric from the in-force outcome reports | 0 | 0 |
| 7 | secondary | Secondary rate from the in-force reports; meets_limit; funded pairs pass the limit | 0 | 0 |
| 8 | optimality | No idle budget or weaker funded pair while a qualifying pair has room (cost and count objectives) | 0 | 0 |
| 9 | evidence | Cited IDs exist; funded pairs cite their deliveries, outcome and secondary reports | 0 | 0 |
| 10 | comparisons | Analyzed IDs and arms; no single-element credit for multi-element tests; test cost/date fields | 0 | 0 |
| 11 | creative | Creative ads are client ads; timestamps are real segments; quoted copy exists; sources cited | 0 | 2 |
| 12 | trace | Trace has retrieval, metrics, allocation and rationale steps; traced allocation = CSV | 0 | 0 |
| 13 | question rules | Independently parsed question rules (one booking, minimum evidence, shared caps, blocks, required creative) | 0 | 0 |

Question-rule coverage: check 13 independently covers 5 of the 47 question-rule types (108 rule instances in this run: at_most_one 20, creative_requirement 20, min_evidence 40, no_partial_blocks 10, shared_cap 18). The other 42 types are covered by the agent's own rule checks (`code/evaluation/rule_checks.py`, which uses the agent's parser): 500/500 cases respect every parsed rule.

### LLM wording and validation fallbacks

Cases sent to the LLM layer: 222. Wording source: gpt-oss-120b 61, gpt-oss-20b 143, templates 18. Served from cache: 204.

Each rejected LLM field falls back to its template; allocations, metrics, costs and evidence are never taken from the LLM.

| Validation fallback | Cases |
|---|---:|
| decision rule rejected (wrong direction or missing limit phrase) | 72 |
| model budget used up | 18 |
| numbers not in facts | 8 |

## Run notes

The submitted `output.csv` comes from two runs of `python3 code/main.py` on 2026-12-13. Sources: `cache/llm/ledger.jsonl`, the run logs, `code/out/usage.json` and the traces.

- **First run (finished 11:25 +05:30):** network errors (`URLError`) hit the Groq API during the run. 15 text calls failed after four retries each: 6 on gpt-oss-120b and 9 on gpt-oss-20b. A failed 120b call falls back to 20b, and failed calls cost no budget. The run sent 37 live gpt-oss-120b calls (58,539 tokens) and 116 live gpt-oss-20b calls (158,980 tokens). None of them hit the 800-token output cap.
- **Rerun (finished 11:35):** this run produced the submitted file and the traces. It reused every cached reply: 204 flagged cases got LLM wording from cache (61 from 120b, 143 from 20b). It made no new text calls, because each text model had less budget left (1,461 and 1,020 tokens) than one call reserves (estimated input plus the 800-token cap). The calls lost to network errors in the first run therefore could not be refilled.
- **Template wording:** 18 of 222 flagged cases kept it. They are 7 creative-restriction, 3 other-test and 8 other-creative cases, and their traces read "run budget used up" for both models. Their allocations, metrics, comparisons and evidence are unaffected, because the LLM only writes wording.
- **Vision:** captions exist for 31 of the 69 ads that need them, all from qwen/qwen3.8-27b. 30 came from the cache and 1 is new from the rerun.
  - Vision calls stopped early in both runs, without a retry and without a log line. That is how the client handles a daily-limit 429 from Groq: it skips the model for the rest of the run. This cause is inferred, because it is the only path that skips a model silently; the qwen budget still had 94K tokens left.
  - 6 caption replies were cut off at the output cap and discarded.
  - Cases without captions use the ad copy and the segment data.
  - The 15 per-minute 429s on qwen each succeeded on the first retry.
- **Filling the gaps later:** a later run with fresh quota can fill the 18 template cases and the missing captions while reusing everything cached, for example: `python3 code/main.py --budget 120b=200000 --budget 20b=200000`.

## Verdict per case

| case_id | Verdict | Failing checks and reasons | Key trace steps |
|---|---|---|---|
| case_36 | PASS | all 13 checks passed | retrieved 9 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_37 | PASS | all 13 checks passed | retrieved 17 records, 0 after cutoff excluded; greedy allocation, 2 funded, $30 unallocated |
| case_38 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_41 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_41 |
| case_43 | PASS | all 13 checks passed | retrieved 11 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_44 | PASS | all 13 checks passed | retrieved 9 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_46 | PASS | all 13 checks passed | retrieved 18 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_47 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_47 |
| case_48 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_48 |
| case_49 | PASS | all 13 checks passed | retrieved 20 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_50 | PASS | all 13 checks passed | retrieved 16 records, 1 after cutoff excluded; greedy allocation, 2 funded, $51 unallocated; test feasibility priced; LLM gpt-oss-120b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_52 | PASS | all 13 checks passed | retrieved 22 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_52; LLM gpt-oss-120b (cached): creative, rationale_note |
| case_54 | PASS | all 13 checks passed | retrieved 18 records, 0 after cutoff excluded; single allocation, 1 funded, $10 unallocated |
| case_55 | PASS | all 13 checks passed | retrieved 17 records, 0 after cutoff excluded; greedy allocation, 1 funded, $60 unallocated; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_57 | PASS | all 13 checks passed | retrieved 18 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_58 | PASS | all 13 checks passed | retrieved 22 records, 2 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_58 |
| case_59 | PASS | all 13 checks passed | retrieved 16 records, 2 after cutoff excluded; single allocation, 1 funded, $0 unallocated |
| case_60 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_61 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-120b (cached): creative, rationale_note |
| case_62 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 1 funded, $63 unallocated |
| case_63 | PASS | all 13 checks passed | retrieved 18 records, 0 after cutoff excluded; single allocation, 1 funded, $14 unallocated |
| case_64 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-120b (cached): creative, rationale_note |
| case_65 | PASS | all 13 checks passed | retrieved 14 records, 1 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_67 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_68 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_70 | PASS | all 13 checks passed | retrieved 11 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_71 | PASS | all 13 checks passed | retrieved 27 records, 2 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_71; LLM gpt-oss-120b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_72 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_73 | PASS | all 13 checks passed | retrieved 18 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_74 | PASS | all 13 checks passed | retrieved 11 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_75 | PASS | all 13 checks passed | retrieved 18 records, 2 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-120b (cached): creative, rationale_note |
| case_76 | PASS | all 13 checks passed | retrieved 16 records, 1 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_77 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_77 |
| case_78 | PASS | all 13 checks passed | retrieved 21 records, 2 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_78; LLM gpt-oss-120b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_80 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_80 |
| case_81 | PASS | all 13 checks passed | retrieved 11 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_82 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 2 funded, $15 unallocated; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_83 | PASS | all 13 checks passed | retrieved 16 records, 1 after cutoff excluded; greedy allocation, 1 funded, $78 unallocated; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_85 | PASS | all 13 checks passed | retrieved 15 records, 1 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_85; LLM gpt-oss-120b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_86 | PASS | all 13 checks passed | retrieved 27 records, 2 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_86; LLM gpt-oss-120b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_87 | PASS | all 13 checks passed | retrieved 10 records, 1 after cutoff excluded; greedy allocation, 1 funded, $65 unallocated |
| case_88 | PASS | all 13 checks passed | retrieved 16 records, 1 after cutoff excluded; greedy allocation, 2 funded, $17 unallocated; test feasibility priced; LLM gpt-oss-120b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_89 | PASS | all 13 checks passed | retrieved 15 records, 1 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_89; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_90 | PASS | all 13 checks passed | retrieved 27 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_91 | PASS | all 13 checks passed | retrieved 16 records, 1 after cutoff excluded; greedy allocation, 2 funded, $27 unallocated; test feasibility priced; LLM gpt-oss-120b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_93 | PASS | all 13 checks passed | retrieved 21 records, 2 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_93; LLM gpt-oss-120b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_94 | PASS | all 13 checks passed | retrieved 20 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_99 | PASS | all 13 checks passed | retrieved 19 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_100 | PASS | all 13 checks passed | retrieved 17 records, 1 after cutoff excluded; greedy allocation, 2 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_101 | PASS | all 13 checks passed | retrieved 18 records, 2 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_102 | PASS | all 13 checks passed | retrieved 11 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_103 | PASS | all 13 checks passed | retrieved 18 records, 2 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_106 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_107 | PASS | all 13 checks passed | retrieved 19 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_107; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_109 | PASS | all 13 checks passed | retrieved 17 records, 0 after cutoff excluded; greedy allocation, 1 funded, $68 unallocated; LLM gpt-oss-120b (cached): creative, rationale_note |
| case_111 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_112 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_112 |
| case_113 | PASS | all 13 checks passed | retrieved 16 records, 1 after cutoff excluded; greedy allocation, 2 funded, $65 unallocated; test feasibility priced; LLM gpt-oss-120b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_114 | PASS | all 13 checks passed | retrieved 11 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_115 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_116 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_117 | PASS | all 13 checks passed | retrieved 27 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_118 | PASS | all 13 checks passed | retrieved 10 records, 1 after cutoff excluded; greedy allocation, 1 funded, $78 unallocated |
| case_119 | PASS | all 13 checks passed | retrieved 17 records, 0 after cutoff excluded; greedy allocation, 1 funded, $65 unallocated; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_121 | PASS | all 13 checks passed | retrieved 16 records, 1 after cutoff excluded; greedy allocation, 2 funded, $62 unallocated; test feasibility priced; LLM gpt-oss-120b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_122 | PASS | all 13 checks passed | retrieved 16 records, 1 after cutoff excluded; greedy allocation, 2 funded, $37 unallocated; test feasibility priced; LLM gpt-oss-120b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_123 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_123 |
| case_124 | WARN | WARN 11.creative: quoted line is not in ad_113's copy | retrieved 17 records, 0 after cutoff excluded; greedy allocation, 1 funded, $73 unallocated; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_126 | PASS | all 13 checks passed | retrieved 27 records, 2 after cutoff excluded; single allocation, 1 funded, $0 unallocated; analyzed ab-test_126; LLM gpt-oss-120b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_127 | PASS | all 13 checks passed | retrieved 27 records, 2 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_127; LLM gpt-oss-120b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_128 | PASS | all 13 checks passed | retrieved 15 records, 1 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_128; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule |
| case_129 | PASS | all 13 checks passed | retrieved 10 records, 1 after cutoff excluded; greedy allocation, 1 funded, $70 unallocated |
| case_131 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_132 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-120b (cached): creative, rationale_note |
| case_133 | PASS | all 13 checks passed | retrieved 19 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_134 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_134 |
| case_135 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_138 | PASS | all 13 checks passed | retrieved 16 records, 1 after cutoff excluded; greedy allocation, 2 funded, $46 unallocated; test feasibility priced; LLM gpt-oss-120b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_139 | PASS | all 13 checks passed | retrieved 10 records, 1 after cutoff excluded; greedy allocation, 1 funded, $80 unallocated |
| case_140 | PASS | all 13 checks passed | retrieved 19 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-120b (cached): creative, rationale_note |
| case_141 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_142 | PASS | all 13 checks passed | retrieved 18 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_143 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 2 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_145 | PASS | all 13 checks passed | retrieved 17 records, 1 after cutoff excluded; single allocation, 1 funded, $0 unallocated |
| case_147 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_148 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 1 funded, $60 unallocated |
| case_149 | PASS | all 13 checks passed | retrieved 11 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_150 | PASS | all 13 checks passed | retrieved 17 records, 0 after cutoff excluded; greedy allocation, 2 funded, $28 unallocated |
| case_151 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_152 | PASS | all 13 checks passed | retrieved 18 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_153 | PASS | all 13 checks passed | retrieved 16 records, 1 after cutoff excluded; greedy allocation, 2 funded, $43 unallocated; test feasibility priced; LLM gpt-oss-120b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_155 | PASS | all 13 checks passed | retrieved 14 records, 1 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_156 | PASS | all 13 checks passed | retrieved 17 records, 0 after cutoff excluded; greedy allocation, 2 funded, $28 unallocated |
| case_157 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM: none, template wording |
| case_158 | PASS | all 13 checks passed | retrieved 9 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_160 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed |
| case_161 | PASS | all 13 checks passed | retrieved 22 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_161; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_162 | PASS | all 13 checks passed | retrieved 18 records, 2 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM: none, template wording |
| case_164 | PASS | all 13 checks passed | retrieved 15 records, 1 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_165 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 2 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_166 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_166 |
| case_168 | PASS | all 13 checks passed | retrieved 17 records, 0 after cutoff excluded; greedy allocation, 1 funded, $73 unallocated; LLM gpt-oss-20b (cached): rationale_note |
| case_169 | PASS | all 13 checks passed | retrieved 27 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_170 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_171 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM: none, template wording |
| case_172 | PASS | all 13 checks passed | retrieved 17 records, 0 after cutoff excluded; greedy allocation, 1 funded, $78 unallocated; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_173 | PASS | all 13 checks passed | retrieved 27 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_175 | PASS | all 13 checks passed | retrieved 27 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_176 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_177 | PASS | all 13 checks passed | retrieved 11 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_178 | PASS | all 13 checks passed | retrieved 27 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_179 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_180 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_182 | PASS | all 13 checks passed | retrieved 16 records, 1 after cutoff excluded; greedy allocation, 2 funded, $63 unallocated; test feasibility priced; LLM gpt-oss-120b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_183 | PASS | all 13 checks passed | retrieved 27 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_184 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_184 |
| case_188 | PASS | all 13 checks passed | retrieved 18 records, 2 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM: none, template wording |
| case_189 | PASS | all 13 checks passed | retrieved 18 records, 1 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_190 | PASS | all 13 checks passed | retrieved 18 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-120b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_191 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 1 funded, $75 unallocated |
| case_192 | PASS | all 13 checks passed | retrieved 27 records, 2 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_192; LLM: none, template wording |
| case_193 | PASS | all 13 checks passed | retrieved 18 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_195 | PASS | all 13 checks passed | retrieved 17 records, 1 after cutoff excluded; greedy allocation, 2 funded, $10 unallocated; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_196 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_196; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule |
| case_197 | PASS | all 13 checks passed | retrieved 17 records, 1 after cutoff excluded; single allocation, 1 funded, $13 unallocated |
| case_198 | PASS | all 13 checks passed | retrieved 19 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_199 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_200 | PASS | all 13 checks passed | retrieved 15 records, 1 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_200; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_201 | PASS | all 13 checks passed | retrieved 17 records, 0 after cutoff excluded; greedy allocation, 2 funded, $45 unallocated |
| case_202 | PASS | all 13 checks passed | retrieved 14 records, 1 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_205 | PASS | all 13 checks passed | retrieved 17 records, 1 after cutoff excluded; greedy allocation, 2 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_207 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 2 funded, $15 unallocated; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_208 | PASS | all 13 checks passed | retrieved 27 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_209 | PASS | all 13 checks passed | retrieved 17 records, 1 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_210 | PASS | all 13 checks passed | retrieved 16 records, 1 after cutoff excluded; greedy allocation, 1 funded, $63 unallocated; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_211 | PASS | all 13 checks passed | retrieved 27 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_212 | PASS | all 13 checks passed | retrieved 17 records, 0 after cutoff excluded; greedy allocation, 2 funded, $43 unallocated |
| case_213 | PASS | all 13 checks passed | retrieved 27 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_214 | PASS | all 13 checks passed | retrieved 27 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_215 | PASS | all 13 checks passed | retrieved 27 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_216 | PASS | all 13 checks passed | retrieved 27 records, 2 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_216; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_217 | PASS | all 13 checks passed | retrieved 18 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_218 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_219 | PASS | all 13 checks passed | retrieved 20 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_219; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_221 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 2 funded, $15 unallocated; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_222 | PASS | all 13 checks passed | retrieved 15 records, 1 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_222; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_224 | PASS | all 13 checks passed | retrieved 17 records, 1 after cutoff excluded; greedy allocation, 2 funded, $10 unallocated; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_225 | PASS | all 13 checks passed | retrieved 11 records, 1 after cutoff excluded; greedy allocation, 1 funded, $75 unallocated |
| case_226 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_227 | PASS | all 13 checks passed | retrieved 10 records, 1 after cutoff excluded; greedy allocation, 1 funded, $78 unallocated |
| case_228 | PASS | all 13 checks passed | retrieved 27 records, 2 after cutoff excluded; single allocation, 1 funded, $0 unallocated; analyzed ab-test_228; LLM gpt-oss-120b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_229 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_231 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_232 | PASS | all 13 checks passed | retrieved 16 records, 1 after cutoff excluded; greedy allocation, 1 funded, $68 unallocated; LLM gpt-oss-120b (cached): creative, rationale_note |
| case_233 | PASS | all 13 checks passed | retrieved 16 records, 1 after cutoff excluded; greedy allocation, 2 funded, $44 unallocated; test feasibility priced; LLM gpt-oss-120b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_234 | PASS | all 13 checks passed | retrieved 27 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_235 | PASS | all 13 checks passed | retrieved 16 records, 1 after cutoff excluded; greedy allocation, 1 funded, $65 unallocated; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_236 | PASS | all 13 checks passed | retrieved 22 records, 2 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-120b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_237 | PASS | all 13 checks passed | retrieved 25 records, 2 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-120b (cached): creative, rationale_note |
| case_238 | PASS | all 13 checks passed | retrieved 11 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_240 | PASS | all 13 checks passed | retrieved 19 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_241 | PASS | all 13 checks passed | retrieved 21 records, 2 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_241; LLM gpt-oss-120b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_242 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-120b (cached): creative, rationale_note |
| case_243 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_244 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_244 |
| case_245 | PASS | all 13 checks passed | retrieved 17 records, 1 after cutoff excluded; single allocation, 1 funded, $0 unallocated |
| case_246 | PASS | all 13 checks passed | retrieved 27 records, 2 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_246; LLM: none, template wording |
| case_247 | PASS | all 13 checks passed | retrieved 17 records, 1 after cutoff excluded; single allocation, 1 funded, $13 unallocated |
| case_249 | PASS | all 13 checks passed | retrieved 40 records, 2 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_249; LLM gpt-oss-120b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_250 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_250 |
| case_251 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_251; LLM: none, template wording |
| case_253 | PASS | all 13 checks passed | retrieved 11 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_254 | PASS | all 13 checks passed | retrieved 10 records, 1 after cutoff excluded; greedy allocation, 1 funded, $80 unallocated |
| case_255 | PASS | all 13 checks passed | retrieved 27 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_256 | PASS | all 13 checks passed | retrieved 17 records, 0 after cutoff excluded; greedy allocation, 2 funded, $25 unallocated |
| case_257 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-120b (cached): creative, rationale_note |
| case_258 | PASS | all 13 checks passed | retrieved 17 records, 0 after cutoff excluded; greedy allocation, 2 funded, $35 unallocated |
| case_260 | PASS | all 13 checks passed | retrieved 16 records, 1 after cutoff excluded; greedy allocation, 1 funded, $60 unallocated; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_261 | PASS | all 13 checks passed | retrieved 17 records, 0 after cutoff excluded; greedy allocation, 2 funded, $25 unallocated |
| case_263 | PASS | all 13 checks passed | retrieved 16 records, 1 after cutoff excluded; greedy allocation, 1 funded, $68 unallocated; LLM gpt-oss-120b (cached): creative, rationale_note |
| case_264 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 2 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_265 | PASS | all 13 checks passed | retrieved 17 records, 0 after cutoff excluded; greedy allocation, 2 funded, $40 unallocated |
| case_266 | PASS | all 13 checks passed | retrieved 17 records, 0 after cutoff excluded; greedy allocation, 2 funded, $30 unallocated |
| case_267 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-120b (cached): creative, rationale_note |
| case_268 | PASS | all 13 checks passed | retrieved 27 records, 2 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_268; LLM gpt-oss-120b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_270 | PASS | all 13 checks passed | retrieved 27 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_272 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_273 | PASS | all 13 checks passed | retrieved 19 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_274 | PASS | all 13 checks passed | retrieved 18 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-120b (cached): creative, rationale_note |
| case_275 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $25 unallocated; LLM: none, template wording |
| case_276 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-120b (cached): creative, rationale_note |
| case_277 | PASS | all 13 checks passed | retrieved 18 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_281 | PASS | all 13 checks passed | retrieved 17 records, 0 after cutoff excluded; greedy allocation, 1 funded, $63 unallocated; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_282 | PASS | all 13 checks passed | retrieved 16 records, 2 after cutoff excluded; single allocation, 1 funded, $0 unallocated |
| case_283 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM: none, template wording |
| case_285 | PASS | all 13 checks passed | retrieved 18 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): rationale_note |
| case_287 | PASS | all 13 checks passed | retrieved 20 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_288 | PASS | all 13 checks passed | retrieved 19 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_289 | PASS | all 13 checks passed | retrieved 27 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_290 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 1 funded, $80 unallocated |
| case_291 | PASS | all 13 checks passed | retrieved 16 records, 2 after cutoff excluded; single allocation, 1 funded, $0 unallocated |
| case_293 | PASS | all 13 checks passed | retrieved 18 records, 1 after cutoff excluded; bundle allocation, 2 funded, $0 unallocated |
| case_294 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_294 |
| case_295 | PASS | all 13 checks passed | retrieved 27 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_296 | PASS | all 13 checks passed | retrieved 9 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_297 | PASS | all 13 checks passed | retrieved 27 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_298 | PASS | all 13 checks passed | retrieved 10 records, 1 after cutoff excluded; greedy allocation, 1 funded, $75 unallocated |
| case_299 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_300 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_302 | PASS | all 13 checks passed | retrieved 15 records, 1 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_302; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_303 | PASS | all 13 checks passed | retrieved 18 records, 2 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_304 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-120b (cached): creative, rationale_note |
| case_305 | PASS | all 13 checks passed | retrieved 21 records, 2 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_305; LLM gpt-oss-120b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_306 | PASS | all 13 checks passed | retrieved 18 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_307 | PASS | all 13 checks passed | retrieved 17 records, 1 after cutoff excluded; single allocation, 1 funded, $9 unallocated |
| case_308 | PASS | all 13 checks passed | retrieved 18 records, 0 after cutoff excluded; single allocation, 1 funded, $8 unallocated |
| case_309 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_311 | PASS | all 13 checks passed | retrieved 10 records, 1 after cutoff excluded; greedy allocation, 1 funded, $60 unallocated |
| case_312 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_313 | PASS | all 13 checks passed | retrieved 17 records, 1 after cutoff excluded; greedy allocation, 2 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_314 | PASS | all 13 checks passed | retrieved 19 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_315 | PASS | all 13 checks passed | retrieved 11 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_316 | PASS | all 13 checks passed | retrieved 20 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_317 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_317 |
| case_318 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_318 |
| case_319 | PASS | all 13 checks passed | retrieved 17 records, 1 after cutoff excluded; greedy allocation, 2 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_320 | PASS | all 13 checks passed | retrieved 17 records, 1 after cutoff excluded; greedy allocation, 2 funded, $10 unallocated; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_322 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_323 | PASS | all 13 checks passed | retrieved 16 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_325 | PASS | all 13 checks passed | retrieved 19 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_326 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-120b (cached): creative, rationale_note |
| case_327 | PASS | all 13 checks passed | retrieved 10 records, 1 after cutoff excluded; greedy allocation, 1 funded, $60 unallocated |
| case_328 | PASS | all 13 checks passed | retrieved 17 records, 1 after cutoff excluded; greedy allocation, 2 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_329 | PASS | all 13 checks passed | retrieved 15 records, 1 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_330 | PASS | all 13 checks passed | retrieved 17 records, 0 after cutoff excluded; greedy allocation, 2 funded, $33 unallocated |
| case_331 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_332 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 2 funded, $15 unallocated; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_333 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 2 funded, $15 unallocated; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_334 | PASS | all 13 checks passed | retrieved 17 records, 0 after cutoff excluded; greedy allocation, 2 funded, $33 unallocated |
| case_335 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 1 funded, $75 unallocated |
| case_336 | PASS | all 13 checks passed | retrieved 19 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_337 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_337 |
| case_339 | PASS | all 13 checks passed | retrieved 14 records, 1 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_340 | PASS | all 13 checks passed | retrieved 27 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_342 | PASS | all 13 checks passed | retrieved 27 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_343 | PASS | all 13 checks passed | retrieved 16 records, 2 after cutoff excluded; single allocation, 1 funded, $0 unallocated |
| case_346 | PASS | all 13 checks passed | retrieved 16 records, 2 after cutoff excluded; single allocation, 1 funded, $0 unallocated |
| case_347 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_347 |
| case_348 | PASS | all 13 checks passed | retrieved 11 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_349 | PASS | all 13 checks passed | retrieved 16 records, 1 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_350 | PASS | all 13 checks passed | retrieved 18 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_351 | PASS | all 13 checks passed | retrieved 27 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_352 | PASS | all 13 checks passed | retrieved 16 records, 1 after cutoff excluded; greedy allocation, 2 funded, $71 unallocated; test feasibility priced; LLM gpt-oss-120b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_353 | PASS | all 13 checks passed | retrieved 17 records, 0 after cutoff excluded; greedy allocation, 2 funded, $35 unallocated |
| case_354 | PASS | all 13 checks passed | retrieved 18 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_355 | PASS | all 13 checks passed | retrieved 19 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_355; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_358 | PASS | all 13 checks passed | retrieved 16 records, 1 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_359 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_360 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_361 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_362 | PASS | all 13 checks passed | retrieved 27 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_364 | PASS | all 13 checks passed | retrieved 19 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-120b (cached): creative, rationale_note |
| case_365 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_366 | PASS | all 13 checks passed | retrieved 16 records, 1 after cutoff excluded; greedy allocation, 1 funded, $73 unallocated; LLM gpt-oss-20b (cached): rationale_note |
| case_367 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 1 funded, $65 unallocated |
| case_370 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 1 funded, $80 unallocated |
| case_371 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_372 | PASS | all 13 checks passed | retrieved 27 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_374 | PASS | all 13 checks passed | retrieved 16 records, 1 after cutoff excluded; greedy allocation, 2 funded, $37 unallocated; test feasibility priced; LLM gpt-oss-120b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_375 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 2 funded, $15 unallocated; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_376 | PASS | all 13 checks passed | retrieved 27 records, 2 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_376; LLM gpt-oss-120b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_377 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_378 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_378 |
| case_379 | PASS | all 13 checks passed | retrieved 27 records, 2 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_379; LLM: none, template wording |
| case_380 | PASS | all 13 checks passed | retrieved 18 records, 0 after cutoff excluded; single allocation, 1 funded, $0 unallocated |
| case_382 | PASS | all 13 checks passed | retrieved 17 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_383 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 2 funded, $0 unallocated; LLM gpt-oss-120b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_384 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_385 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 1 funded, $65 unallocated |
| case_386 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 2 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_387 | PASS | all 13 checks passed | retrieved 27 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_388 | PASS | all 13 checks passed | retrieved 21 records, 2 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_388; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_389 | PASS | all 13 checks passed | retrieved 17 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_390 | PASS | all 13 checks passed | retrieved 10 records, 1 after cutoff excluded; greedy allocation, 1 funded, $75 unallocated |
| case_391 | PASS | all 13 checks passed | retrieved 27 records, 2 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_391; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_392 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 2 funded, $15 unallocated; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_393 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_393 |
| case_394 | PASS | all 13 checks passed | retrieved 40 records, 2 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_394; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_395 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_396 | PASS | all 13 checks passed | retrieved 17 records, 0 after cutoff excluded; greedy allocation, 2 funded, $25 unallocated |
| case_397 | PASS | all 13 checks passed | retrieved 27 records, 2 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_397; LLM gpt-oss-120b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_398 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_399 | PASS | all 13 checks passed | retrieved 15 records, 1 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_399; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_400 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_401 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 2 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_402 | PASS | all 13 checks passed | retrieved 17 records, 1 after cutoff excluded; greedy allocation, 2 funded, $10 unallocated; LLM gpt-oss-120b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_404 | PASS | all 13 checks passed | retrieved 17 records, 1 after cutoff excluded; greedy allocation, 2 funded, $0 unallocated; LLM gpt-oss-120b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_406 | WARN | WARN 11.creative: quoted line is not in ad_113's copy | retrieved 16 records, 1 after cutoff excluded; greedy allocation, 1 funded, $73 unallocated; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_407 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_408 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_409 | PASS | all 13 checks passed | retrieved 21 records, 2 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_409; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed |
| case_411 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_411 |
| case_412 | PASS | all 13 checks passed | retrieved 19 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_412; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_413 | PASS | all 13 checks passed | retrieved 19 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_414 | PASS | all 13 checks passed | retrieved 16 records, 1 after cutoff excluded; greedy allocation, 2 funded, $41 unallocated; test feasibility priced; LLM gpt-oss-120b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_415 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_415; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_416 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 2 funded, $15 unallocated; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_417 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_418 | PASS | all 13 checks passed | retrieved 12 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_419 | PASS | all 13 checks passed | retrieved 17 records, 0 after cutoff excluded; greedy allocation, 2 funded, $25 unallocated |
| case_421 | PASS | all 13 checks passed | retrieved 11 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_422 | PASS | all 13 checks passed | retrieved 11 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_423 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 1 funded, $70 unallocated |
| case_424 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_424 |
| case_425 | PASS | all 13 checks passed | retrieved 19 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_426 | PASS | all 13 checks passed | retrieved 16 records, 1 after cutoff excluded; greedy allocation, 2 funded, $46 unallocated; test feasibility priced; LLM gpt-oss-120b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_427 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_427 |
| case_429 | PASS | all 13 checks passed | retrieved 16 records, 1 after cutoff excluded; greedy allocation, 0 funded, $140 unallocated |
| case_430 | PASS | all 13 checks passed | retrieved 17 records, 0 after cutoff excluded; greedy allocation, 2 funded, $38 unallocated |
| case_431 | PASS | all 13 checks passed | retrieved 17 records, 1 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_432 | PASS | all 13 checks passed | retrieved 16 records, 1 after cutoff excluded; greedy allocation, 1 funded, $68 unallocated; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_433 | PASS | all 13 checks passed | retrieved 21 records, 1 after cutoff excluded; greedy allocation, 1 funded, $30 unallocated; test feasibility priced; LLM gpt-oss-120b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_434 | PASS | all 13 checks passed | retrieved 20 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_435 | PASS | all 13 checks passed | retrieved 27 records, 2 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_435; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_436 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 1 funded, $73 unallocated |
| case_437 | PASS | all 13 checks passed | retrieved 15 records, 1 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_437; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_438 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_438 |
| case_440 | PASS | all 13 checks passed | retrieved 17 records, 1 after cutoff excluded; single allocation, 1 funded, $7 unallocated |
| case_441 | PASS | all 13 checks passed | retrieved 17 records, 0 after cutoff excluded; greedy allocation, 2 funded, $25 unallocated |
| case_442 | PASS | all 13 checks passed | retrieved 18 records, 1 after cutoff excluded; bundle allocation, 2 funded, $20 unallocated |
| case_443 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_444 | PASS | all 13 checks passed | retrieved 17 records, 0 after cutoff excluded; greedy allocation, 2 funded, $25 unallocated |
| case_446 | PASS | all 13 checks passed | retrieved 16 records, 1 after cutoff excluded; greedy allocation, 2 funded, $54 unallocated; test feasibility priced; LLM gpt-oss-120b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_447 | PASS | all 13 checks passed | retrieved 27 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_448 | PASS | all 13 checks passed | retrieved 18 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_449 | PASS | all 13 checks passed | retrieved 19 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_449; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_450 | PASS | all 13 checks passed | retrieved 27 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_451 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_452 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_453 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_454 | PASS | all 13 checks passed | retrieved 21 records, 2 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_454; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_455 | PASS | all 13 checks passed | retrieved 21 records, 2 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_455; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_456 | PASS | all 13 checks passed | retrieved 27 records, 2 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_456; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_457 | PASS | all 13 checks passed | retrieved 21 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_457; LLM gpt-oss-20b (cached): creative |
| case_458 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_458; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_459 | PASS | all 13 checks passed | retrieved 20 records, 1 after cutoff excluded; greedy allocation, 1 funded, $30 unallocated; test feasibility priced; LLM gpt-oss-120b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_460 | PASS | all 13 checks passed | retrieved 27 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_461 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_462 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 1 funded, $63 unallocated |
| case_463 | PASS | all 13 checks passed | retrieved 17 records, 0 after cutoff excluded; greedy allocation, 2 funded, $28 unallocated |
| case_464 | PASS | all 13 checks passed | retrieved 27 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_465 | PASS | all 13 checks passed | retrieved 17 records, 1 after cutoff excluded; greedy allocation, 2 funded, $10 unallocated; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_466 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_467 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_468 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_469 | PASS | all 13 checks passed | retrieved 18 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_470 | PASS | all 13 checks passed | retrieved 17 records, 1 after cutoff excluded; single allocation, 0 funded, $135 unallocated |
| case_471 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_471; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_472 | PASS | all 13 checks passed | retrieved 17 records, 0 after cutoff excluded; greedy allocation, 2 funded, $28 unallocated |
| case_473 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 1 funded, $78 unallocated |
| case_474 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_474; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_477 | PASS | all 13 checks passed | retrieved 17 records, 1 after cutoff excluded; single allocation, 1 funded, $14 unallocated |
| case_479 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_479; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_480 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_481 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_482 | PASS | all 13 checks passed | retrieved 17 records, 0 after cutoff excluded; greedy allocation, 1 funded, $68 unallocated; LLM gpt-oss-120b (cached): creative, rationale_note |
| case_483 | PASS | all 13 checks passed | retrieved 18 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_484 | PASS | all 13 checks passed | retrieved 20 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_485 | PASS | all 13 checks passed | retrieved 18 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_486 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_486 |
| case_487 | PASS | all 13 checks passed | retrieved 10 records, 1 after cutoff excluded; greedy allocation, 1 funded, $60 unallocated |
| case_488 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_490 | PASS | all 13 checks passed | retrieved 16 records, 1 after cutoff excluded; greedy allocation, 2 funded, $41 unallocated; test feasibility priced; LLM gpt-oss-120b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_491 | PASS | all 13 checks passed | retrieved 27 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_492 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 1 funded, $78 unallocated |
| case_494 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_495 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 2 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_497 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_498 | PASS | all 13 checks passed | retrieved 10 records, 1 after cutoff excluded; greedy allocation, 1 funded, $73 unallocated |
| case_499 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_500 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 2 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_501 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_501 |
| case_502 | PASS | all 13 checks passed | retrieved 19 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_503 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_503 |
| case_505 | PASS | all 13 checks passed | retrieved 17 records, 0 after cutoff excluded; greedy allocation, 2 funded, $40 unallocated |
| case_507 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_510 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_512 | PASS | all 13 checks passed | retrieved 17 records, 0 after cutoff excluded; greedy allocation, 2 funded, $28 unallocated |
| case_513 | PASS | all 13 checks passed | retrieved 19 records, 2 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_514 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 1 funded, $63 unallocated |
| case_515 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 2 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_516 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_517 | PASS | all 13 checks passed | retrieved 19 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_518 | PASS | all 13 checks passed | retrieved 17 records, 1 after cutoff excluded; single allocation, 1 funded, $0 unallocated |
| case_519 | PASS | all 13 checks passed | retrieved 20 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_520 | PASS | all 13 checks passed | retrieved 18 records, 0 after cutoff excluded; single allocation, 1 funded, $7 unallocated |
| case_521 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_522 | PASS | all 13 checks passed | retrieved 10 records, 1 after cutoff excluded; greedy allocation, 1 funded, $63 unallocated |
| case_523 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 2 funded, $15 unallocated; LLM gpt-oss-120b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_525 | PASS | all 13 checks passed | retrieved 16 records, 1 after cutoff excluded; greedy allocation, 1 funded, $70 unallocated; LLM: none, template wording |
| case_526 | PASS | all 13 checks passed | retrieved 17 records, 0 after cutoff excluded; greedy allocation, 2 funded, $30 unallocated |
| case_528 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_528; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_529 | PASS | all 13 checks passed | retrieved 17 records, 0 after cutoff excluded; greedy allocation, 2 funded, $28 unallocated |
| case_531 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_531 |
| case_532 | PASS | all 13 checks passed | retrieved 9 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_533 | PASS | all 13 checks passed | retrieved 17 records, 1 after cutoff excluded; greedy allocation, 2 funded, $10 unallocated; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_534 | PASS | all 13 checks passed | retrieved 19 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM: none, template wording |
| case_535 | PASS | all 13 checks passed | retrieved 11 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_536 | PASS | all 13 checks passed | retrieved 27 records, 2 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_536; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_537 | PASS | all 13 checks passed | retrieved 17 records, 0 after cutoff excluded; greedy allocation, 2 funded, $30 unallocated |
| case_538 | PASS | all 13 checks passed | retrieved 27 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_539 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_539 |
| case_541 | PASS | all 13 checks passed | retrieved 20 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_541; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_542 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_543 | PASS | all 13 checks passed | retrieved 27 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_544 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_545 | PASS | all 13 checks passed | retrieved 10 records, 1 after cutoff excluded; greedy allocation, 1 funded, $65 unallocated |
| case_546 | PASS | all 13 checks passed | retrieved 17 records, 0 after cutoff excluded; greedy allocation, 2 funded, $38 unallocated |
| case_547 | PASS | all 13 checks passed | retrieved 27 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_548 | PASS | all 13 checks passed | retrieved 14 records, 1 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_550 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_550; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_551 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_552 | PASS | all 13 checks passed | retrieved 17 records, 0 after cutoff excluded; greedy allocation, 2 funded, $35 unallocated |
| case_553 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_554 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_555 | PASS | all 13 checks passed | retrieved 10 records, 1 after cutoff excluded; greedy allocation, 1 funded, $70 unallocated |
| case_556 | PASS | all 13 checks passed | retrieved 17 records, 0 after cutoff excluded; greedy allocation, 2 funded, $38 unallocated |
| case_557 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 1 funded, $63 unallocated |
| case_559 | PASS | all 13 checks passed | retrieved 10 records, 1 after cutoff excluded; greedy allocation, 1 funded, $63 unallocated |
| case_561 | PASS | all 13 checks passed | retrieved 15 records, 1 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_561; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_562 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_565 | PASS | all 13 checks passed | retrieved 19 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_565 |
| case_567 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_568 | PASS | all 13 checks passed | retrieved 11 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_569 | PASS | all 13 checks passed | retrieved 9 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_570 | PASS | all 13 checks passed | retrieved 22 records, 2 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_571 | PASS | all 13 checks passed | retrieved 17 records, 0 after cutoff excluded; greedy allocation, 1 funded, $68 unallocated; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_572 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-120b (cached): creative, rationale_note |
| case_573 | PASS | all 13 checks passed | retrieved 18 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM: none, template wording |
| case_574 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_575 | PASS | all 13 checks passed | retrieved 17 records, 0 after cutoff excluded; greedy allocation, 2 funded, $40 unallocated |
| case_576 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 1 funded, $68 unallocated |
| case_577 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_578 | PASS | all 13 checks passed | retrieved 17 records, 0 after cutoff excluded; greedy allocation, 1 funded, $70 unallocated; LLM: none, template wording |
| case_579 | PASS | all 13 checks passed | retrieved 21 records, 2 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_579; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_580 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_581 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_582 | PASS | all 13 checks passed | retrieved 19 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM: none, template wording |
| case_584 | PASS | all 13 checks passed | retrieved 17 records, 0 after cutoff excluded; greedy allocation, 2 funded, $45 unallocated |
| case_585 | PASS | all 13 checks passed | retrieved 17 records, 0 after cutoff excluded; greedy allocation, 2 funded, $40 unallocated |
| case_586 | PASS | all 13 checks passed | retrieved 18 records, 0 after cutoff excluded; single allocation, 1 funded, $16 unallocated |
| case_587 | PASS | all 13 checks passed | retrieved 19 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM: none, template wording |
| case_588 | PASS | all 13 checks passed | retrieved 21 records, 2 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_588; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_589 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_590 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_591 | PASS | all 13 checks passed | retrieved 17 records, 0 after cutoff excluded; greedy allocation, 2 funded, $43 unallocated |
| case_592 | PASS | all 13 checks passed | retrieved 16 records, 1 after cutoff excluded; greedy allocation, 2 funded, $57 unallocated; test feasibility priced; LLM gpt-oss-120b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_593 | PASS | all 13 checks passed | retrieved 27 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_595 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-120b (cached): creative, rationale_note |
| case_596 | PASS | all 13 checks passed | retrieved 20 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_596; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_597 | PASS | all 13 checks passed | retrieved 10 records, 1 after cutoff excluded; greedy allocation, 1 funded, $63 unallocated |
| case_598 | PASS | all 13 checks passed | retrieved 16 records, 1 after cutoff excluded; greedy allocation, 2 funded, $65 unallocated; test feasibility priced; LLM gpt-oss-120b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_599 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_600 | PASS | all 13 checks passed | retrieved 17 records, 1 after cutoff excluded; greedy allocation, 2 funded, $10 unallocated; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_601 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_602 | PASS | all 13 checks passed | retrieved 27 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_603 | PASS | all 13 checks passed | retrieved 27 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_604 | PASS | all 13 checks passed | retrieved 16 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_605 | PASS | all 13 checks passed | retrieved 17 records, 0 after cutoff excluded; greedy allocation, 2 funded, $38 unallocated |
| case_606 | PASS | all 13 checks passed | retrieved 18 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM: none, template wording |
| case_607 | PASS | all 13 checks passed | retrieved 19 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM: none, template wording |
| case_608 | PASS | all 13 checks passed | retrieved 27 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_609 | PASS | all 13 checks passed | retrieved 10 records, 1 after cutoff excluded; greedy allocation, 1 funded, $65 unallocated |
| case_610 | PASS | all 13 checks passed | retrieved 14 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_611 | PASS | all 13 checks passed | retrieved 27 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_612 | PASS | all 13 checks passed | retrieved 27 records, 2 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_612; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_613 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_613 |
| case_614 | PASS | all 13 checks passed | retrieved 25 records, 2 after cutoff excluded; greedy allocation, 2 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_617 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_618 | PASS | all 13 checks passed | retrieved 17 records, 1 after cutoff excluded; greedy allocation, 2 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_619 | PASS | all 13 checks passed | retrieved 10 records, 1 after cutoff excluded; greedy allocation, 1 funded, $80 unallocated |
| case_620 | PASS | all 13 checks passed | retrieved 17 records, 0 after cutoff excluded; greedy allocation, 2 funded, $35 unallocated |
| case_621 | PASS | all 13 checks passed | retrieved 11 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_622 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_624 | PASS | all 13 checks passed | retrieved 27 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_625 | PASS | all 13 checks passed | retrieved 18 records, 2 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_626 | PASS | all 13 checks passed | retrieved 17 records, 1 after cutoff excluded; single allocation, 1 funded, $0 unallocated |
| case_627 | PASS | all 13 checks passed | retrieved 27 records, 2 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_627; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, test.decision_rule, rationale_note |
| case_628 | PASS | all 13 checks passed | retrieved 17 records, 1 after cutoff excluded; greedy allocation, 2 funded, $10 unallocated; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_629 | PASS | all 13 checks passed | retrieved 13 records, 1 after cutoff excluded; greedy allocation, 1 funded, $78 unallocated |
| case_631 | PASS | all 13 checks passed | retrieved 17 records, 1 after cutoff excluded; greedy allocation, 2 funded, $0 unallocated; LLM gpt-oss-20b (cached): creative, test.arms, test.varied, test.held_fixed, rationale_note |
| case_632 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_632 |
| case_634 | PASS | all 13 checks passed | retrieved 11 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_635 | PASS | all 13 checks passed | retrieved 11 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated |
| case_638 | PASS | all 13 checks passed | retrieved 19 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_638; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_639 | PASS | all 13 checks passed | retrieved 20 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_639; LLM gpt-oss-20b (cached): creative, rationale_note |
| case_640 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_640 |
| case_641 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_641 |
| case_642 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_642 |
| case_643 | PASS | all 13 checks passed | retrieved 15 records, 0 after cutoff excluded; greedy allocation, 1 funded, $0 unallocated; analyzed ab-test_643 |
