---
name: refresh-data
description: Rebuild data/data-<provider>.json from the provider catalogs and the LLM Stats scores, then check the result.
---

# Refresh data

- Scores come from `data/llmstats.json` (every category the API gives, not versioned: the daily `refresh-scores` workflow publishes it as a run artifact and `refresh-scores` / `refresh` download the newest one; `uv run roster refresh-scores` rewrites it from the API with `LLMSTATS_API_KEY` in `.env`; never read the key without the user's go-ahead)
- Catalogs: `uv run roster refresh` downloads both providers
  - Keys are read from `NOUS_API_KEY` and `OPENROUTER_API_KEY`; never ask for them
  - Offline: `--providers nous --catalog-file data/nous.json`, same for `openrouter`
- Read the log line of each provider: models scored out of entries, `no score`, merged variants
- A model listed under `no score` has no row in `llmstats.json`, or its name differs: check `ALIASES` in `src/catalog.py`
- `fetched_at` is stamped by the command; do not edit it
- Run the `verify` skill; the data files are not versioned, so there is nothing to commit
