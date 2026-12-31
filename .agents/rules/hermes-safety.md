---
description: What may touch a real Hermes install, and how tests must avoid it
paths: "src/hermes_roster/hermes.py,src/hermes_roster/roster.py,src/hermes_roster/service.py,tests/**/*.py"
---

# Hermes safety

- Tests and experiments never write to the real Hermes install (`%LOCALAPPDATA%\hermes`, `~/.hermes`)
- Tests use temporary copies and patch `hermes.hermes_root`, as `tests/test_cli.py` does
- Never read `auth.json`, `.env` or API keys; redact key and token lines when showing a `config.yaml`
- Never ask for or type a provider key
- Every write to a `config.yaml` is preceded by a backup (`config.yaml.roster.bak-<timestamp>`)
- Writing is direct with `ruamel.yaml`; the fallback is `hermes config set`, one call per setting
- Only settings that differ from the current values are written
- To try the plugin in a real Hermes, set `HERMES_HOME` and `XDG_DATA_HOME` to temporary folders and link the checkout as `$HERMES_HOME/plugins/roster`: the user's own gateway would connect their messaging accounts
- Do not run `serve` for the user unasked, enable the plugin, start or restart the gateway of the user unasked
- Service tests use a temporary `XDG_CONFIG_HOME` and fake `systemctl`/`loginctl`; never enable lingering or start, stop, restart, enable, disable or remove the user's real unit unasked
- Do not change `serve.enabled` or run `serve-service` against a real Hermes install unasked; setting it false must remove only `roster-serve.service`, never another unit
