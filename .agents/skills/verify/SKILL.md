---
name: verify
description: Run every check of Hermes Roster (CLI, API, engine, page) before a commit and report which fail.
---

# Verify

- Run from the repo root:
  - every command of `AGENTS.md`, section Verify (independent of each other: run them in parallel)
- Each test ends with `ok ...` lines and exits 0
- A "skipped: direct write tests" line means `ruamel.yaml` is missing: run through `uv run tests/<file>.py` (it installs the dependency), or `python -m pip install ruamel.yaml`, then rerun
- Report each failing check with its first traceback line
- Never run these against a real Hermes: they use temporary files
