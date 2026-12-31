# Architecture

How the app is put together: modules and their boundaries, the data pipeline, the write path into Hermes, the autopilot, the page's API. What the numbers mean is in [Method](../user/method.md); how the interface behaves is in [design.md](design.md).

## Modules

| Module | Job | Never does |
|---|---|---|
| `plugin.yaml`, `__init__.py` | the Hermes plugin: declares the `hermes roster` commands from the argparse parser, starts the autopilot and serve-settings threads in the gateway | hold logic |
| `dashboard/plugin_api.py` | the tab's routes in Hermes: `GET /page`, `POST /call` | know a route of the API |
| `desktop/plugin.js` | the tab: the page in a sandboxed frame, and the messages it may send | display anything else |
| `src/hermes_roster/engine.py` | the selection maths: bands, the minimum gap, open rules, auxiliary slots, `λ`, the presets, the staff-key validation — no I/O | read a file |
| `src/hermes_roster/providers.py` | one adapter per provider, a common interface; fetches a catalog and normalises its entries | decide the selection |
| `src/hermes_roster/llmstats.py` | the LLM Stats API client, which rewrites the scores file | know about profiles |
| `src/hermes_roster/catalog.py` | builds `<data>/data-<provider>.json` from the adapters' entries and the scores file | know a provider's format |
| `src/hermes_roster/store.py` | data files, weights file, the saved snapshot, `.env` | compute |
| `src/hermes_roster/hermes.py` | everything that touches a Hermes install: detect the root, read and write `config.yaml` | know what a weight is |
| `src/hermes_roster/app.py` | the work the front ends share: refresh the data and the scores, select, apply, remove | print, parse options |
| `src/hermes_roster/roster.py` | the CLI | be imported by the others in `src/` |
| `src/hermes_roster/autopilot.py` | the settings, one pass, the thread and its lock, with the work injected (`app`) | import the CLI |
| `src/hermes_roster/web.py` | the page on a local port (`serve`): stands in for the tab, answers the same messages | listen beyond this machine without `--lan`, know a route of the API |
| `src/hermes_roster/service.py` | the optional systemd user unit, its reconciliation and its settings watcher | run the autopilot, add CLI options |
| `src/hermes_roster/api.py` | the page's API, without a transport | import `roster.py`, hold engine logic |
| `src/hermes_roster/roster.html` | the whole page, one file, no build step | compute a selection |

Two boundaries carry weight: `api.py`, `app.py` and `engine.py` never import `roster.py`, and the page never re-implements the engine — it posts its state to `/api/bundle` and displays the result.

## The data pipeline

```
LLM Stats API ──→ <data>/llmstats.json ──┐
                  (scores, local)        ├─→ catalog.build ──→ <data>/data-<provider>.json ──→ engine
provider catalogs ───────────────────────┘                     (offers, prices, dates)
```

1. **`refresh-scores`** (`llmstats.py`) reads the LLM Stats API and rewrites `<data>/llmstats.json`: per model, the `conservative_rating` of every category, the number of benchmarks behind each rating, the date of the read, plus the models read without a general rating. It spends one call per model, capped by the plan's daily quota, so the file fills over several runs; a model already read is skipped until `--max-age` days elapse.
2. **`refresh`** downloads the provider catalogs (`providers.py`) and rebuilds `<data>/data-<provider>.json` (`catalog.py`): the scored offers with their prices and capabilities, the build date, the counted funnel, and `unrated` — the entries the catalog serves that the scores file does not rate.
3. **The engine** reads only `data*.json`. A page reload after a rebuild is enough; nothing recomputes inside the browser.

The checkout's `data/` only ships `weights.example.json`; at runtime everything lives in `<data>` and is generated ([the data folder](#the-data-folder)). The scores file cannot be redistributed ([prd.md](prd.md)), and the built files are derived data.

## The data folder

