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
