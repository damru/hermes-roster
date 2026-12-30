# Architecture

How the app is put together: modules and their boundaries, the data pipeline, the write path into Hermes, the autopilot process, the local API. What the numbers mean is in [Method](../user/method.md); how the interface behaves is in [design.md](design.md).

## Modules

| Module | Job | Never does |
|---|---|---|
| `src/hermes_roster/engine.py` | the selection maths: bands, the minimum gap, open rules, auxiliary slots, `λ`, the presets, the staff-key validation — no I/O | read a file |
| `src/hermes_roster/providers.py` | one adapter per provider, a common interface; fetches a catalog and normalises its entries | decide the selection |
| `src/hermes_roster/llmstats.py` | the LLM Stats API client, which rewrites the scores file | know about profiles |
| `src/hermes_roster/catalog.py` | builds `<data>/data-<provider>.json` from the adapters' entries and the scores file | call the network |
| `src/hermes_roster/store.py` | data files, weights file, the saved snapshot, `.env` | compute |
| `src/hermes_roster/hermes.py` | everything that touches a Hermes install: detect the root, read and write `config.yaml` | know what a weight is |
| `src/hermes_roster/roster.py` | the CLI, the entry point; binds the engine, the store and the writer | be imported by the others |
| `src/hermes_roster/autopilot.py` | the pass and its loop, with the work injected (`refresh`, `select`, `apply`) | import the CLI, serve HTTP |
| `src/hermes_roster/server.py` | the HTTP API | import `roster.py`, hold engine logic |
| `src/hermes_roster/roster.html` | the whole page, one file, no build step | compute a selection |

Two boundaries carry weight, and both are tested: `server.py` and `engine.py` never import `roster.py`, and the page never re-implements the engine — it posts its state to `/api/bundle` and displays the result.

## The data pipeline

```
provider catalogs  ──┐
LLM Stats API      ──┴─→ <data>/llmstats.json ──→ catalog.build ──→ <data>/data-<provider>.json ──→ engine
                          (scores, local)                          (offers, prices, dates)
```

1. **`refresh-scores`** (`llmstats.py`) reads the LLM Stats API and rewrites `<data>/llmstats.json`: per model, the `conservative_rating` of every category, the number of benchmarks behind each rating, the date of the read, plus the models read without a general rating. It spends one call per model, capped by the plan's daily quota, so the file fills over several runs; a model already read is skipped until `--max-age` days elapse.
2. **`refresh`** downloads the provider catalogs (`providers.py`) and rebuilds `<data>/data-<provider>.json` (`catalog.py`): the scored offers with their prices and capabilities, the build date, the counted funnel, and `unrated` — the entries the catalog serves that the scores file does not rate.
3. **The engine** reads only `data*.json`. A page reload after a rebuild is enough; nothing recomputes inside the browser.

The checkout's `data/` only ships `weights.example.json`; at runtime everything lives in `<data>` and is generated ([the data folder](#the-data-folder)). The scores file cannot be redistributed ([prd.md](prd.md)), and the built files are derived data.

## The data folder