Every roster file lives in one folder: `$XDG_DATA_HOME/hermes-roster`, else `~/.local/share/hermes-roster` (see [cli.md](../user/cli.md#where-the-files-live)). The weights, saved snapshot, autopilot state, catalogs, scores, live file and `.env` are all there; backups are `<data>/backups/...`. The first command copies the old `<hermes root>/.roster/` weights family and a clone's `data/`/`.env` into it when missing or older; the old files are left in place. The folder stays outside `HERMES_HOME` because one plan covers every profile.

## The write path into Hermes

`update --apply`, the page's **Write to Hermes** and the autopilot all go through the same function in `hermes.py`:

1. read the current values from each profile's `config.yaml`;
2. keep only the settings that differ, and skip a profile with no difference;
3. back the original up under `<data>/backups/` (`config.yaml.roster.bak-<UTC ts>`, or `profiles/<profile>/…`); pruned to the retention policy (`--backup-keep` / `--backup-max-age`, else `ROSTER_BACKUP_KEEP` / `ROSTER_BACKUP_MAX_AGE`);
4. edit the text with a `ruamel` round-trip (comments and key order preserved), re-parse it and compare every value it was supposed to hold;
5. write a temporary file and `os.replace` the original.

When a path cannot be written that way — it crosses a non-mapping, or `ruamel.yaml` is absent — the setting falls back to one `hermes config set` per key. The fallback is slow (about a second per setting) and counts every setting as changed, so the log always says *why* it fell back; read that line before optimising anything.

Settings written, per profile: `model_aliases.<alias>.model` and `.provider`; `auxiliary.<slot>.model`, `.provider` and `.fallback_chain`; `<key>.model` and `.provider` at the root of `config.yaml`, one pair per staff key (`model` and `cron` have their own target keys, see [cli.md](../user/cli.md#update)).

## The autopilot

The autopilot is a thread of the Hermes gateway (process roles `gateway` and `serve`): it runs with no page open, and Hermes already keeps the gateway alive.

- `autopilot.py` holds the settings (enabled, period, profiles), the last result, one pass, and the thread, with the work injected. The page and the CLI only edit `autopilot.json` (`configure`); the thread reads it every five seconds.
- One pass: refresh the scores when their own interval elapsed, rebuild the data of the plan's providers from the local scores file, recompute the plan, write to Hermes what changed, record the result. The write is skipped when the selection did not change, or when the mode was switched off meanwhile. A pass writes back its results only, over the settings as they are at its end.
- Hermes loads plugins once per profile and may run several gateways, so the thread runs passes only while it holds `autopilot.lock`, an operating-system file lock freed when its process dies. "Running", in the page and in `--status`, means that lock is held.
- Enabling the plugin never enables the mode.

## The standalone page service

`service.py` owns the optional `roster-serve.service` systemd user unit. Its only inputs are the nested `plugins.entries.roster.settings.serve` values `enabled`, `port` and `lan`; `serve` keeps its existing `--port` and `--lan` options. The gateway reads the settings on startup and every five seconds because Hermes does not emit one settings-changed event on every write path.

- `enabled: true` selects a Hermes binary by probing `hermes roster --help` for `serve-service`, writes the unit atomically, reloads systemd, enables lingering, enables the unit and starts it. A changed unit is restarted; an unchanged one is only started.
- The unit runs `hermes roster serve --port <port>` and adds `--lan` only when configured. It preserves `HERMES_HOME` and `XDG_DATA_HOME`, restarts on failure and is wanted by `default.target`.
- `enabled: false` stops, disables and removes the unit, then reloads systemd. Stopping the settings watcher during gateway cleanup does not remove an enabled unit.
- A failed reconciliation is logged and retried. `hermes roster serve-service` invokes the same reconciliation manually, without options.

## Inside Hermes

- **No Python dependency declared.** A `pyproject.toml` that installs something makes Hermes rebuild its whole environment when the plugin is enabled. `ruamel.yaml` is part of Hermes.
- **Plugin host.** Hermes runs plugin code in a separate process, without its provider keys, and cuts a request after 60 seconds: hence the jobs below, and keys read by `store.env` from the environment or roster's `.env`, never exported.
- **Commands.** `roster.parser()` is the only declaration of the options; `__init__.py` converts each action to a `CliArgument` and rebuilds the argument list for `roster.main`. Hermes strips `--profile` from any command line, so no option may carry that name.
- **Serve settings.** `plugin.yaml` declares dotted keys `serve.enabled`, `serve.port` and `serve.lan`, which Hermes stores nested under `plugins.entries.roster.settings.serve`. The plugin reader and the service consumer use that nested shape only.
- **The frame.** The page has an opaque origin: no storage, no network to Hermes, no popup, no clipboard. It posts `roster:call` (method, path, body), `roster:open` (an http or https link) and `roster:copy` to its parent; `plugin.js` answers those three only, to its own frame, with `roster:reply`.

## The page's API

`Api.handle(method, path, body)` returns a status and an object. The page reaches it through `POST /call` of the plugin; Hermes authenticates that route. `serve` offers the same `POST /call` on 127.0.0.1, without a sign-in: it checks the `Host` and `Origin` headers, takes JSON only and forbids framing. `--lan` binds 0.0.0.0 and accepts any `Host`; the other checks stay. Nothing leaves the machine except the catalog and score downloads.

| Route | Payload | Used for |
|---|---|---|
| `GET /api/state` | providers, detected Hermes profiles and slots, saved weights, `version` (the checkout's commit sha), `presets`, defaults, `constants` (`cost_floor`, `cost_ceil`), `refreshing`, `scores_key`, `autopilot` | page load, profile refresh |
| `GET /api/snapshot` | the weights of the last write to Hermes | *Revert to saved* |
| `POST /api/bundle` | the page's state → the selection, the models and the unscored entries | every recompute |
| `POST /api/config` | a weights file → validated or rejected | Import |
| `POST /api/save` | the weights file content | Save |
| `POST /api/apply` | `dry_run` plus the target profiles → preview, or the job that writes | Write to Hermes |
| `GET /api/job/<id>` | `status` (`running`, `done`, `failed`), `done`, `total`, then `result` or `error` | every job below |
| `POST /api/remove` | an alias, slot or staff key to delete from the configs | row removal |
| `POST /api/refresh` | providers → the job that downloads and rebuilds | *Refresh catalog* |
| `POST /api/refresh-scores` | → the job that reads the API and rebuilds | *Refresh scores* (needs the key in `.env`) |
| `POST /api/scores-key` | `{"key": "..."}` → written to `.env`, mode 600, never echoed | the onboarding banner |
| `POST /api/autopilot` | `enabled`, `minutes` (15..1440), `profiles` | the Auto dialog |

Only an explicit `"dry_run": false` writes; anything else is a preview. The remove route answers `{ok, removed, out}`: with `all: true`, ok is true once the operation completed and removed counts the profiles where the key was deleted (0 when it was not in the configs); without it, ok means something was removed. The bundle carries `models` (the scored offers, what the selection ranks) and `unscored` (the catalog entries LLM Stats does not rate: name, publisher, prices, capabilities — shown in the model table, never candidates).

Two constraints on any new route: it holds the engine lock, so it must answer at once; and work that can last (a download, a write to Hermes) goes through `start_job`, which answers `{"job": id}` and refuses a second job of the same kind with `409`.

## Adding a provider

Each provider is an adapter in `src/hermes_roster/providers.py` (interface: `Provider`):

- Attributes: `name` (the `--providers` value and the `data-<name>.json` file), `hermes` (the provider name in Hermes configs), `key_env` (`None` when no key is needed), `label` and `source` (shown in the page), `platform` (the site linked in the footer), `url` (the catalog endpoint), optional `list_prices` (promotional prices).
- Providers read from [models.dev](https://models.dev/api.json) (Anthropic, OpenAI, Mistral, Google, OpenCode Zen and Go) subclass `ModelsDev` and only set `name`, `hermes`, `label`, `source_id` (their key in that file) and `publisher`. No key; the file is downloaded once per `refresh`. Deprecated, non-text and unpriced models are skipped, and a price of 0 is only trusted on `-free` ids. Mistral is written as `custom:mistral` for Hermes: it has no native Hermes provider, so a `custom_providers` entry named `mistral` is needed (not checked).
- `entries(raw)` turns the raw catalog into dicts `id, name, pin, pout, free, tools, vision, ctx, skip`, prices in $ per million tokens; `skip` is the reason a model is left out, or `None`.
- `fetch(key, timeout)` defaults to a GET of `url` with an optional bearer key; override it for another protocol.
- Catalogs shaped like an OpenAI-style `/v1/models` subclass `OpenAIStyle` and only set the attributes.
- Register the instance in `PROVIDERS`: the CLI, `refresh` and the page pick it up with no other change.

Source order: prefer the provider's own catalog (a direct adapter, like Nous and OpenRouter) and use models.dev only when the provider has no catalog of its own, or as a fallback. models.dev is community-maintained, so it can lag or differ from the provider's own prices.

## Verifying a change

`AGENTS.md` holds the command list: the Python tests and the page harness (`tests/uitest13.js`), all green before a commit. Two of them protect this document's boundaries: `tests/test_plugin.py` (the plugin's three halves, its commands, the data folder) and `tests/test_ui_texts.py` (no dead paths, no non-English UI text, docs and page in agreement). The documentation screenshots are regenerated from the page by `tests/screenshots.py` ([../user/README.md](../user/README.md#the-screenshots)).
