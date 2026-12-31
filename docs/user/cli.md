# Command line

`hermes roster <command> [options]` — compute a plan, write it into Hermes, and keep the data fresh, without opening the page.

## Onboarding, command line only

1. **Install the plugin.** Roster is a Hermes Agent plugin, for a Hermes that has the plugin SDK (checked with 1.1.2):

   ```bash
   hermes plugins install damru/hermes-roster --enable
   hermes gateway restart
   ```

   It installs no Python package. `hermes roster --help` lists the commands, `hermes roster <command> --help` their options. Hermes reads `--profile` itself, before the command does, so Roster's own option is `--profiles`.

2. **Get a key.** Create a free account on [llm-stats.com/developer](https://llm-stats.com/developer), copy the API key, and write it in roster's `.env` file, in the data folder ([where the files live](#where-the-files-live)):

   ```bash
   mkdir -p ~/.local/share/hermes-roster
   echo 'LLMSTATS_API_KEY=your-key' >> ~/.local/share/hermes-roster/.env
   ```

   Nothing ships with the code, so without a key nothing is rated and every table stays empty. An exported variable wins over the file.

3. **Fetch the scores, then build the data.**

   ```bash
   hermes roster refresh-scores   # LLM Stats API -> <data>/llmstats.json
   hermes roster refresh          # scores + catalogs -> <data>/data-<provider>.json
   ```

   `refresh-scores` spends one call per model, so the first run covers part of the catalog and prints how many models are left: repeat it the next day until it reports none. [Method](method.md#getting-the-scores-yourself) has the quota in detail.

4. **Read the plan, then write it.**

   ```bash
   hermes roster select --format hermes             # what it would put in config.yaml
   hermes roster update --apply --dry-run --all     # the changes, setting by setting
   hermes roster update --apply --all               # write; each config.yaml is backed up first
   ```

5. **Keep it fresh.** One command, no cron entry:

   ```bash
   hermes roster autopilot --minutes 360 --profiles default
   hermes roster autopilot --status
   ```

   At each period the Hermes gateway rebuilds the data from the local scores file and writes the saved plan; it refreshes the scores on their own daily clock. Prefer clicks? [The page](ui.md) does the same.

## Install and configure

| To | Do |
|---|---|
| install | `hermes plugins install damru/hermes-roster --enable`, then `hermes gateway restart` |
| show the tab | **Hermes Market → Installed**, turn **Roster** on (the commands and the autopilot do not need it) |
| update | `hermes plugins update roster`, then `hermes gateway restart`; Hermes also updates plugins by itself unless `hermes plugins auto-update off` |
| switch off | set `serve.enabled` to false and wait for the unit to be removed, then `hermes plugins disable roster` and `hermes gateway restart`: no command, no tab, no autopilot |
| remove | set `serve.enabled` to false and wait for the unit to be removed, then `hermes plugins remove roster` and `hermes gateway restart`. The data folder and the models already written to `config.yaml` stay: delete the folder by hand, put an earlier config back with `hermes roster restore` *before* removing |

Roster does not keep its plan in Hermes' `config.yaml`; it only writes the elected models there. Its plugin settings (the standalone page) live under `plugins.entries.roster.settings` in Hermes' `config.yaml`, editable with `hermes plugins config roster`; its other settings (weights, autopilot) are in its data folder ([where the files live](#where-the-files-live)), shared by every Hermes profile:

| Setting | Where |
|---|---|
| LLM Stats key | the banner of the page, or `LLMSTATS_API_KEY` in `<data>/.env` |
| provider keys, to read a catalog with your account | `NOUS_API_KEY`, `OPENROUTER_API_KEY` in `<data>/.env`; without them the public catalog is read |
| backups kept | `ROSTER_BACKUP_KEEP` (10), `ROSTER_BACKUP_MAX_AGE` in days (no limit) in `<data>/.env` |
| weights, aliases, slots, staff keys, providers | the page, or [the weights file](#weights-file) |
| autopilot: period, profiles, scores interval | the **Auto** button, or [`hermes roster autopilot`](#autopilot) |
| page on its own port | the nested plugin settings `serve.enabled` (false), `serve.port` (8765) and `serve.lan` (false), or the existing options of [`hermes roster serve`](#serve) |
| data folder | `XDG_DATA_HOME` in the environment, the same for the gateway and your terminal |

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
| `serve` | serves the page on a local port, in addition to the Hermes tab | — |
| `serve-service` | reconciles the optional systemd user service with the nested plugin settings | the user unit |
| `autopilot` | switches on the pass that rebuilds the data and writes the saved plan at each period, run by the Hermes gateway | the state file |

Every file option has a default, so the short forms work. Commands that read or write a Hermes config (`update`, `revert`, `remove`, `backups`, `restore`, `profiles`, `refresh`) take `--hermes-home DIR`; `revert` also takes `--weights FILE`. Every command first copies the files of an older layout into the data folder, when there are some.

## Where the files live

One folder holds every roster file; `XDG_DATA_HOME` is the standard base and the only thing that moves it.

| Path | What |
|---|---|
| `<data>/roster-weights.json` | the plan, all profiles in one file |
| `<data>/roster-weights.saved.json` | the weights of the last write to Hermes, for `revert` |
| `<data>/autopilot.json` | autopilot settings and last result, next to the weights |
| `<data>/autopilot.lock` | held by the gateway that runs the passes |
| `<data>/live.json` | last computed config + selection, not written to Hermes |
| `<data>/llmstats.json` | LLM Stats scores |
| `<data>/llmstats.json.bak` | the previous scores file (one file, overwritten) |
| `<data>/data-<provider>.json` | provider catalogs |
| `<data>/.env` | keys (`LLMSTATS_API_KEY`, …) |
| `<data>/backups/...` | `config.yaml` backups: `backups/config.yaml.roster.bak-<UTC ts>` for the root profile, `backups/profiles/<profile>/config.yaml.roster.bak-<UTC ts>` otherwise |

`<data>` is `$XDG_DATA_HOME/hermes-roster`, else `~/.local/share/hermes-roster`. `XDG_DATA_HOME` is the XDG base directory for user data (default `~/.local/share`); it is the only location knob. `--weights FILE`, `--live-file FILE`, `--scores FILE` and `--out FILE` override their file for the run.

On the first command, the files of an older layout are copied into `<data>` when missing or older: the weights family from `<hermes root>/.roster/`, the runtime files from a clone's `data/`, and `<checkout>/.env`. The old files are left in place.

## select

```bash
hermes roster select                    # JSON
hermes roster select --format hermes    # config.yaml-style snippet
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
hermes roster update                                        # writes live.json only
hermes roster update --apply --dry-run                      # preview
hermes roster update --apply --profiles default,work
hermes roster update --apply --all                          # every detected profile
```

Without `--apply` it only writes `live.json` (weights and selection) and never touches Hermes. With `--apply` it also writes into Hermes, if the `hermes` CLI is found; `--dry-run` prints the changes instead.

| Option | Meaning |
|---|---|
| `--apply` | Write to Hermes. |
| `--dry-run` | With `--apply`: print only. |
| `--profiles A,B` | Target profiles, comma-separated (default: `default`). |
| `--all` | All detected profiles. |
| `--axis NAME=VALUE` | One weight for this run only, for the targeted profiles: `--apply --profiles work --axis economy=0.3`. Repeatable, writes no weights file. |
| `--set KEY` | One staff key for this run only, written with the rest into the targeted profiles: `--set delegation`. Repeatable, writes no weights file. |
| `--live-file FILE` | Where to write the live file. |
| `--backup-keep N` | Backups kept per config file (0 = unlimited). Default: 10 or `ROSTER_BACKUP_KEEP`. |
| `--backup-max-age DAYS` | Delete backups older than DAYS days (0 = no limit). Default: 0 or `ROSTER_BACKUP_MAX_AGE`. |
| `--hermes PATH` | The `hermes` executable. Otherwise `HERMES_BIN`, `PATH`, the folder of the running Python, then `<HERMES_HOME>/bin`. |
| `--hermes-home DIR` | Hermes root. Otherwise `HERMES_HOME` (its root when it names a profile's folder), `%LOCALAPPDATA%\hermes`, `~/.hermes`. |

Also accepts `--weights`, `--data`, `--providers`, `--free-only`, `--delta` as in `select`.

How it is written: the current values are read from each `config.yaml`, and only the settings that differ are written; a profile with no difference is neither backed up nor touched. With `ruamel.yaml`, which ships with Hermes, each `config.yaml` is edited in place (comments and order kept), atomically, and checked by reading it back; profiles are written in parallel. Without it, or when a setting cannot be written that way, Roster falls back to one `hermes config set` per setting (about a second each) and every setting counts as changed, since the current values cannot be read.

What gets written, per profile:

- `model_aliases.<alias>.model` and `.provider`
- `auxiliary.<slot>.model`, `.provider` and `.fallback_chain` (the same model at the other enabled providers when they ask the very same prices, then one fallback model from another vendor, with its provider; free incumbent: paid fallback, paid incumbent: free fallback when one is eligible)
- `<key>.model` and `.provider`, one pair per staff mother key of the weights file's `staff` section, written at the root of `config.yaml`: the model elected for that key's weights, like an auxiliary slot. The key `model` alone writes `model.default` and `model.provider`: the default model of every new session. The key `cron` writes the top-level `cron.model` and `cron.model_provider` instead: the model every unpinned scheduled job runs on, independent of the chat model

`update` never deletes: an alias removed from the plan stays in Hermes until `remove` deletes it. A profile the weights file has no weights for starts from the default profile's.

## revert

```bash
hermes roster revert                              # everything
hermes roster revert --profiles work --slot vision  # only these
hermes roster revert --key team.review               # one staff key
```

Every write to Hermes (`update --apply`, or **Write to Hermes** in the page) records the weights it used in `roster-weights.saved.json`, next to the weights file. `revert` puts the weights back to those values in the weights file: all profiles, slots and staff keys when no option is given, otherwise only the given profiles (`--profiles A,B`), auxiliary slots (`--slot`, repeatable) and staff keys (`--key`, repeatable). An entity that was not customized at that time returns to its default. Only weights and staff keys are touched, never aliases or the slot list. Exit code 3 if nothing was ever written. In the page: **Revert to saved**, for the selected entity.

## remove

```bash
hermes roster remove alias tiny --all
hermes roster remove aux monitor --profiles work
hermes roster remove staff team.review --all
```

Deletes `model_aliases.<name>` (`alias`), `auxiliary.<name>` (`aux`) or the dotted key `<name>` (`staff`, a mother key at the root of config.yaml: the subtree goes, then every parent it leaves empty) from the `config.yaml` of the given profiles (`--profiles A,B`, default: `default`; `--all`: every detected profile), each backed up first. The staff key `cron` removes the top-level `cron.model` and `cron.model_provider` instead, leaving the other cron settings in place. A key stored flat under its full dotted name, or still nested in a legacy `staff` section, is removed as well when it is in the config. Needs `ruamel.yaml` (exit code 6 otherwise). Exit code 1 when nothing was found to remove. The page runs the same code when you delete an alias, a slot or a staff key and confirm. `--backup-keep` and `--backup-max-age` apply here too.

## Backups and restore

Every write backs up the `config.yaml` before touching it, in `<data>/backups/`: `config.yaml.roster.bak-<UTC ts>` for the root profile, `profiles/<profile>/config.yaml.roster.bak-<UTC ts>` otherwise. The newest N per config file are kept (`--backup-keep N`, default 10; 0 = unlimited), and backups older than `--backup-max-age DAYS` (default 0 = no limit) are deleted. Both flags work on `update --apply` and `remove`; the defaults can also be set with `ROSTER_BACKUP_KEEP` / `ROSTER_BACKUP_MAX_AGE`.

```bash
hermes roster backups                      # list them, newest first, by profile
hermes roster backups --profiles ada
hermes roster restore --backup 2            # root config, the 2nd newest
hermes roster restore ada --backup 1        # a profile
hermes roster restore ada --backup <filename>
hermes roster restore ada --backup /path/to/file --dry-run
```
`restore` backs up the current config first (same retention), verifies the chosen backup reads as YAML, and replaces the config atomically. `default` (or no profile) is the root `~/.hermes/config.yaml`; a profile name is `<Hermes root>/profiles/<name>/config.yaml`.

## profiles

```bash
hermes roster profiles --out hermes-profiles.json
```

Reads `<Hermes root>/profiles/*` and the default profile. Description = `description:` in `profile.yaml`, else the first paragraph of `SOUL.md`. Import the file in the page (**Import**) to make its profile list Hermes's.

## refresh-scores

```bash
hermes roster refresh-scores [--scores <data>/llmstats.json] [--max-age DAYS | --all]
```

- **Key.** `LLMSTATS_API_KEY`, in roster's `.env` file — `<data>/.env` (`$XDG_DATA_HOME/hermes-roster/.env`, else `~/.local/share/hermes-roster/.env`). A variable already in the environment wins. The same file can hold `NOUS_API_KEY`, `OPENROUTER_API_KEY` and the `ROSTER_BACKUP_*` settings: Hermes hides its own provider keys from plugins, so a key Roster should use goes there. The file is read when needed and never exported to Hermes or its other plugins.
- **What is read.** For every model of the API's own list and the top of the general ranking, its `conservative_rating` in every category: one call per model. The file therefore mirrors LLM Stats and holds every rated model, whether or not a provider catalog mentions it. A model read without a general rating is kept in `unrated` with its read date, so it is not asked for again on every run; a column the API gives no value for keeps its previous value.
- **Coverage.** `--max-age DAYS` (default 3) reads again only the models older than that, never-read models first, then the oldest; the calls left today cap the run. `--all` reads every model whatever its age (`--max-age 0`), still capped by the quota. A catalog larger than the daily quota is covered over a few runs, and the log ends with how many models are left.
- **Cost.** Up to one call per model LLM Stats lists, plus a few fixed calls, against a few hundred calls a day and at most a few dozen a minute: a complete file takes days, not minutes. The command stops before starting when the remaining quota cannot cover the fixed calls, and spaces its calls.
- **Source.** Nothing is distributed with the code: no scores file ships in the repository. `--scores FILE` reads any file in the same format instead, from whatever source.
- Exit code 1 on a missing key or an API error; the message never contains the key.

## refresh

```bash
hermes roster refresh                      # the providers of the Hermes config, else every one
hermes roster refresh --providers openrouter
```

Rebuilds `<data>/data-<provider>.json` from the provider catalog and the scores file, and stamps the date the page shows. Nothing under `<data>` is versioned except the shipped `weights.example.json`; a clone's old `data/` is migrated once. Run `refresh` once after installing.

| Option | Meaning |
|---|---|
| `--providers A,B,C` | Limits the refresh to the given providers. Default: the providers of the Hermes config (with `--hermes-home DIR` to choose the root), else every known provider. One failure does not stop the others (exit code 1 if any failed). |
| `--scores FILE` | The scores file (13 columns, see [Method](method.md)); default `<data>/llmstats.json` (the older text format is read too). Exit code 3 when it does not exist. |
| `--catalog-file FILE` | Uses an already downloaded catalog. Requires a single provider. |
| `--out FILE` | Output file. Requires a single provider. |

Catalogs: Nous and OpenRouter from their own API (keys, if needed, from `NOUS_API_KEY` / `OPENROUTER_API_KEY`; OpenRouter's can also be read without a key), the direct providers from [models.dev](https://models.dev). `refresh` never rewrites your Hermes config; the route from new data to Hermes is:

```bash
hermes roster refresh
hermes roster update --apply --all --dry-run   # check
hermes roster update --apply --all
```

## autopilot

```bash
hermes roster autopilot --minutes 360 --profiles default   # switch on, or change the settings
hermes roster autopilot --status
hermes roster autopilot --stop
```

A pass refreshes the scores file when its own interval elapsed (`--scores-every`, 24 hours by default, `0` never) — incrementally, so a pass every 15 minutes never eats the daily quota — then rebuilds the data of the plan's providers from the local scores file, recomputes the plan, writes to Hermes only what changed, and records the pass. A profile name Hermes does not know is refused when switching on rather than failing in the pass. Switching on, or changing a setting while it is on, runs a pass at once, the next one a period later.

The passes run inside the Hermes gateway, with or without a page open: `hermes gateway` must run with the plugin enabled, and its own service (`hermes gateway install`) brings it back at boot. The command and the page only edit `autopilot.json`, which the gateway reads every few seconds. With several gateways, one runs the passes and another takes over when it stops. No cron job, no systemd timer and no agent-scheduled task is needed for Roster.

| Option | Meaning |
|---|---|
| `--minutes N` | Period between passes, 15 to 1440 (default 360). |
| `--profiles A,B` | The profiles a pass writes. |
| `--scores-every HOURS` | Scores refresh interval, 0 to 168; `0` disables it. |
| `--status` | Prints the settings, the last and next pass, and whether a gateway runs them. |
| `--stop` | Switches it off. A pass under way finishes without writing to Hermes, unless it is already writing. |

## serve

```bash
hermes roster serve                # http://127.0.0.1:8765/, until Ctrl+C
hermes roster serve --port 8080
hermes roster serve --lan          # 0.0.0.0, reachable from other machines
```

The same page as the Roster tab, on its own port: same weights, same data, same actions, neither the gateway nor the Webapp needed. By default it answers this machine only.

The nested settings live at `plugins.entries.roster.settings.serve` in Hermes' `config.yaml`: `enabled` (false), `port` (8765) and `lan` (false). Edit them with `hermes plugins config roster` or the Plugins hub. The foreground command uses `port` and `lan` as its defaults; the existing `--port` and `--lan` options override them for one run. It refuses to start through Hermes while `enabled` is false. No option was added.

For a persistent page on Linux with systemd, set `serve.enabled` to true. The Hermes gateway checks the settings on startup and every five seconds, then creates `~/.config/systemd/user/roster-serve.service` (or `$XDG_CONFIG_HOME/systemd/user/...`), enables user lingering, and starts the unit. `Restart=always` restarts a failed page and `WantedBy=default.target` brings it back at boot. Changing `port` or `lan` restarts the unit. Setting `enabled` back to false stops, disables and deletes it. The gateway must be running for the automatic reconciliation; `hermes roster serve-service` applies the current settings immediately, without any option.

Set `enabled` to false and wait for the removal before disabling or removing the plugin. The service selects the Hermes executable that actually declares the updated `roster serve-service` command, rather than assuming the first binary on `PATH` has the plugin.

**`--lan` and `serve.lan` open the page to every machine that reaches the port, and there is no sign-in**: they can change the weights, write to the Hermes config and replace the LLM Stats key (never read it), over plain HTTP. Use them on a network you trust or behind a VPN; to publish it on the Internet, put a reverse proxy with authentication and HTTPS in front, one that passes the `Host` header on. Your firewall may have to allow the port. Over plain HTTP the browser refuses **Copy** from another machine: use **Export**.

The autopilot still runs in the gateway only; this unit serves only the page and is not an autopilot scheduler.

## Coming from the standalone version

- Before enabling the plugin, stop what the old version left running, with the old version: `uv run roster autopilot --stop`, `uv run roster autopilot --uninstall` when it was installed as a systemd unit, and `uv run roster stop`. Otherwise two autopilots write to Hermes.
- The data folder is the same: weights, scores and backups are found as they are. `--stop` switched the autopilot off: switch it on again.
- The page is now the **Roster** entry in the Hermes sidebar ([The page](ui.md)). `serve` still exists, in the foreground, with the same `--port` and `--lan` options; it reads the nested plugin settings `serve.port`/`serve.lan` as defaults. The old `stop`, `--background`, `--install`, `--uninstall`, `--every` and `--host` options are gone. The new persistent service is controlled only by `serve.enabled`, `serve.port` and `serve.lan`.
- `--profile NAME`, repeated, is now `--profiles A,B`.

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
hermes roster select --axis coding=1 --axis economy=0        # the best coder, whatever the price
hermes roster select --axis economy=0.95 --axis reasoning=0  # the cheapest, on every alias
hermes roster update --apply --profiles work --axis longctx=0.8
hermes roster update --apply --set delegation                  # one staff key for this run
```

Names: `reasoning`, `preference`, `coding`, `agents`, `vision`, `longctx`, `domains`, `economy`. Without `--profiles`, the override applies to every profile of the run. `--set KEY` does the same for a staff key: it is elected with the `default` preset and written with the rest. `data/weights.example.json` is a minimal file that works as it is.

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
| 1 | An invalid value; `refresh`: at least one provider failed; `remove`: nothing was found; `refresh-scores`: missing key or API error; `serve` disabled or `serve-service` failed |
| 2 | Invalid option combination |
| 3 | Hermes CLI or profiles not found; missing scores file; `revert` with nothing ever written |
| 4 | A profile's `config.yaml` was not found during `--apply`; nothing was written |
| 5 | A `hermes config set` call failed during `--apply` (fallback path) |
| 6 | `remove` needs `ruamel.yaml` |
| 7 | `restore`: no such backup, or it does not read as YAML |
