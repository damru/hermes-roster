# Hermes Roster

- Picks the best model per Hermes profile, alias and auxiliary slot: quality (LLM Stats scores) against price (Nous and OpenRouter catalogs)
- Python 3.10+; one dependency, `ruamel.yaml`, declared in `pyproject.toml`, to write into Hermes quickly
- Run with `uv run roster <command>` (the `roster` script of `pyproject.toml`); plain Python also works: `python src/roster.py <command>` after `python -m pip install ruamel.yaml`
- One engine, two front ends: the CLI (`src/roster.py`) and the web app (`src/server.py` + `src/roster.html`)

## Layout

- `src/engine.py`: selection maths, no I/O
- `src/providers.py`: one adapter per model provider, common interface (see `docs/cli.md`, Adding a provider)
- `src/catalog.py`: builds `data/data-<provider>.json` from an adapter's entries and the LLM Stats scores file
- `src/store.py`: data files, weights file, saved snapshot
- `src/hermes.py`: everything that touches a Hermes install (detect, read, write `config.yaml`)
- `src/roster.py`: the CLI, the entry point
- `src/server.py`: HTTP API, never imports the CLI
- `src/roster.html`: the whole page, one file, no build step
- `docs/`: `cli.md`, `method.md`; `tests/`: see Verify; `tests/fixtures/`: small catalogs and scores the tests build their data from
- `data/`: only `weights.example.json` is versioned; everything else is generated or provided (see `.agents/rules/code.md`)

## Setup

- Install `uv` (https://docs.astral.sh/uv/); first `uv run` installs Python and `ruamel.yaml`
- Without `uv`: `python -m pip install ruamel.yaml`, then `python src/roster.py <command>`
- Scores file `data/llmstats.txt` (13 columns, see `docs/method.md`): provided by the user, never fetched; ask where it is, do not invent it
- `uv run roster refresh` once after cloning: builds `data/data-<provider>.json` (not versioned)
- Providers refreshed: those found in the Hermes config, else all; `--providers a,b,c` to choose; `--hermes-home DIR` for another Hermes root
- API keys (`NOUS_API_KEY`, `OPENROUTER_API_KEY`) are read from the environment; never ask for them, never type them
- Hermes root: `--hermes-home`, else the detected install; weights file: `<hermes root>/.roster/roster-weights.json`

## Run

- Web page: `uv run roster serve [--hermes-home DIR]`, then open the printed URL (single-threaded: a refresh from the page blocks it)
- Pick without writing: `uv run roster select --format hermes`
- Preview a write: `uv run roster update --apply --dry-run --profile NAME`
- Write to Hermes: `uv run roster update --apply --profile NAME`; only on the user's explicit go-ahead (see `.agents/rules/hermes-safety.md`)
- Back to the weights of the last write: `uv run roster revert` (weights only, not the Hermes config)
- Do not start `serve` yourself unless asked: the user runs it
- All commands and options: `docs/cli.md`

## Keep the data fresh

- Prices and catalogs move; data files age
- When the user has no recurring refresh, suggest one once, do not create it unasked
- Command to schedule: `uv run roster refresh` (run from the repo root; exit code 1 if a provider failed)
- Interval: daily is enough, weekly at least
- `refresh` rewrites `data/` only: it never touches the Hermes config, so it is safe unattended
- To apply the new data to Hermes, a human still runs `roster update --apply` after reviewing
- Ways to schedule: Windows Task Scheduler, `cron` on Linux/macOS, or a scheduled task of the agent tool in use
- Example crontab: `0 6 * * * cd /path/to/hermes-roster && uv run roster refresh`
- The scores file does not refresh itself: renew `data/llmstats.txt` by hand when LLM Stats changes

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
