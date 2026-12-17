# Hermes Roster

- Picks the best model per Hermes profile, alias and auxiliary slot: quality (LLM Stats scores) against price (Nous and OpenRouter catalogs)
- Python 3.10+; one dependency, `ruamel.yaml`, declared in `pyproject.toml`, to write into Hermes quickly
- Run with `uv run roster <command>` (the `roster` script of `pyproject.toml`); plain Python also works: `python src/roster.py <command>` after `python -m pip install ruamel.yaml`
- One engine, two front ends: the CLI (`src/roster.py`) and the web app (`src/server.py` + `src/roster.html`)

## Layout

- `src/engine.py`: selection maths, no I/O
- `src/providers.py`: one adapter per model provider, common interface (see `docs/cli.md`, Adding a provider)
  - Source order: the provider's own catalog first, models.dev only when it has none or as a fallback (see `docs/cli.md`)
- `src/llmstats.py`: LLM Stats API client, rewrites the scores file (`refresh-scores`)
- `src/catalog.py`: builds `data/data-<provider>.json` from an adapter's entries and the LLM Stats scores file
- `src/store.py`: data files, weights file, saved snapshot
- `src/hermes.py`: everything that touches a Hermes install (detect, read, write `config.yaml`)
- `src/roster.py`: the CLI, the entry point
- `src/server.py`: HTTP API, never imports the CLI
- `src/roster.html`: the whole page, one file, no build step
- `docs/`: `cli.md`, `method.md`; `tests/`: see Verify; `tests/fixtures/`: small catalogs and scores the tests build their data from
- `data/`: only `weights.example.json` and `llmstats.json` are versioned; everything else is generated or provided (see `.agents/rules/code.md`)
- `.github/workflows/refresh-scores.yml`: daily `refresh-scores`, commits `data/llmstats.json` when it changed (secret `LLMSTATS_API_KEY`)

## Setup and run

- Install, first `refresh`, `serve`, `select`, `update`: see `README.md`; every option: `docs/cli.md`
- Scores file `data/llmstats.json`: provided by the user, or rewritten by `roster refresh-scores` from the LLM Stats API; never invent it
- LLM Stats key: `LLMSTATS_API_KEY` in the `.env` file at the repository root, filled by the user; never read, print or ask for its value
- API keys (`NOUS_API_KEY`, `OPENROUTER_API_KEY`) come from the environment; never ask for them, never type them
- Do not start `serve` yourself unless asked: the user runs it
- `update --apply` writes into Hermes: only on the user's explicit go-ahead, preview with `--dry-run` first (`.agents/rules/hermes-safety.md`)
- `revert` restores weights only, not the Hermes config

## Keep the data fresh

- The LLM Stats scores (`data/llmstats.json`) are refreshed daily by the GitHub Actions workflow and committed: a `git pull` brings them
- The workflow mirrors the API's own model list: every model LLM Stats knows is read (the provider catalogs are not needed there), and one read every 7 days (`--max-age 7`) keeps it well inside the plan's 250 calls a day. So `git pull` gives the complete extract, and the local `refresh` only has to match it against the catalogs. Run `refresh-scores --all` by hand only to force a full pass.
- Prices and catalogs (`data/data-<provider>.json`, not versioned) are rebuilt on the machine by `uv run roster refresh`
- After installing the repo, suggest once a scheduled update to the user, do not create it unasked
- Command to schedule, from the repo root: `git pull --ff-only && uv run roster refresh`
- Interval: daily is enough, weekly at least
- It never touches the Hermes config, so it is safe unattended; `refresh` exits with 1 if a provider failed
- `git pull --ff-only` stops on local changes or a diverged branch instead of merging: look at it, do not force it
- To apply the new data to Hermes, a human still runs `roster update --apply` after reviewing
- Ways to schedule: `cron` on Linux/macOS (`0 6 * * * cd /path/to/hermes-roster && git pull --ff-only && uv run roster refresh`), Windows Task Scheduler, or a scheduled task of the agent tool in use
- Without the workflow (a fork, a repo without the secret), `uv run roster refresh-scores` rewrites the scores by hand: key `LLMSTATS_API_KEY` in `.env`, about 100 API calls

## Verify

```bash
uv run tests/test_cli.py
uv run tests/test_api.py
uv run tests/test_engine.py
node tests/uitest13.js
```

- All four must pass before a commit
- `uv run` installs `ruamel.yaml`; with plain `python`, the direct-write tests are skipped with a message when it is missing

## Rules

Details in `.agents/rules/`; each file has a `description` and, when it applies to some files only, a `paths` list of globs (no `paths`: always applies):

- `code.md`: style, comments, module boundaries, single sources of truth
- `hermes-safety.md`: what may touch a real Hermes install
- `page.md`: the web page, themes, text
- `git.md`: commits and pushing

Skills in `.agents/skills/`: `verify`, `refresh-data`.
