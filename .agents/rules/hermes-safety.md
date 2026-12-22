---
description: What may touch a real Hermes install, and how tests must avoid it
paths: "src/hermes_roster/hermes.py,src/hermes_roster/roster.py,tests/**/*.py"
---

# Hermes safety

- Tests and experiments never write to the real Hermes install (`%LOCALAPPDATA%\hermes`, `~/.hermes`)
- Tests use temporary copies and patch `hermes.hermes_root`, as `tests/test_cli.py` does
- Never read `auth.json`, `.env` or API keys; redact key and token lines when showing a `config.yaml`
- Never ask for or type a provider key
- Every write to a `config.yaml` is preceded by a backup (`config.yaml.roster.bak-<timestamp>`)
- Writing is direct with `ruamel.yaml`; the fallback is `hermes config set`, one call per setting
- Only settings that differ from the current values are written
- Do not start the server for the user: they run `roster serve`
