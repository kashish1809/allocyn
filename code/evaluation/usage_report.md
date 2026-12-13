# Token usage and cost

- Run: `python3 code/main.py` on the scored set, 500 requests (222 needed LLM wording).
- Source: `code/out/usage.json` and `cache/llm/ledger.jsonl`.
- Provider: Groq (OpenAI-compatible chat completions API).
- Generated: 2026-12-13 11:39 +0530.

## Per model (calls behind output.csv)

A cached call is an earlier live call reused from `cache/llm/`; its original token counts are counted once per use. Live calls are the ones this run sent; cached calls were sent live by earlier runs, and the ledger section below lists every live call the budget-aware runs sent.

| Provider | Model | Role | Live calls | Cached calls | Input tokens | Output tokens | Total tokens | Est. cost (USD) |
|---|---|---|---:|---:|---:|---:|---:|---:|
| Groq | `openai/gpt-oss-120b` | creative and test wording, highest-value cases first | 0 | 61 | 70,440 | 22,881 | 93,321 | 0.0395 |
| Groq | `openai/gpt-oss-20b` | creative and test wording, primary for this run and fallback for 120b | 0 | 143 | 158,462 | 37,678 | 196,140 | 0.0405 |
| Groq | `qwen/qwen3.8-27b` | image and video keyframe captions (vision) | 2 | 30 | 75,218 | 4,453 | 79,671 | 0.0780 |
| **Total** | | | **2** | **234** | **304,120** | **65,012** | **369,132** | **0.1580** |

## Totals per request

| Measure | Value |
|---|---:|
| Requests in the run | 500 |
| Model calls (live + cached) | 236 |
| Total tokens | 369,132 |
| Average tokens per request (total / 500) | 738.3 |
| Actual cost (Groq free tier) | $0.00 |
| Estimated cost at list prices | $0.1580 |
| Estimated cost per request (/ 500) | $0.000316 |

Most requests need no model call: allocations, metrics, limits, comparisons and evidence are computed in Python. Only cases that need creative or test wording call a text model, and repeated questions share one cached call.

## Prices used for the estimate

Source: Groq model list, https://console.groq.com/docs/models, column "Price per 1M tokens", read 2026-12-13 (the page shows no as-of date and no separate image price). The run itself used the free tier, so nothing was billed.

| Model | Input, USD per 1M tokens | Output, USD per 1M tokens |
|---|---:|---:|
| `openai/gpt-oss-120b` | 0.33 | 0.71 |
| `openai/gpt-oss-20b` | 0.17 | 0.36 |
| `qwen/qwen3.8-27b` | 0.80 | 4.00 |

## Live calls actually sent (ledger)

Every live call made by the budget-aware runs, including replies that were truncated or invalid and discarded (those fell back to the other model or to templates).

| Day | Model | Calls | Discarded | Tokens | Est. cost (USD) |
|---|---|---:|---:|---:|---:|
| 2026-12-13 | `openai/gpt-oss-120b` | 37 | 0 | 58,539 | ≤0.0416 |
| 2026-12-13 | `openai/gpt-oss-20b` | 116 | 0 | 158,980 | ≤0.0572 |
| 2026-12-13 | `qwen/qwen3.8-27b` | 17 | 6 | 45,956 | ≤0.1838 |

## Run budgets

| Model | Budget | Spent before run | Spent this run | Remaining |
|---|---:|---:|---:|---:|
| `openai/gpt-oss-120b` | 60,000 | 58,539 | 0 | 1,461 |
| `openai/gpt-oss-20b` | 160,000 | 158,980 | 0 | 1,020 |
| `qwen/qwen3.8-27b` | 140,000 | 40,336 | 5,620 | 94,044 |

## Wording source by case priority

| Priority | Cases | LLM wording | Templates | By model |
|---|---:|---:|---:|---|
| test with price or deadline | 20 | 20 | 0 | gpt-oss-120b 20 |
| creative restriction | 64 | 57 | 7 | gpt-oss-120b 28, gpt-oss-20b 29 |
| other test | 80 | 77 | 3 | gpt-oss-20b 71, gpt-oss-120b 6 |
| other creative | 58 | 50 | 8 | gpt-oss-20b 43, gpt-oss-120b 7 |

No API keys, organization IDs or other credentials appear in this report or in the usage files.
