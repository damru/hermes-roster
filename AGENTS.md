# Hermes Roster

- Picks the best model per Hermes profile, alias and auxiliary slot: quality (LLM Stats scores) against price (Nous and OpenRouter catalogs)
- A Hermes Agent plugin: this repository is the plugin folder; no package to install, `ruamel.yaml` comes with Hermes
- Run with `hermes roster <command>`; without Hermes: `PYTHONPATH=src python -m hermes_roster.roster <command>`, after `python -m pip install ruamel.yaml`
- One engine, two front ends: the CLI (`src/hermes_roster/roster.py`) and the Roster tab of Hermes (`src/hermes_roster/api.py` + `src/hermes_roster/roster.html`)

## Layout

- `plugin.yaml`, `__init__.py`: the plugin's identity, its commands (built from `roster.parser()`), the autopilot thread and the serve-settings watcher
- `dashboard/`: the tab's two routes in Hermes; `desktop/plugin.js`: the tab, a sandboxed frame around the page (contract: `docs/project/architecture.md`, Inside Hermes)
- `src/hermes_roster/engine.py`: selection maths, no I/O
- `src/hermes_roster/providers.py`: one adapter per model provider, common interface (see `docs/project/architecture.md`, Adding a provider)
  - Source order: the provider's own catalog first, models.dev only when it has none or as a fallback (see `docs/project/architecture.md`)
- `src/hermes_roster/llmstats.py`: LLM Stats API client, rewrites the scores file (`refresh-scores`)
- `src/hermes_roster/catalog.py`: builds `<data>/data-<provider>.json` from an adapter's entries and the LLM Stats scores file
- `src/hermes_roster/store.py`: the one data folder (`$XDG_DATA_HOME/hermes-roster`, else `~/.local/share/hermes-roster`), data files, weights file, saved snapshot, `.env` and the backup layout
- `src/hermes_roster/hermes.py`: everything that touches a Hermes install (detect, read, write `config.yaml`)
- `src/hermes_roster/app.py`: the work shared by the CLI, the page and the autopilot; prints nothing
- `src/hermes_roster/roster.py`: the CLI
- `src/hermes_roster/autopilot.py`: the autopilot settings, pass, thread and lock; no engine and no HTTP (the work is injected)
- `src/hermes_roster/api.py`: the page's API, no transport, never imports the CLI
- `src/hermes_roster/web.py`: the page on a local port, `hermes roster serve`
- `src/hermes_roster/service.py`: the optional `roster-serve.service` systemd user unit and its five-second settings reconciliation; `serve.enabled`, `serve.port` and `serve.lan` stay nested under `plugins.entries.roster.settings.serve`, with no new CLI options
- `src/hermes_roster/roster.html`: the whole page, one file, no build step
- `docs/`: `README.md` is the entry point; `user/` explains the tool to whoever runs it (`cli.md`, `ui.md`, `method.md`, screenshots in `user/img/`), `project/` constrains the code (`prd.md`, `design.md` for tokens and interface rules, `architecture.md` for modules, pipeline, write path, Hermes contract and page API); `tests/`: see Verify; `tests/fixtures/`: small catalogs and scores the tests build their data from; `tests/screenshots.py` renders the page screenshots
- `data/` in a checkout only ships `weights.example.json`; runtime files (catalogs, scores, weights, live) live in `<data>` (`$XDG_DATA_HOME/hermes-roster`, else `~/.local/share/hermes-roster`), backups in `<data>/backups/` (`llmstats.json` is local and never shipped, see `.agents/rules/code.md`)
- CI lives in `.github/workflows/`: `ci.yaml` runs the tests on every PR, `release.yaml` cuts the tag and the GitHub release of the version in `plugin.yaml`, to bump in the PR that deserves one (Hermes installs the plugin from git); the scores refresh itself lives in the autopilot (`.agents/skills/refresh-data/SKILL.md`)

## Setup and run

- Install, first `refresh`, `select`, `update`: see `README.md`; every option: `docs/user/cli.md`
- Scores file `<data>/llmstats.json`: built by `roster refresh-scores` (key `LLMSTATS_API_KEY`), or given whole with `--scores`; never invent it, never redistribute it
- LLM Stats key: `LLMSTATS_API_KEY` in roster's `.env` file (`<data>/.env`, i.e. `$XDG_DATA_HOME/hermes-roster/.env` or `~/.local/share/hermes-roster/.env`), filled by the user; never read, print or ask for its value
- API keys (`NOUS_API_KEY`, `OPENROUTER_API_KEY`) come from the environment or roster's `.env` (Hermes hides its own from plugins); never ask for them, never type them
- Do not enable the plugin or restart the user's gateway unless asked; to try it, use a temporary `HERMES_HOME` (`.agents/rules/hermes-safety.md`)
- `select` and `update` take `--axis name=value` (repeatable) to set one weight for a run: use it instead of writing a weights file for a one-off experiment
- `select` and `update` take `--set key` (repeatable) to elect one staff key for a run (what each key writes: `docs/user/cli.md`, update)
- `update --apply` writes into Hermes: only on the user's explicit go-ahead, preview with `--dry-run` first (`.agents/rules/hermes-safety.md`)
- `revert` restores weights only, not the Hermes config
- `update --apply` and `remove` back up each `config.yaml` under `<data>/backups/` (`config.yaml.roster.bak-<UTC ts>` for the root, `profiles/<profile>/…` otherwise), pruned to `--backup-keep`/`--backup-max-age` (or `ROSTER_BACKUP_KEEP`/`ROSTER_BACKUP_MAX_AGE`, default 10/no age limit); `hermes roster backups` lists them and `hermes roster restore` restores one with a pre-restore backup.

