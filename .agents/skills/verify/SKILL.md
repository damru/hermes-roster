---
name: verify
description: Run every check of Hermes Roster (CLI, API, engine, page) before a commit and report which fail.
---

# Verify

- Run from the repo root:
  - `python tests/test_cli.py`
  - `python tests/test_api.py`
  - `python tests/test_engine.py`
  - `node tests/uitest13.js`
- Each Python test ends with `ok ...` lines; `uitest13.js` must print no `ERR`
- A "skipped: direct write tests" line means `ruamel.yaml` is missing: `python -m pip install -r requirements.txt`, then rerun
- Report each failing check with its first traceback line
- Never run these against a real Hermes: they use temporary files
