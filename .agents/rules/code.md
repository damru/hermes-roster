---
description: Python style, module boundaries and single sources of truth
paths: "src/**/*.py,tests/**/*.py"
---

# Code

- Python standard library first; `ruamel.yaml` is the only dependency, declared once in `pyproject.toml`
- No comment inside a function or block; docstrings only, on modules, classes and functions
- Update a docstring in the same change as the behaviour it describes
- Delete dead code, never comment it out
- Keep the module boundaries of `AGENTS.md`: `server.py` and `engine.py` never import `roster.py`
- One source per constant: the cost floor and ceiling live in `engine.py` (`COST_FLOOR`, `COST_CEIL`) and reach the page through `GET /api/state`; never copy them
- Effective cost has one formula: `Engine.ceff`; the catalog reuses it
- Nothing under `data/` is committed except `weights.example.json` and `llmstats.json` (rewritten by `roster refresh-scores`, by hand or by the daily workflow); `data-<provider>.json` (one per provider, same pattern for every new provider) comes from `roster refresh`, never edited by hand
- Tests never read `data/`: they build their data from `tests/fixtures/` with `tests/support.py`
- Profile and slot calibrations (`PROFILE_SPECS`, `AUX_SPECS`) live in `engine.py`, not in the data files
- A new route, option or exit code is documented in `docs/cli.md` in the same change
- A change to the scoring maths is documented in `docs/method.md` and in the Method section of the page
