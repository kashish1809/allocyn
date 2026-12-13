# Run notes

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
