# Command line

```bash
uv run roster <command> [options]
```

Run from a clone of the repository: `uv run` creates the environment and installs `ruamel.yaml` on the first call. Plain Python works too: `python -m pip install ruamel.yaml`, then use `PYTHONPATH=src python -m hermes_roster.roster <command>` wherever this page says `uv run roster <command>`. Without `ruamel.yaml` everything runs, but writes into Hermes use one `hermes config set` per setting and the preview cannot show the current values (see `update`). File options have defaults, so short commands work: `--weights` defaults to `data/roster-weights.json` (written by the page) when it exists, otherwise the built-in default weights.

## select: compute and print

```bash
uv run roster select                    # JSON
uv run roster select --format hermes    # config.yaml-style snippet
```

Writes nothing.

| Option | Meaning |
|---|---|
| `--weights FILE` | Weights file. Default: `.roster/roster-weights.json` in the Hermes root (`--hermes-home`, else detected), `data/roster-weights.json` if none is found. |
| `--data FILE` | Data file (default: `data/data-<provider>.json`). |
| `--providers A,B,C` | Comma-separated list of `nous`, `openrouter`, `anthropic`, `openai`, `mistral`, `google`, `opencode`, `opencode-go`, or `all` (those whose data file exists). Default: the `providers` of the weights file, else the providers of the Hermes config that have a data file, else `nous`. |
| `--delta N` | Minimum gap between aliases (overrides the file). |
| `--axis NAME=VALUE` | Sets one weight for this run, on top of the file's weights (`reasoning`, `preference`, `coding`, `agents`, `vision`, `longctx`, `domains`, `economy`). Repeatable, writes nothing. |
| `--format` | `json` or `hermes`. |

## update: save, and optionally write to Hermes

```bash
uv run roster update                                        # writes live.json only
uv run roster update --apply --dry-run --profile default    # preview
uv run roster update --apply --profile default --profile ada
uv run roster update --apply --all                          # every detected profile
```

Two levels:

- **live** (default): writes `live.json` (weights and selection). Does not touch Hermes.
- **permanent** (`--apply`): also writes into Hermes, only if the `hermes` CLI is found. Each `config.yaml` is backed up first. `--dry-run` prints the changes without writing.

| Option | Meaning |
|---|---|
| `--apply` | Write to Hermes. |
| `--dry-run` | With `--apply`: print only. |
| `--profile NAME` | Target profile, repeatable (default: `default`). |
| `--all` | All detected profiles. |
| `--axis NAME=VALUE` | Sets one weight for this run only, for the targeted profiles: `--apply --profile ada --axis economy=0.3`. Repeatable, writes no weights file. |
| `--live-file FILE` | Where to write the live file. |
| `--hermes PATH` | The `hermes` executable. Otherwise `HERMES_BIN`, `PATH`, then `<HERMES_HOME>/bin`. |
| `--hermes-home DIR` | Hermes root. Otherwise `HERMES_HOME`, `%LOCALAPPDATA%\hermes`, `~/.hermes`. |

Also accepts `--weights`, `--data`, `--providers`, `--delta` as in `select`.

How it is written: the current values are read from each `config.yaml`, and only the settings that differ are written; a profile with no difference is neither backed up nor touched. With `ruamel.yaml` installed, each profile's `config.yaml` is edited in place (comments and order kept), atomically, and checked by reading it back; profiles are written in parallel. Without it, or when a setting cannot be written that way, Roster falls back to one `hermes config set` per setting (about a second each) and every setting counts as changed, since the current values cannot be read.

What gets written, per profile:

- `model_aliases.<alias>.model` and `.provider`
- `auxiliary.<slot>.model`, `.provider` and `.fallback_chain` (the same model at the other enabled providers when they ask the very same prices, then one fallback model from another vendor, with its provider; free incumbent: paid fallback, paid incumbent: free fallback when one is eligible)

A removed alias is not deleted from Hermes by `update`; use `remove`. A profile Hermes Roster has no weights for starts from the default profile's weights.

## revert: undo weight changes

```bash
uv run roster revert                              # everything
uv run roster revert --profile ada --slot vision  # only these
```

