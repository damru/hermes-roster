# Command line

`roster <command> [options]` — compute a plan, write it into Hermes, and keep the data fresh, without opening the page.

## Onboarding, command line only

1. **Install.** You need [uv](https://docs.astral.sh/uv/) and, to write into Hermes, the `hermes` CLI:

   ```bash
   git clone https://github.com/damru/hermes-roster && cd hermes-roster
   uv sync
   ```

   `uv` installs Python and the one dependency (`ruamel.yaml`) on the first run; every command below is then `uv run roster <command>`. With the wheel installed as a tool (`uv build && uv tool install dist/hermes_roster-*.whl`) it is `roster <command>`. Plain Python works too: install `ruamel.yaml`, then `PYTHONPATH=src python -m hermes_roster.roster <command>`.

2. **Get a key.** Create a free account on [llm-stats.com/developer](https://llm-stats.com/developer), copy the API key, and write it in roster's `.env` file, in the data folder ([where the files live](#where-the-files-live)):

   ```bash
   mkdir -p ~/.local/share/hermes-roster
   echo 'LLMSTATS_API_KEY=your-key' >> ~/.local/share/hermes-roster/.env
   ```

   Nothing ships with the code, so without a key nothing is rated and every table stays empty. An exported variable wins over the file.

3. **Fetch the scores, then build the data.**

   ```bash
   uv run roster refresh-scores   # LLM Stats API -> <data>/llmstats.json
   uv run roster refresh          # scores + catalogs -> <data>/data-<provider>.json
   ```

   `refresh-scores` spends one call per model, so the first run covers part of the catalog and prints how many models are left: repeat it the next day until it reports none. [Method](method.md#getting-the-scores-yourself) has the quota in detail.

4. **Read the plan, then write it.**

   ```bash
   uv run roster select --format hermes             # what it would put in config.yaml
   uv run roster update --apply --dry-run --all     # the changes, setting by setting
   uv run roster update --apply --all               # write; each config.yaml is backed up first
   ```

5. **Keep it fresh.** One command, no cron entry:

   ```bash
   uv run roster autopilot --install --minutes 360 --profiles default
   uv run roster autopilot --status
   ```

   At each period the daemon rebuilds the data from the local scores file and writes the saved plan; it refreshes the scores on their own daily clock. Prefer clicks? [The page](ui.md) does the same.

## Commands at a glance

| Command | What it does | Writes |
|---|---|---|
| `select` | computes the selection and prints it (JSON or Hermes format) | no plan |
| `update` | computes it and writes `live.json`; with `--apply`, also writes into Hermes | a file, or `config.yaml` |
| `revert` | puts the weights back to those of the last write to Hermes | the weights file |
| `remove` | deletes an alias, an auxiliary slot or a staff key from the Hermes configs | `config.yaml` |
| `backups` | lists the `config.yaml` backups | — |
| `restore` | puts a `config.yaml` back from a backup | `config.yaml` |
| `profiles` | lists the detected Hermes profiles and their description | the file given with `--out` |
| `refresh-scores` | rewrites the scores file from the LLM Stats API | `<data>/llmstats.json` |
| `refresh` | rebuilds the model data from the catalogs and the scores | `<data>/data-<provider>.json` |
| `serve` | serves the local page and its API | `<data>/serve.json`, `<data>/serve.log` |
| `stop` | stops the background server | — |
| `autopilot` | one daemon that rebuilds the data and writes the saved plan at each period | the state file, and Hermes |

Every file option has a default, so the short forms work. Commands that read or write a Hermes config (`update`, `revert`, `remove`, `backups`, `restore`, `profiles`, `refresh`, `serve`, `autopilot`) take `--hermes-home DIR`; `revert` also takes `--weights FILE`. Every command first copies the files of an older layout into the data folder, when there are some.

## Where the files live

One folder holds every roster file; `XDG_DATA_HOME` is the standard base and the only thing that moves it.

| Path | What |
|---|---|
| `<data>/roster-weights.json` | the plan, all profiles in one file |
| `<data>/roster-weights.saved.json` | the weights of the last write to Hermes, for `revert` |
| `<data>/autopilot.json` | autopilot state, next to the weights |
| `<data>/live.json` | last computed config + selection, not written to Hermes |
| `<data>/llmstats.json` | LLM Stats scores |
| `<data>/llmstats.json.bak` | the previous scores file (one file, overwritten) |
| `<data>/data-<provider>.json` | provider catalogs |
| `<data>/.env` | keys (`LLMSTATS_API_KEY`, …) |
| `<data>/autopilot.log`, `<data>/serve.json`, `<data>/serve.log` | daemon/log files |
| `<data>/backups/...` | `config.yaml` backups: `backups/config.yaml.roster.bak-<UTC ts>` for the root profile, `backups/profiles/<profile>/config.yaml.roster.bak-<UTC ts>` otherwise |

`<data>` is `$XDG_DATA_HOME/hermes-roster`, else `~/.local/share/hermes-roster`. `XDG_DATA_HOME` is the XDG base directory for user data (default `~/.local/share`); it is the only location knob. `--weights FILE`, `--live-file FILE`, `--scores FILE` and `--out FILE` override their file for the run.

On the first run after this change, the old files are copied into `<data>` when missing or older: the weights family from `<hermes root>/.roster/`, the runtime files from a clone's `data/`, and `<checkout>/.env`. The old files are left in place; restart the server/autopilot so they use `<data>`.

## select

```bash
uv run roster select                    # JSON
uv run roster select --format hermes    # config.yaml-style snippet
```

| Option | Meaning |
|---|---|
| `--weights FILE` | Weights file. Default: `<data>/roster-weights.json`. |
| `--data FILE` | Data file (default: `<data>/data-<provider>.json`). |
| `--providers A,B,C` | `nous`, `openrouter`, `anthropic`, `openai`, `mistral`, `google`, `opencode`, `opencode-go`, or `all` (those whose data file exists). Default: the providers of the weights file, else those of the Hermes config that have a data file, else `nous`. |
| `--free-only A,B,C` | Providers reduced to their free models in the analysis (their paid models are excluded). Overrides the file's `free_only`; default: none. |
| `--delta N` | Minimum quality gap between neighbouring aliases (overrides the file). |
| `--axis NAME=VALUE` | Sets one weight for this run, on top of the file's weights (`reasoning`, `preference`, `coding`, `agents`, `vision`, `longctx`, `domains`, `economy`). Repeatable, writes nothing. |
| `--set KEY` | Elects one staff key for this run, on top of the file's `staff` (see below). Repeatable, writes nothing. |
| `--format` | `json` or `hermes`. |

## update

```bash
uv run roster update                                        # writes live.json only
uv run roster update --apply --dry-run --profile default    # preview
uv run roster update --apply --profile default --profile work
uv run roster update --apply --all                          # every detected profile
```

Without `--apply` it only writes `live.json` (weights and selection) and never touches Hermes. With `--apply` it also writes into Hermes, if the `hermes` CLI is found; `--dry-run` prints the changes instead.

| Option | Meaning |
|---|---|
| `--apply` | Write to Hermes. |
| `--dry-run` | With `--apply`: print only. |
| `--profile NAME` | Target profile, repeatable (default: `default`). |
| `--all` | All detected profiles. |
| `--axis NAME=VALUE` | One weight for this run only, for the targeted profiles: `--apply --profile work --axis economy=0.3`. Repeatable, writes no weights file. |
| `--set KEY` | One staff key for this run only, written with the rest into the targeted profiles: `--set delegation`. Repeatable, writes no weights file. |
| `--live-file FILE` | Where to write the live file. |
| `--backup-keep N` | Backups kept per config file (0 = unlimited). Default: 10 or `ROSTER_BACKUP_KEEP`. |
| `--backup-max-age DAYS` | Delete backups older than DAYS days (0 = no limit). Default: 0 or `ROSTER_BACKUP_MAX_AGE`. |
| `--hermes PATH` | The `hermes` executable. Otherwise `HERMES_BIN`, `PATH`, then `<HERMES_HOME>/bin`. |
| `--hermes-home DIR` | Hermes root. Otherwise `HERMES_HOME`, `%LOCALAPPDATA%\hermes`, `~/.hermes`. |

Also accepts `--weights`, `--data`, `--providers`, `--free-only`, `--delta` as in `select`.

How it is written: the current values are read from each `config.yaml`, and only the settings that differ are written; a profile with no difference is neither backed up nor touched. With `ruamel.yaml` installed, each `config.yaml` is edited in place (comments and order kept), atomically, and checked by reading it back; profiles are written in parallel. Without it, or when a setting cannot be written that way, Roster falls back to one `hermes config set` per setting (about a second each) and every setting counts as changed, since the current values cannot be read.

What gets written, per profile:

- `model_aliases.<alias>.model` and `.provider`
- `auxiliary.<slot>.model`, `.provider` and `.fallback_chain` (the same model at the other enabled providers when they ask the very same prices, then one fallback model from another vendor, with its provider; free incumbent: paid fallback, paid incumbent: free fallback when one is eligible)
- `<key>.model` and `.provider`, one pair per staff mother key of the weights file's `staff` section, written at the root of `config.yaml`: the model elected for that key's weights, like an auxiliary slot. The key `model` alone writes `model.default` and `model.provider`: the default model of every new session. The key `cron` writes the top-level `cron.model` and `cron.model_provider` instead: the model every unpinned scheduled job runs on, independent of the chat model

`update` never deletes: an alias removed from the plan stays in Hermes until `remove` deletes it. A profile the weights file has no weights for starts from the default profile's.

## revert

```bash
uv run roster revert                              # everything
uv run roster revert --profile work --slot vision  # only these
uv run roster revert --key team.review               # one staff key
```

Every write to Hermes (`update --apply`, or **Write to Hermes** in the page) records the weights it used in `roster-weights.saved.json`, next to the weights file. `revert` puts the weights back to those values in the weights file: all profiles, slots and staff keys when no option is given, otherwise only the given profiles (`--profile`, repeatable), auxiliary slots (`--slot`, repeatable) and staff keys (`--key`, repeatable). An entity that was not customized at that time returns to its default. Only weights and staff keys are touched, never aliases or the slot list. Exit code 3 if nothing was ever written. In the page: **Revert to saved**, for the selected entity.

## remove

```bash
uv run roster remove alias tiny --all
uv run roster remove aux monitor --profile work
uv run roster remove staff team.review --all
```

Deletes `model_aliases.<name>` (`alias`), `auxiliary.<name>` (`aux`) or the dotted key `<name>` (`staff`, a mother key at the root of config.yaml: the subtree goes, then every parent it leaves empty) from the `config.yaml` of the given profiles (`--profile`, repeatable, default: `default`; `--all`: every detected profile), each backed up first. The staff key `cron` removes the top-level `cron.model` and `cron.model_provider` instead, leaving the other cron settings in place. A key stored flat under its full dotted name, or still nested in a legacy `staff` section, is removed as well when it is in the config. Needs `ruamel.yaml` (exit code 6 otherwise). Exit code 1 when nothing was found to remove. The page runs the same code when you delete an alias, a slot or a staff key and confirm. `--backup-keep` and `--backup-max-age` apply here too.

## Backups and restore

Every write backs up the `config.yaml` before touching it, in `<data>/backups/`: `config.yaml.roster.bak-<UTC ts>` for the root profile, `profiles/<profile>/config.yaml.roster.bak-<UTC ts>` otherwise. The newest N per config file are kept (`--backup-keep N`, default 10; 0 = unlimited), and backups older than `--backup-max-age DAYS` (default 0 = no limit) are deleted. Both flags work on `update --apply` and `remove`; the defaults can also be set with `ROSTER_BACKUP_KEEP` / `ROSTER_BACKUP_MAX_AGE`.

```bash
uv run roster backups                      # list them, newest first, by profile
uv run roster backups --profile ada
uv run roster restore --backup 2            # root config, the 2nd newest
uv run roster restore ada --backup 1        # a profile
uv run roster restore ada --backup <filename>
uv run roster restore ada --backup /path/to/file --dry-run
```
`restore` backs up the current config first (same retention), verifies the chosen backup reads as YAML, and replaces the config atomically. `default` (or no profile) is the root `~/.hermes/config.yaml`; a profile name is `<Hermes root>/profiles/<name>/config.yaml`.

## profiles

```bash
uv run roster profiles --out hermes-profiles.json
```

Reads `<Hermes root>/profiles/*` and the default profile. Description = `description:` in `profile.yaml`, else the first paragraph of `SOUL.md`. Import the file in the page (**Import**) to make its profile list Hermes's.

## refresh-scores

```bash
uv run roster refresh-scores [--scores <data>/llmstats.json] [--max-age DAYS | --all]
```

- **Key.** `LLMSTATS_API_KEY`, in roster's `.env` file — `<data>/.env` (`$XDG_DATA_HOME/hermes-roster/.env`, else `~/.local/share/hermes-roster/.env`). A variable already in the environment wins. The same file can hold `NOUS_API_KEY` and `OPENROUTER_API_KEY`.
- **What is read.** For every model of the API's own list and the top of the general ranking, its `conservative_rating` in every category: one call per model. The file therefore mirrors LLM Stats and holds every rated model, whether or not a provider catalog mentions it. A model read without a general rating is kept in `unrated` with its read date, so it is not asked for again on every run; a column the API gives no value for keeps its previous value.
- **Coverage.** `--max-age DAYS` (default 3) reads again only the models older than that, never-read models first, then the oldest; the calls left today cap the run. `--all` reads every model whatever its age (`--max-age 0`), still capped by the quota. A catalog larger than the daily quota is covered over a few runs, and the log ends with how many models are left.
- **Cost.** Up to one call per model LLM Stats lists, plus a few fixed calls, against a few hundred calls a day and at most a few dozen a minute: a complete file takes days, not minutes. The command stops before starting when the remaining quota cannot cover the fixed calls, and spaces its calls.
- **Source.** Nothing is distributed with the code: no scores file ships in the repository or in the package. `--scores FILE` reads any file in the same format instead, from whatever source.
- Exit code 1 on a missing key or an API error; the message never contains the key.

## refresh

```bash
uv run roster refresh                      # the providers of the Hermes config, else every one
uv run roster refresh --providers openrouter
```

Rebuilds `<data>/data-<provider>.json` from the provider catalog and the scores file, and stamps the date the page shows. Nothing under `<data>` is versioned except the shipped `weights.example.json`; a clone's old `data/` is migrated once. Run `refresh` once after cloning.

| Option | Meaning |
|---|---|
| `--providers A,B,C` | Limits the refresh to the given providers. Default: the providers of the Hermes config (with `--hermes-home DIR` to choose the root), else every known provider. One failure does not stop the others (exit code 1 if any failed). |
| `--scores FILE` | The scores file (13 columns, see [Method](method.md)); default `<data>/llmstats.json` (the older text format is read too). Exit code 3 when it does not exist. |
| `--catalog-file FILE` | Uses an already downloaded catalog. Requires a single provider. |
| `--out FILE` | Output file. Requires a single provider. |

Catalogs: Nous and OpenRouter from their own API (keys, if needed, from `NOUS_API_KEY` / `OPENROUTER_API_KEY`; OpenRouter's can also be read without a key), the direct providers from [models.dev](https://models.dev). `refresh` never rewrites your Hermes config; the route from new data to Hermes is:

```bash
uv run roster refresh
uv run roster update --apply --all --dry-run   # check
uv run roster update --apply --all
```

## serve and stop

```bash
uv run roster serve [--port 8765] [--weights FILE] [--hermes-home DIR] [--background] [--host HOST] [--lan]
uv run roster stop
```

![The page: profile incumbents and the docked weights panel](img/dashboard.png)

| Option | Meaning |
|---|---|
| `--port N` | Port, default 8765. |
| `--background` | Starts detached and returns at once; output in `<data>/serve.log`, pid and port in `<data>/serve.json`. Nothing new starts if one is already running. |
| `--host HOST` | Binds that interface instead of `127.0.0.1`. |
| `--lan` | Binds `0.0.0.0` and drops the `Host`/`Origin` check. The server is **unauthenticated** and writes the Hermes configs: the bind is the only control. |
| `--weights FILE` | Weights file to serve and write (default: the usual resolution order). |

By default the page and its API listen on `127.0.0.1` only, one thread per request; `Host`, and `Origin` when present, must be `127.0.0.1:<port>` or `localhost:<port>`, else 403; POST needs `application/json`. Detection stops at the first home with a `config.yaml`, and a profile directory has one, so pin the root when `HERMES_HOME` points at a profile:

```bash
uv run roster serve --lan --hermes-home ~/.hermes
```

`stop` first checks that the recorded port still answers; when it does not, the pid file is stale and is only removed, so an unrelated process is never killed. All computation happens in Python: the page asks for a payload and displays it. Local endpoints and their bodies: [architecture](../project/architecture.md#the-local-api).

## autopilot

```bash
uv run roster autopilot [--background] [--every SECONDS] [--minutes N] [--profiles a,b] [--weights FILE]
uv run roster autopilot --install --minutes 360 --profiles default   # systemd user unit
uv run roster autopilot --uninstall
uv run roster autopilot --status
uv run roster autopilot --stop
```

A pass refreshes the scores file when its own interval elapsed (`--scores-every`, 24 hours by default, `0` never) — incrementally, so a pass every 15 minutes never eats the daily quota — then rebuilds the data of the plan's providers from the local scores file, recomputes the plan, writes to Hermes only what changed, and records the pass (`last_run`, `last_result`, `last_scores`). A profile name Hermes does not know is refused at apply time rather than failing in the pass.

The mode is a separate process, not a thread in `serve`: it runs headless, with no page and no listener. Its state (enabled, period, profiles, last and next pass, pid) lives in `autopilot.json` next to the weights file; the page only reads it and asks for a start or a stop.

| Option | Meaning |
|---|---|
| `--background` | Detached daemon, returns at once. |
| `--minutes N` | Period between passes, 15 to 1440 (default 360). |
| `--every SECONDS` | How often the daemon checks whether a pass is due (default 5). The period itself is `--minutes`. |
| `--profiles a,b` | The profiles a pass writes. |
| `--scores-every HOURS` | Scores refresh interval, `0` disables it. |
| `--install` | Writes `~/.config/systemd/user/roster-autopilot.service` (`Restart=always`, `WantedBy=default.target`), enables and starts it, and enables linger so it comes back at boot without a login. The answer for a headless machine. |
| `--uninstall` | Removes that unit. |
| `--status` / `--stop` | Reads the state, stops the daemon. Once the unit exists, both go through systemd, and the page's switch does too. |

`serve` reconciles at startup: when the state says enabled and no daemon is alive, it starts one, so the setting survives a restart of the server or of the machine. The daemon itself is detached: stopping `serve` does not stop it. An installation needs no cron job, no systemd timer and no agent-scheduled task for Roster — enable the autopilot instead.

## Weights file

```json
{ "version": 2, "delta": 3.5, "providers": ["nous", "openrouter"],
  "aliases": { "free": {}, "small": {"floor": 25} },
  "profiles": { "default": {"weights": [0.2, 0.3, 0, 0.1, 0, 0, 0, 0.4]} },
  "aux": { "vision": {"weights": [0, 0.3, 0, 0, 0.3, 0, 0, 0.4], "sat": 48} },
  "staff": { "delegation": {"weights": [0.2, 0.3, 0, 0.1, 0, 0, 0, 0.4], "sat": 40} } }
```

**Create one.** Three equivalent ways: *Save* in the page (default path `<data>/roster-weights.json`); a copy of the shipped example (`cp data/weights.example.json my-weights.json`) then `--weights my-weights.json`; or by hand — the JSON above is the whole format. Resolution order: `--weights FILE` when given, else `<data>/roster-weights.json`; with none of them the run uses the built-in weights and writes nothing.

**Without any file.** `--axis NAME=VALUE` sets one weight for a single run, on top of the file's weights (or of the profile's calibrated weights when the file has none), and writes nothing:

```bash
uv run roster select --axis coding=1 --axis economy=0        # the best coder, whatever the price
uv run roster select --axis economy=0.95 --axis reasoning=0  # the cheapest, on every alias
uv run roster update --apply --profile work --axis longctx=0.8
uv run roster update --apply --set delegation                  # one staff key for this run
```

Names: `reasoning`, `preference`, `coding`, `agents`, `vision`, `longctx`, `domains`, `economy`. Without `--profile`, the override applies to every profile of the run. `--set KEY` does the same for a staff key: it is elected with the `default` preset and written with the rest. `data/weights.example.json` is a minimal file that works as it is.

**Fields.**

- `weights`: eight independent numbers in 0..1 (economy at most 0.95), in this order: Reasoning, Preference, Coding, Agents & tools, Vision, Long context, Domains, Economy. They are not renormalized: the seven quality weights keep their ratios inside `Q`, and economy sets `α = 1 − economy` on its own. A weight of 0 removes its axis instead of making it cheap. Files written by older versions (weights summing to 1) load unchanged.
- `aliases`: default `free` plus small 25, medium 40, deep 50, frontier 58 and `balanced` (floor 0, the profile's own weights: the best model of the whole catalog for that profile, outside the minimum gap). Add and remove freely (`{"free": {}, "tiny": {"floor": 30}}`). A floor above 0 makes a band of the minimum gap; a floor of 0 makes an open rule over the whole catalog, and it can carry its own weights: `{"value": {"floor": 0, "weights": [0,0,0,0,0,0,0,1]}}` is the cheapest model, `{"maxdom": {"floor": 0, "weights": [0,0,0,0,0,0,1,0]}}` the best on domains ([Method](method.md#quality-seven-axes)).
- Alias bounds, applied before the score: `sat` (a quality cap — beyond it, quality stops counting and the cheaper model wins), `min_cost` and `max_cost` (effective cost in $ per million tokens: a hard filter, 0..60; above the ceiling it is the same as no bound). `{"budget": {"floor": 0, "max_cost": 2}}` never pays more than 2 $/M; `{"capped": {"floor": 0, "sat": 54}}` stops rewarding quality past 54.
- `aux`: the slots to manage; one key = one `auxiliary.<key>` entry (`^[a-z][a-z0-9_]{0,63}$`). Missing: a default list of 18 slots. `{}`: none. An unknown slot gets generic weights, floor 25, sufficient quality 40, input share 0.75.
- `staff`: the weights file's own section, one mother key per entry. A key is 1 to 5 dot-separated segments (`[a-z0-9][a-z0-9_-]*` each, e.g. `team.review`); each entry is `{weights, sat}` like an auxiliary slot's, the `default` preset by default. Hermes receives `<key>.model` and `.provider` at the root of `config.yaml`, the model elected for that key's weights; the key `model` alone receives `model.default` instead, the default model of every new session; the key `cron` receives the top-level `cron.model` and `cron.model_provider`, the model of every unpinned scheduled job. A key may not extend another (one key, one position). Missing or `{}`: nothing is written.
- `sat`: the quality beyond which a better model gains nothing for that slot.
- `providers`: the candidates (old `"provider"` still read). Missing entries use defaults.
- Version 1 files (four weights) are still read.

## Several providers

Enabled providers compete together. The same model offered by two providers: the cheaper wins (cost tolerance 1.25). Each incumbent and fallback carries its provider into `model_aliases` and `auxiliary`. Enable only providers whose key Hermes has.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | OK |
| 1 | `refresh`: at least one provider failed; `remove`: nothing was found; `refresh-scores`: missing key or API error |
| 2 | Invalid option combination |
| 3 | Hermes CLI or profiles not found; missing scores file; `revert` with nothing ever written |
| 4 | A profile's `config.yaml` was not found during `--apply`; nothing was written |
| 5 | A `hermes config set` call failed during `--apply` (fallback path) |
| 6 | `remove` needs `ruamel.yaml` |
| 7 | `restore`: no such backup, or it does not read as YAML |