Every roster file lives in one folder: `$XDG_DATA_HOME/hermes-roster`, else `~/.local/share/hermes-roster` (see [cli.md](user/cli.md#where-the-files-live)). The weights, saved snapshot, autopilot state, catalogs, scores, live file, `.env` and logs are all there; backups are `<data>/backups/...`. The first run copies the old `<hermes root>/.roster/` weights family and a clone's `data/`/`.env` into it when missing or older; the old files are left in place.

## The write path into Hermes

`update --apply`, the page's **Write to Hermes** and the autopilot all go through the same function in `hermes.py`:

1. read the current values from each profile's `config.yaml`;
2. keep only the settings that differ, and skip a profile with no difference;
3. edit the file in place with `ruamel` round-trip (comments and key order preserved), write a temporary file, `os.replace` it;
4. re-parse the file and compare every value it was supposed to hold;
5. back the original up under `<data>/backups/` (`config.yaml.roster.bak-<UTC ts>`, or `profiles/<profile>/…`) before the replace, pruned to the retention policy (`--backup-keep` / `--backup-max-age`, else `ROSTER_BACKUP_KEEP` / `ROSTER_BACKUP_MAX_AGE`).

When a path cannot be written that way — it crosses a non-mapping, or `ruamel.yaml` is absent — the setting falls back to one `hermes config set` per key. The fallback is slow (about a second per setting) and counts every setting as changed, so the log always says *why* it fell back; read that line before optimising anything.

Settings written, per profile: `model_aliases.<alias>.model` and `.provider`; `auxiliary.<slot>.model`, `.provider` and `.fallback_chain`; `<key>.model` and `.provider` at the root of `config.yaml`, one pair per staff mother key of the weights file's `staff` section — the model elected for that key's weights, like an auxiliary slot; the key `model` alone writes `model.default` instead, the default model of every new session; the key `cron` writes the top-level `cron.model` and `cron.model_provider` instead, the model of every unpinned scheduled job.

## The autopilot

The autopilot is its own process, never a thread of `serve`: it has to run headless, with no page and no listener.

- `autopilot.py` holds the state (enabled, period, profiles, last pass, next pass, pid), one pass, and the loop, with the work injected. `cmd_autopilot` binds the real work; `serve` only reads the state and asks for a start or a stop.
- One pass: refresh the scores when their own interval elapsed, rebuild the data of the plan's providers from the local scores file, recompute the plan, write to Hermes what changed, record the result. The write is skipped when the selection did not change.
- `serve` reconciles at startup: state enabled and no living pid means a daemon is started. The daemon is detached, so stopping `serve` does not stop it.
- On a machine with no `serve`, `--install` registers a user systemd unit with `Restart=always` and enables linger, so the mode survives a reboot without a login.

State file, pid handling and the containment of a stray enable: `.agents/skills/` and the agent notes cover the operational side; the code path is `src/hermes_roster/autopilot.py`.

## The local API

The page is served by `server.py` and talks to these endpoints. Every call is local; nothing leaves the machine except the catalog and score downloads.

| Route | Payload | Used for |
|---|---|---|
| `GET /api/state` | providers, detected Hermes profiles and slots, saved weights, `version` (release tag, or commit sha from a clone), `presets`, defaults, `cost_floor` / `cost_ceil`, `refreshing`, `scores_key`, `autopilot` | page load, profile refresh |
| `GET /api/snapshot` | the last computed plan | cheap re-render |
| `POST /api/bundle` | the page's state → the selection, the models and the unscored entries | every recompute |
| `POST /api/config` | a weights file → validated or rejected | Import |
| `POST /api/save` | the weights file content | Save |
| `POST /api/apply` | `dry_run` plus the target profiles → preview or write | Write to Hermes |
| `GET /api/job/<id>` | progress of a write (done, total, result) | the dialog's counter |
| `POST /api/remove` | an alias, slot or staff key to delete from the configs | row removal |
| `POST /api/refresh` | providers → download and rebuild | *Refresh catalog* |
| `POST /api/refresh-scores` | — | *Refresh scores* (needs the key in `.env`) |
| `POST /api/scores-key` | `{"key": "..."}` → written to `.env`, mode 600, never echoed | the onboarding banner |
| `POST /api/autopilot` | `enabled`, `minutes` (15..1440), `profiles` | the Auto dialog |

Only an explicit `"dry_run": false` writes; anything else is a preview. The remove route answers `{ok, removed, out}`: with `all: true`, ok is true once the operation completed and removed counts the profiles where the key was deleted (0 when it was not in the configs); without it, ok means something was removed. The bundle carries `models` (the scored offers, what the selection ranks) and `unscored` (the catalog entries LLM Stats does not rate: name, publisher, prices, capabilities — shown in the model table, never candidates).

Two constraints on any new route: it takes the engine lock unless it is added to the long-running set (`/api/refresh`, `/api/refresh-scores`), which are serialised by a separate non-blocking lock and answer `409` while one runs; and it must never make one client wait for another, so the server stays threaded.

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

`AGENTS.md` holds the command list: five test files and the page harness (`tests/uitest13.js`), all green before a commit. Two of them protect this document's boundaries: `tests/test_packaging.py` (the package layout and the page shipped as package data) and `tests/test_ui_texts.py` (no dead paths, no non-English UI text, docs and page in agreement). The documentation screenshots are regenerated from the served page by `tests/screenshots.py` ([../user/README.md](../user/README.md#the-screenshots)).