## Keep the data fresh

- The LLM Stats scores (`<data>/llmstats.json`) are local and unversioned: the autopilot refreshes them on its own interval (`--scores-every`, 24 h by default), the footer button forces one
- The refresh mirrors the API's own model list: every model LLM Stats knows is read (the provider catalogs are not needed there), and one read every 7 days (`--max-age 7`) keeps it well inside the plan's 250 calls a day. So a daily pass holds the complete extract, and the local `refresh` only has to match it against the catalogs. Run `refresh-scores --all` by hand only to force a full pass.
- Prices and catalogs (`<data>/data-<provider>.json`, not versioned) are rebuilt on the machine by `hermes roster refresh`
- After installing the repo, suggest once to enable the autopilot in the page (Auto button: period 15 minutes to 24 hours), do not enable it unasked
- **Scheduling is the app's job**: an installation enables the autopilot — the page's Auto button, or `hermes roster autopilot --minutes 60 --profiles default` — which rebuilds the data and rewrites the plan at each pass. It runs in the Hermes gateway (settings and last result in `<data>/autopilot.json`), with or without a page open: do not create a cron job, a systemd timer or a scheduled task of the agent tool for the roster, offer the autopilot instead
- The optional `roster-serve.service` unit serves only the standalone page, never the autopilot. Do not enable `serve.enabled`, run `serve-service`, or start, stop, restart or remove the user's real unit unless explicitly asked; tests use fake system commands and a temporary `XDG_CONFIG_HOME`
- The autopilot refreshes the scores at most once per `scores_every` (24 h by default), never at the period of its passes: the pass reports the file's age and the refresh result
- Editing the autopilot state by hand to silence a test disables the user's schedule: test with a temporary `XDG_DATA_HOME` instead
- `cron` is not needed: the autopilot is the scheduler. A cron job only makes sense to force a full `refresh-scores --all` on a machine that never runs the gateway
- Manual path: `hermes roster refresh` (it never touches the Hermes config, safe unattended, exit 1 if a provider failed); `hermes plugins update roster` updates the plugin
- The Community plan forbids redistribution (`redistribution_allowed: false`, attribution required): the scores never leave the machine that fetched them

## Verify

```bash
uv run --with ruamel.yaml tests/test_cli.py
uv run tests/test_api.py
uv run tests/test_engine.py
uv run tests/test_service.py
uv run tests/test_plugin.py
uv run tests/test_ui_texts.py
node tests/uitest13.js
```

- All must pass before a commit
- Without `ruamel.yaml`, the direct-write tests of `test_cli.py` are skipped with a message
- The plugin's own files: `hermes plugins validate . --require-sdk`, with a temporary `HERMES_HOME`
- A change to `src/hermes_roster/roster.html` is followed by `python3 tests/screenshots.py` (Chromium, Chrome or Edge): the images in `docs/user/img/` are renders of the page, never edited by hand. Regenerating against the unchanged page reproduces the committed files byte for byte, so a diff under `docs/user/img/` means a screen the docs describe has moved
- Run it with a temporary `HERMES_HOME` and `XDG_DATA_HOME`: the recipe is in `docs/user/README.md`

## Rules

Details in `.agents/rules/`; each file has a `description` and, when it applies to some files only, a `paths` list of globs (no `paths`: always applies):

- `docs.md`: every change carries its documentation (which file for which change)
- `code.md`: style, comments, module boundaries, single sources of truth
- `hermes-safety.md`: what may touch a real Hermes install
- `page.md`: the web page, themes, text; `docs/project/design.md` is the authority for its tokens and components
- Backend, docs and page texts move together: a behaviour change updates every surface that describes it in the same commit; drift between code, `docs/user/`, `docs/project/` and `roster.html` is a bug (`.agents/rules/page.md`, `.agents/rules/docs.md`; `tests/test_ui_texts.py` guards dead paths and non-English UI text)
- Commits, branches, remotes and secrets are environment tooling, not project knowledge: they live outside this repository (agent notes, profile skills)

- Skills in `.agents/skills/<name>/SKILL.md`, read the file when the case comes up:
  - `verify`: before every commit
  - `refresh-data`: the scores or the catalogs are stale, missing or being refreshed