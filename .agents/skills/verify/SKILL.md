---
name: verify
description: Run every check of Hermes Roster (CLI, API, engine, page) before a commit and report which fail.
---

# Verify

- Run from the repo root:
  - every command of `AGENTS.md`, section Verify (independent of each other: run them in parallel)
- When the plugin's own files changed (`plugin.yaml`, `__init__.py`, `dashboard/`, `desktop/`) and `hermes` is installed: `hermes plugins validate . --require-sdk`, with a temporary `HERMES_HOME`
- Each test ends with `ok ...` lines and exits 0
- A "skipped: direct write tests" line means `ruamel.yaml` is missing: run through `uv run --with ruamel.yaml tests/<file>.py`, or `python -m pip install ruamel.yaml`, then rerun
- Report each failing check with its first traceback line
- Never run these against a real Hermes: they use temporary files
