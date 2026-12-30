---
description: Python style, module boundaries and single sources of truth
paths: "__init__.py,dashboard/**/*.py,src/**/*.py,tests/**/*.py"
---

# Code

- Python standard library first; `ruamel.yaml` is the only other package, provided by Hermes: never declare a dependency (no `pyproject.toml`), Hermes would rebuild its environment to enable the plugin
- No comment inside a function or block; docstrings only, on modules, classes and functions
- Update a docstring in the same change as the behaviour it describes
- Delete dead code, never comment it out
- Keep the module boundaries of `AGENTS.md`: `api.py`, `app.py` and `engine.py` never import `roster.py`; nothing under `src/` imports `hermes_sdk`
- Code that runs inside Hermes never changes `os.environ` nor redirects `sys.stdout`: both belong to the whole process
- One source per constant: the cost floor and ceiling live in `engine.py` (`COST_FLOOR`, `COST_CEIL`) and reach the page through `GET /api/state`; never copy them
- Effective cost has one formula: `Engine.ceff`; the catalog reuses it
- Nothing under `data/` is committed except `weights.example.json`: `llmstats.json` is local and unversioned (never committed, never shipped: LLM Stats forbids redistribution) and `data-<provider>.json` comes from `hermes roster refresh`, never edited by hand
- Tests never read `data/`: they build their data from `tests/fixtures/` with `tests/support.py`
- Profile and slot calibrations (`PROFILE_SPECS`, `AUX_SPECS`) live in `engine.py`, not in the data files
- A new route, option or exit code is documented in `docs/user/cli.md` in the same change
- A change to the scoring maths is documented in `docs/user/method.md` and in the Method section of the page
