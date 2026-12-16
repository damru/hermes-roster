---
name: refresh-data
description: Rebuild data/data.json and data/data-openrouter.json from the provider catalogs and the LLM Stats scores, then check the result.
---

# Refresh data

- Scores come from `data/llmstats.txt` (13 columns, edited by hand, not fetched)
- Catalogs: `python src/roster.py refresh` downloads both providers
  - Keys are read from `NOUS_API_KEY` and `OPENROUTER_API_KEY`; never ask for them
  - Offline: `--provider nous --catalog-file data/nous.json`, same for `openrouter`
- Read the log line of each provider: models scored out of entries, `no score`, merged variants
- A model listed under `no score` has no row in `llmstats.txt`, or its name differs: check `ALIASES` in `src/catalog.py`
- `fetched_at` is stamped by the command; do not edit it
- Run the `verify` skill, then commit the two data files alone: `chore(data): refresh catalogs`
