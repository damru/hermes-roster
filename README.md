# roster: choosing Hermes models

Layout:

- `src/roster.py`: Python CLI, no dependencies
- `src/engine.py`: selection engine (CLI and API)
- `src/catalog.py`: provider catalogs (Nous, OpenRouter) + LLM-Stats scores -> `data/data-<provider>.json`
- `src/server.py` + `src/roster.html`: `roster serve` serves the page and the API; the engine only exists in Python
- `data/data.json`, `data/data-openrouter.json`: snapshot of the provider catalog + LLM-Stats scores (Dec 14, 2026)
- `data/llmstats.txt`: LLM-Stats scores (input of `refresh`)
- `data/weights.example.json`: format of the weights file (export of the page)
- `tests/test_cli.py`, `tests/test_api.py`, `tests/uitest13.js`: tests, none touches Hermes

## Two save levels

- **live** (default): `update` writes `live.json` (weights + selection). Does not touch Hermes.
- **permanent**: `update --apply` writes to Hermes via `hermes config set`, only if the hermes CLI is detected
  (PATH, `--hermes`, `HERMES_BIN`, `<HERMES_HOME>/bin`). Each `config.yaml` is backed up before writing.
  - `model_aliases.<alias>.{model,provider}` per profile; the alias list is the `aliases` section of the weights file (default: `free` + small 25, medium 40, deep 50, frontier 58; e.g. `{"free":{}, "tiny":{"floor":30}}`). A removed alias is not deleted from Hermes.
  - `auxiliary.<slot>.{model,provider}` (`web_extract` is ignored: no longer an auxiliary LLM in Hermes)

```
python src/roster.py update --weights data/weights.example.json
python src/roster.py update --weights data/weights.example.json --apply --dry-run --profile default --profile ada
python src/roster.py update --weights data/weights.example.json --apply --profile ada
python src/roster.py select --format hermes
python src/roster.py profiles --out hermes-profiles.json   # detected Hermes profiles + description
```

`profiles` reads `<Hermes root>/profiles/*` (+ default); description = `profile.yaml` (`description:`), else the first paragraph of `SOUL.md`.
Import `hermes-profiles.json` into the page ("Import a file"): the profile list becomes Hermes's.
`update --all` targets the detected profiles. A profile missing from `data.json` starts from the default profile's weights.

Weights file format: `{version:2, delta, aliases, profiles:{id:{weights:[…8]}}, aux:{slot:{weights:[…8], sat}}}`. The 8 weights: Reasoning (Reasoning + Math indices), Preference (overall score), Coding, Agents & tools (Agents + Tools + Search), Vision, Long context (Long Ctx), Domains (Writing + Finance + Legal + Health), Economy. Each LLM-Stats index is aligned to the overall score scale, then averaged within its axis; an index missing for a model is ignored. `version:1` files (4 weights: reasoning, preference, agents, economy) are still read; vision replaces reasoning for the `vision` slot. Data: `llmstats.txt` (13 columns, snapshot of Dec 15, 2026).
Missing = default. Weights are renormalized to sum 1.

## Dynamic auxiliary slots

- The `aux` section of the settings file is the slot list: one key = `auxiliary.<key>` in config.yaml
- `aux` missing: initial list (vision, compression, skills_hub, approval, review, mcp, title_generation, memory_query_rewrite, tts_audio_tags, triage_specifier, kanban_decomposer, profile_describer, goal_judge, curator, monitor, background_review, moa_reference, moa_aggregator)
- `aux: {}`: no slot written
- Key: `^[a-z][a-z0-9_]{0,63}$`
- Key outside the catalog (known presets): generic weights, floor 25, sufficient Q 40, input share 0.75
- `--apply` also writes `auxiliary.<slot>.fallback_chain` (a one-model fallback list, with that model's provider), passed as JSON to `hermes config set`
- Fallback: best model of the incumbent's equivalence plateau from a different vendor

## Providers (Nous, OpenRouter) and refresh

- `--provider nous|openrouter` on `select` and `update` (default: `providers` field of the weights file, else `nous`)
- Data: `data.json` (nous), `data-openrouter.json`
- Hermes writes use the chosen provider: `auxiliary.<slot>.provider` and `model_aliases.<alias>.provider` = `openrouter`
- `refresh` rebuilds `data-<provider>.json` for ALL providers: provider catalog + LLM-Stats scores (`llmstats.txt`); a failing provider does not stop the others (exit code 1 if any failed)
  - `refresh --provider P` refreshes only provider P
  - `--catalog-file f.json` (use an already downloaded catalog) and `--out` (output file) require `--provider`
  - OpenRouter: `GET https://openrouter.ai/api/v1/models?limit=500`, header `Authorization: Bearer $OPENROUTER_API_KEY` only if the variable exists (the catalog can also be read without a key)
- LLM-Stats scores stay an input file (`llmstats.txt`): there is no API to fetch them automatically

## Several providers at once

- Enabled providers accumulate: all their models are candidates together, each keeping its own price
- Weights file: `"providers": ["nous", "openrouter"]` (the old `"provider": "nous"` is still read)
- CLI: `--provider nous --provider openrouter` or `--provider all`; default = providers of the file, else `nous`
- Each incumbent and each fallback carries its provider: `model_aliases.<alias>.provider` and `auxiliary.<slot>.provider` / `fallback_chain` receive the provider of the selected model
- The same model offered by two providers: the cheaper one dominates (cost tolerance 1.25)
- Only enable providers whose key Hermes has: otherwise `--apply` would write an unusable model

## Web interface: `roster serve`

```
python src/roster.py serve [--port 8765] [--weights data/roster-weights.json] [--hermes-home DIR]
```

- Serves `roster.html` and a JSON API on `127.0.0.1` only (single thread, host and origin checked, `application/json` required on POST).
- All computation is done by the Python engine (`engine.py`): the page contains no engine anymore, it sends the state (weights, aliases, providers) to `POST /api/bundle` and displays the result.
- Routes: `GET /api/state` (providers, detected Hermes profiles and slots, saved weights), `POST /api/bundle`, `POST /api/config` (validates a weights file), `POST /api/save` (writes the weights file, this is the "live" level).
- Hermes profiles and auxiliary slots are detected at startup; the page's “Preview changes” / “Write to Hermes” buttons (`POST /api/apply`) do the same as `update --apply`: a preview first, then, after a confirmation, a backup of each `config.yaml` and the `hermes config set` calls. Only an explicit `dry_run: false` writes.
- Tests without a socket: `python tests/test_api.py`.
- Tests: `python tests/test_cli.py`, `python tests/test_api.py`, `node tests/uitest13.js` (page served, `fetch` wired to Python).
