# Hermes Roster

- Picks the best model per Hermes profile, alias and auxiliary slot: quality (LLM Stats scores) against price (Nous and OpenRouter catalogs)
- Python 3 standard library, plus `ruamel.yaml` (see `requirements.txt`) to write into Hermes quickly
- One engine, two front ends: the CLI (`src/roster.py`) and the web app (`src/server.py` + `src/roster.html`)

## Layout

- `src/engine.py`: selection maths, no I/O
- `src/catalog.py`: builds `data/data*.json` from a provider catalog and `data/llmstats.txt`
- `src/store.py`: data files, weights file, saved snapshot
- `src/hermes.py`: everything that touches a Hermes install (detect, read, write `config.yaml`)
- `src/roster.py`: the CLI, the entry point
- `src/server.py`: HTTP API, never imports the CLI
- `src/roster.html`: the whole page, one file, no build step
- `docs/`: `cli.md`, `method.md`; `tests/`: see Verify

## Verify

```bash
python tests/test_cli.py
python tests/test_api.py
python tests/test_engine.py
node tests/uitest13.js
```

- All four must pass before a commit
- Without `ruamel.yaml`, the direct-write tests are skipped with a message: install it to run them

## Rules

Details in `.agents/rules/`; each file has a `description` and, when it applies to some files only, a `paths` list of globs (no `paths`: always applies):

- `code.md`: style, comments, module boundaries, single sources of truth
- `hermes-safety.md`: what may touch a real Hermes install
- `page.md`: the web page, themes, text
- `git.md`: commits and pushing

Skills in `.agents/skills/`: `verify`, `refresh-data`.