Every write to Hermes (`update --apply`, or **Write to Hermes** in the page) records the weights it used in `roster-weights.saved.json`, next to the weights file. `revert` puts the weights back to those values in the weights file: all profiles and slots when no option is given, otherwise only the given profiles (`--profile`, repeatable) and auxiliary slots (`--slot`, repeatable). An entity that was not customized at that time returns to its default. Only weights are touched, not aliases or slots lists. Exit code 3 if nothing was ever written. In the page: **Revert to saved** in the Weights section, for the selected entity.

## remove: delete an alias or a slot from Hermes

```bash
uv run roster remove alias tiny --all
uv run roster remove aux monitor --profile ada
```

Deletes `model_aliases.<name>` (`alias`) or `auxiliary.<name>` (`aux`) from the `config.yaml` of the given profiles (`--profile`, repeatable, default: `default`; `--all`: every detected profile), each backed up first. Needs `ruamel.yaml` (exit code 6 otherwise). Exit code 1 when nothing was found to remove. The page calls the same code when you delete an alias or slot and confirm.

## profiles: detect Hermes profiles

```bash
uv run roster profiles --out hermes-profiles.json
```

Reads `<Hermes root>/profiles/*` and the default profile. Description = `description:` in `profile.yaml`, else the first paragraph of `SOUL.md`. Import the file in the page (**Import**) to make its profile list Hermes's.

## refresh-scores: rewrite the LLM Stats scores file from the API

```bash
uv run roster refresh-scores [--scores data/llmstats.json] [--max-age DAYS | --all] [--no-fetch]
uv run roster refresh
```

