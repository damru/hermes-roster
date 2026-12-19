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
- `src/autopilot.py`: the autopilot pass and its loop, no engine and no HTTP (the work is injected)
- `src/server.py`: HTTP API, never imports the CLI
- `src/roster.html`: the whole page, one file, no build step
- `docs/`: `cli.md`, `method.md`, `DESIGN.md` (tokens and interface rules); `tests/`: see Verify; `tests/fixtures/`: small catalogs and scores the tests build their data from
- `data/`: only `weights.example.json` is versioned; everything else is generated or provided (`llmstats.json` comes from the workflow artifact, see `.agents/rules/code.md`)
- `.github/workflows/refresh-scores.yml`: daily `refresh-scores`, publishes `data/llmstats.json` as a run artifact (14 days, secret `LLMSTATS_API_KEY`); no commit, the file is not versioned, so no conflict with `main`

## Setup and run

- Install, first `refresh`, `serve`, `select`, `update`: see `README.md`; every option: `docs/cli.md`
- Scores file `data/llmstats.json`: downloaded from the last workflow artifact, or rewritten by `roster refresh-scores` from the LLM Stats API; never invent it
- LLM Stats key: `LLMSTATS_API_KEY` in the `.env` file at the repository root, filled by the user; never read, print or ask for its value
- API keys (`NOUS_API_KEY`, `OPENROUTER_API_KEY`) come from the environment; never ask for them, never type them
- Do not start `serve` yourself unless asked: the user runs it
- `select` and `update` take `--axis name=value` (repeatable) to set one weight for a run: use it instead of writing a weights file for a one-off experiment
- `update --apply` writes into Hermes: only on the user's explicit go-ahead, preview with `--dry-run` first (`.agents/rules/hermes-safety.md`)
- `revert` restores weights only, not the Hermes config

## Keep the data fresh

- The LLM Stats scores (`data/llmstats.json`, not versioned) are refreshed daily by the GitHub Actions workflow, which publishes the file as a run artifact: `refresh-scores` and `refresh` download the newest one instead of pulling the repository
- The workflow mirrors the API's own model list: every model LLM Stats knows is read (the provider catalogs are not needed there), and one read every 7 days (`--max-age 7`) keeps it well inside the plan's 250 calls a day. So the artifact holds the complete extract, and the local `refresh` only has to match it against the catalogs. Run `refresh-scores --all` by hand only to force a full pass.
- Prices and catalogs (`data/data-<provider>.json`, not versioned) are rebuilt on the machine by `uv run roster refresh`
- After installing the repo, suggest once to enable the autopilot in the page (Auto button: period 15 minutes to 24 hours), do not enable it unasked
- **Scheduling is the app's job**: an installation enables the autopilot — the page's Auto button, or `uv run roster autopilot --background --minutes 60 --profiles default` — which rebuilds the data and rewrites the plan at each pass. It runs as its own daemon (`autopilot.json` next to the weights file, log in `data/autopilot.log`), with or without `serve`: do not create a cron job, a systemd timer or a scheduled task of the agent tool for the roster, offer the autopilot instead
- The autopilot never calls the LLM Stats API (quota); it reports the age of `data/llmstats.json` and leaves the scores to the workflow's daily run
- A machine without `serve` gets the same schedule from `uv run roster autopilot --install` (systemd user unit, `Restart=always`, linger): the daemon then survives a reboot; `--uninstall` removes it
- Editing the autopilot state by hand to silence a test disables the user's schedule: test with `--weights` on a temporary file instead
- `cron` stays for the scores file only, when the workflow is not used: `0 6 * * * cd /path/to/hermes-roster && git pull --ff-only && uv run roster refresh-scores --max-age 7`
- Manual path, without either: `git pull --ff-only && uv run roster refresh` from the repo root (it never touches the Hermes config, safe unattended, exit 1 if a provider failed); `git pull --ff-only` stops on local changes or a diverged branch instead of merging, look at it, do not force it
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

- `docs.md`: every change carries its documentation (which file for which change)
- `code.md`: style, comments, module boundaries, single sources of truth
- `hermes-safety.md`: what may touch a real Hermes install
- `page.md`: the web page, themes, text; `docs/DESIGN.md` is the authority for its tokens and components
- Commits, branches, remotes and secrets are environment tooling, not project knowledge: they live outside this repository (agent notes, profile skills)

- Skills in `.agents/skills/`: `verify`, `refresh-data`
