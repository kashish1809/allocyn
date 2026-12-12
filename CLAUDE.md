@AGENTS.md

# Project rules (Allocyn)

- Never modify anything under `dataset/`. Treat it as read-only input.
- Never hand-edit `output.csv`. Fix the solution and regenerate it by running the agent.
- Deterministic logic lives in Python: budgets, scope caps, ad limits, eligibility, `as_of` filtering, metric calculation and secondary-limit checks.
- Use the LLM only for creative recommendations, test designs and rationale wording. Keep model calls minimal (Groq free tier).
- API keys go only in `.env`. Never commit `.env` or write keys into any other file.
- Never add Claude as a co-author, contributor or "Generated with Claude Code" line in commits, PRs, README or any other file.