- Needs a free key from [llm-stats.com/developer](https://llm-stats.com/developer) in `LLMSTATS_API_KEY`: put it in roster's `.env` file — at the root of a clone, inside the data folder (`$ROSTER_DATA`, else `~/.local/share/hermes-roster/`) when installed (`LLMSTATS_API_KEY=...`, not versioned; a variable already in the environment wins). The same file can hold `NOUS_API_KEY` and `OPENROUTER_API_KEY`.
- Reads, for every model of the API's own list (`/v1/models`, about 3 pages) and for the top 50 of the general ranking, its `conservative_rating` (the score the site shows) in every category: one call to `/v1/models/{id}/history?kind=ranking` per model. The file therefore mirrors LLM Stats and holds every rated model, whether or not a provider catalog mentions it; the models read without a general rating are kept in `unrated` with their read date. A column the API gives no value for keeps the old value of the same model.
- Coverage is bounded by the plan: `--max-age DAYS` (default 3) reads again only the models older than that, never-read models first, then the oldest (`seen` per entry), and the calls left today cap the run; `--all` reads every model whatever its age (`--max-age 0`), still capped by the quota. A catalog larger than the daily quota is therefore covered over a few runs instead of the oldest models being skipped forever; the log ends with how many models are left for a later run.
- Cost: up to one call per model LLM Stats lists (about 440 on 2026-12-17) spread over `--max-age` days, against 250 a day on the Community plan; the command stops before starting when the remaining quota cannot cover the fixed calls, and spaces the calls (45 a minute, the plan allows bursts of 50).
- Nothing is distributed with the code: no scores file ships in the repository or in the package. `--fetch` reads the last generation published by a refresh workflow instead of the API when an installation uploads its scores as run artifacts (this repository runs no workflow, so it is off by default); the remote is the GitHub `origin` of the data folder, the token comes from `GITHUB_TOKEN` / `GH_TOKEN`, else `gh auth token`, else the `GITHUB_TOKEN` line of `~/.hermes/.env`. The step reports what it took or why it kept the local file (no remote, no successful run, no artifact, local file newer, network error).
- The file is local and unversioned. A fresh clone has none: `refresh-scores` builds it from the API with the key the user provides (the Community plan grants 250 calls a day and forbids redistribution; attribution is required and the page carries it), or `--scores FILE` reads any file in the same format, from whatever source.

- Exit code 1 on a missing key or an API error (the message never contains the key).

## refresh: rebuild the model data

```bash
uv run roster refresh                      # every provider
uv run roster refresh --providers openrouter
```

Rebuilds `data/data-<provider>.json` from the provider catalog and the LLM Stats scores file, and stamps the date shown by the page. Nothing under `data/` is versioned except `weights.example.json`: run `refresh` once after cloning — when the scores file is missing it downloads the last workflow artifact first (every other command says so when a data file is missing).

- `--providers A,B,C` limits the refresh to the given providers. Without it, the providers found in the Hermes config are refreshed (every `provider:` value of `config.yaml` in the Hermes root and its profiles that matches a known provider; `--hermes-home DIR` to choose the root), else all known providers. One failure does not stop the others (exit code 1 if any failed).
- `--scores FILE`: the LLM Stats scores file (13 columns, see [method.md](method.md)); default `data/llmstats.json` (the older `name|score|reasoning|...` text file is read too). Exit code 3 when it does not exist.
- `--catalog-file FILE` and `--out FILE`: use an already downloaded catalog / choose the output. They require a single provider in `--providers`.
- Catalogs: Nous and OpenRouter. Keys, if needed, come from `NOUS_API_KEY` / `OPENROUTER_API_KEY`. OpenRouter's catalog can also be read without a key.

`refresh` does not rewrite your Hermes config. To go from new data to Hermes:

```bash
uv run roster refresh
uv run roster update --apply --all --dry-run   # check
uv run roster update --apply --all
```

## serve and stop: the web page

```bash
uv run roster serve [--port 8765] [--weights FILE] [--hermes-home DIR] [--background] [--host HOST] [--lan]
uv run roster stop
```

![The web page: profile incumbents and the docked weights panel](img/dashboard.png)

- `--background` starts the server detached and returns at once. Output goes to `data/serve.log`; the pid and port to `data/serve.json`. If one is already running, nothing new starts.
- `stop` stops that server. It first checks that the recorded port still answers; if not, the pid file is stale and is just removed, so an unrelated process is never killed.

- By default the page and its JSON API listen on `127.0.0.1` only (one thread per request; `Host`, and `Origin` when present, must be `127.0.0.1:<port>` or `localhost:<port>`, else 403; POST needs `application/json`).
- `--host HOST` binds that interface instead, with the same loopback-only `Host`/`Origin` check — a browser reaching it by IP still gets 403 unless it sends a loopback `Host`. `--lan` binds `0.0.0.0` and drops the check entirely: the server is **unauthenticated** (anyone who can reach the port can use the page, which writes the Hermes configs), so the bind is the exposure control — use it only on a network you trust. Detection stops at the first home with a `config.yaml`, and a profile directory has one, so pin the root when `HERMES_HOME` points at a profile:

```bash
uv run roster serve --lan --hermes-home ~/.hermes --background
```

- All computation happens in Python; the page sends its state and displays the result.
- Routes: `GET /api/state` (providers, detected Hermes profiles and slots, saved weights, the app `version` (release tag, or commit sha when running from the clone), the weight `presets`, defaults, the cost constants `cost_floor` and `cost_ceil` of the price formula, `refreshing` while a refresh runs and `scores_key` — whether an LLM Stats key is available, which the page uses to show its onboarding pointer), `GET /api/snapshot`, `POST /api/bundle`, `POST /api/config` (validate a weights file), `POST /api/save` (write the weights file), `POST /api/apply` (preview or write to Hermes), `GET /api/job/<id>` (progress of a write), `POST /api/remove` (remove an alias or slot from the Hermes configs), `POST /api/refresh-scores` (the `refresh-scores` command — which first reads the last workflow artifact — then a rebuild of every provider that has a data file; the small ↻ next to the LLM Stats credit in the page footer; needs the key in `.env`), `POST /api/refresh` (download and rebuild the data of the given `providers`; used when a provider without data is ticked in the page, needs `data/llmstats.json`), `POST /api/scores-key` (stores the LLM Stats key the page submits — `{"key": "..."}` — in the `.env` file at the repository root, mode 600, replacing the line that sets it; the value is never echoed back, and the running process uses it at once). The bundle carries `models` (the scored offers, what the selection ranks) and `unscored` (the provider entries LLM Stats does not rate: name, publisher, input and output price, capabilities — shown in the page's model table, never candidates).
- Only an explicit `"dry_run": false` writes; anything else is a preview.
- `POST /api/autopilot` sets the autopilot (`enabled`, `minutes` from 15 to 1440, `profiles` to write); `GET /api/state` returns it under `autopilot`, with the last pass and its result.

## Autopilot: a daemon of its own

```bash
uv run roster autopilot [--background] [--every SECONDS] [--minutes N] [--profiles a,b] [--weights FILE]
uv run roster autopilot --install      # a systemd user unit, for a machine without `serve`
uv run roster autopilot --uninstall
uv run roster autopilot --status
uv run roster autopilot --stop
```

`--install` is the answer for a headless machine: it writes `~/.config/systemd/user/roster-autopilot.service` (Restart=always, `WantedBy=default.target`), enables it, starts it, and enables linger so the unit comes back at boot without a login. The daemon then lives on its own — no `serve`, no cron — and `--stop`, the page, and `serve`'s startup check all go through systemd when the unit is installed. `--uninstall` removes it.

The page's **Auto** button enables an autopilot pass every 15 minutes to 24 hours, but the mode does not need the page and does not need `serve`: it is a separate process, started by the button or by the command above, with its own pid in `autopilot.json` next to the weights file (the state: `enabled`, `minutes`, `profiles`, last pass, next pass, pid). The page only reads that state and asks for a start or a stop through `POST /api/autopilot`; nothing runs inside `serve`.

Applying the settings — the page's Apply, or `autopilot` on the command line — restarts the schedule: the last run is cleared, so the pass starts within a few seconds and the next one comes a period later. A profile name Hermes does not know is refused at apply time rather than failing in the pass.

A pass does four things:

- refreshes the scores file when its own interval elapsed (`--scores-every`, 24 hours by default, 0 never): incremental, `--max-age 7`, so a daily pass reads only the models older than a week and stays far inside the 250 daily calls. Without a key the step is skipped and the pass says so;
- rebuilds the data of the plan's providers from the local `data/llmstats.json` (the `refresh` command);
- records the pass (`last_run`, `last_result`), which `--status` and the page display.

- records the pass (`last_run`, `last_result`, `last_scores`), which `--status` and the page display.

The scores refresh runs on its own clock, never at the period of the passes: a pass every 15 minutes would burn the daily quota within the hour. The footer's *Refresh scores* button forces one at any time.

`serve` reconciles the mode at startup: when `autopilot.json` says enabled and no daemon is alive, it starts one — so the setting survives a restart of the server or of the machine, whatever launched it. The daemon itself is detached (`start_new_session`): stopping `serve` does not stop it.

An installation does not need a cron job, a systemd timer or an agent-scheduled task for the roster: enable the autopilot instead, with the period wanted. `cron` is only for the scores file, if the workflow is not used.

## Weights file

```json
{ "version": 2, "delta": 3.5, "providers": ["nous", "openrouter"],
  "aliases": { "free": {}, "small": {"floor": 25} },
  "profiles": { "default": {"weights": [0.2, 0.3, 0, 0.1, 0, 0, 0, 0.4]} },
  "aux": { "vision": {"weights": [0, 0.3, 0, 0, 0.3, 0, 0, 0.4], "sat": 48} } }
```

**Create one.** Three ways, all equivalent:

- the page: *Save* writes it at the default path (`<hermes root>/.roster/roster-weights.json`, else `data/roster-weights.json`), the same file `serve` reads and writes;
- a copy of the shipped example: `cp data/weights.example.json my-weights.json`, then `--weights my-weights.json`;
- by hand: the JSON above is the whole format. It is read as follows — `--weights FILE` when given, else `.roster/roster-weights.json` in the Hermes root when it exists, else `data/roster-weights.json`; when none exists the run uses built-in weights (version 1) and nothing is written.

**Without any file.** `--axis NAME=VALUE` sets one weight for a single run, on top of the file's weights (or of the profile's calibrated weights when the file has none), and writes nothing. Repeatable; the other weights keep their value:

```bash
uv run roster select --axis coding=1 --axis economy=0        # the best coder, whatever the price
uv run roster select --axis economy=1 --axis reasoning=0     # the cheapest, on every alias
uv run roster update --apply --profile ada --axis longctx=0.8
```

The names are `reasoning`, `preference`, `coding`, `agents`, `vision`, `longctx`, `domains`, `economy`. Without `--profile`, the override applies to every profile of the run.

`data/weights.example.json` is a minimal file that works as it is; the schema above is the whole format, and the page's *Save* produces the same shape.

- `weights`: eight independent numbers in 0..1 (economy at most 0.95), in this order: Reasoning, Preference, Coding, Agents & tools, Vision, Long context, Domains, Economy. They are not renormalized: the seven quality weights keep their ratios inside `Q`, and economy sets `α = 1 − economy` on its own. Files written by older versions (weights summing to 1) load unchanged, since each value already lies in 0..1.
- `aliases`: default is `free` plus small 25, medium 40, deep 50, frontier 58 and `balanced` (floor 0, the profile's own weights: the best model of the whole catalog for that profile, outside the minimum gap). Add or remove freely (`{"free": {}, "tiny": {"floor": 30}}`). A floor above 0 makes a band of the minimum gap; a floor of 0 makes an open alias — the best model of the whole catalog, outside the gap — and it can carry its own weights: `{"value": {"floor": 0, "weights": [0,0,0,0,0,0,0,1]}}` is the cheapest model, `{"maxdom": {"floor": 0, "weights": [0,0,0,0,0,0,1,0]}}` the best on domains (one number per axis: reasoning, preference, coding, agents, vision, long context, domains, economy; each axis independent 0–1, never renormalised — see [method](method.md#quality-seven-axes)).
- Alias bounds, applied before the score: `sat` (a quality cap: beyond it, quality stops counting and the cheaper model wins, like an auxiliary slot), `min_cost` and `max_cost` (effective cost in $ per million tokens: a hard filter, 0..60, above the ceiling it is the same as no bound). `{"budget": {"floor": 0, "max_cost": 2}}` never pays more than 2 $/M; `{"capped": {"floor": 0, "sat": 54}}` stops rewarding quality past 54.
- `aux`: the slots to manage; one key = one `auxiliary.<key>` entry (`^[a-z][a-z0-9_]{0,63}$`). Missing: a default list of 18 slots. `{}`: none. An unknown slot gets generic weights, floor 25, sufficient quality 40, input share 0.75.
- `sat`: the quality beyond which a better model gains nothing for that slot.
- `providers`: candidates (old `"provider"` still read). Missing entries use defaults.
- Version 1 files (four weights) are still read.

## Several providers

Enabled providers compete together. The same model offered by two providers: the cheaper wins (cost tolerance 1.25). Each incumbent and fallback carries its provider into `model_aliases` and `auxiliary`. Enable only providers whose key Hermes has.

## Adding a provider

Each provider is an adapter in `src/hermes_roster/providers.py` (interface: `Provider`):

- Attributes: `name` (the `--providers` value and the `data-<name>.json` file), `hermes` (provider name in Hermes configs), `key_env` (`None` when no key is needed), `label` and `source` (shown in the page), `platform` (the site linked in the page footer), `url` (the catalog endpoint), optional `list_prices` (promotional prices).
- Providers read from [models.dev](https://models.dev/api.json) (Anthropic, OpenAI, Mistral, Google, OpenCode Zen and Go) subclass `ModelsDev` and only set `name`, `hermes`, `label`, `source_id` (their key in that file) and `publisher`. No key; the file is downloaded once per `refresh`. Deprecated, non-text and unpriced models are skipped; a price of 0 is only trusted on `-free` ids. Mistral is written as `custom:mistral` for Hermes: it has no native Hermes provider, so a `custom_providers` entry named `mistral` is needed (not checked).
- `entries(raw)`: turns the raw catalog into dicts `id, name, pin, pout, free, tools, vision, ctx, skip`, prices in $ per million tokens; `skip` is the reason a model is left out, or `None`.
- `fetch(key, timeout)`: default is a GET of `url` with an optional bearer key; override it for another protocol.
- Catalogs shaped like OpenAI-style `/v1/models` subclass `OpenAIStyle` and only set the attributes.
- Register the instance in `PROVIDERS`; the CLI, `refresh` and the page pick it up with no other change.
- Source order: prefer the provider's own catalog (a direct adapter, like Nous and OpenRouter) and use models.dev only when the provider has no catalog of its own, or as a fallback. models.dev is community-maintained, so it can lag or differ from the provider's own prices.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | OK |
| 1 | `refresh`: at least one provider failed |
| 2 | Invalid option combination |
| 3 | Hermes CLI or profiles not found |
| 4 | A profile's `config.yaml` was not found during `--apply`; nothing was written |
| 5 | A `hermes config set` call failed during `--apply` (fallback path) |
| 6 | `remove` needs `ruamel.yaml` |
