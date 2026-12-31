<p align="center"><img src="docs/banner.svg" width="640" alt="Hermes Roster: HR for your AI agents. We hire the best model for every role, at a fair salary."></p>

# Hermes Roster

*HR for your agents. Not Human Resources, Hermes Roster. The paperwork is just as tedious, only this one does it for you.*

**Picks the model for every Hermes alias, profile and auxiliary slot from quality scores and prices — with weights you control, and the same answer every time.**

Hermes lets you name models (`model_aliases`) and give each background task its own model (`auxiliary` slots), per profile. Doing that by hand means comparing hundreds of scores and hundreds of prices, and starting over every time a catalog changes. Hermes Roster holds the interviews:

- **One incumbent per position**, chosen from the provider catalogs by quality score and price.
- **You set the weights** — reasoning, coding, agents, vision, context, domains — and one *Economy* weight slides from "best whatever the price" to "cheapest who is good enough".
- **Real prices on screen**: input and output per million tokens, never a blended figure.
- **Staff keys, elected positions**: a mother key (up to 5 dot-separated segments) written at the root of `config.yaml` as `<key>.model` and `.provider`, the model elected for its weights like an auxiliary slot (the `default` preset by default); the key `model` sets `model.default`, the default model of every new session; the key `cron` sets `cron.model` and `cron.model_provider`, the model of the scheduled jobs.
- **Writes into Hermes safely**: a preview setting by setting, a backup of each `config.yaml`, only the differences written.
- **Keeps itself current**: the Hermes gateway recomputes the plan and updates the config at the period you pick. No cron entry.
- **Inside Hermes, two front ends, one engine**: a Roster tab in the Webapp and the Desktop app to explore, `hermes roster` to script.

## Quick start

Roster is a [Hermes Agent](https://hermesagent.com) plugin. You need a Hermes with the plugin SDK (checked with 1.1.2) and a free [LLM Stats](https://llm-stats.com/developer) API key — the scores are never shipped, so this part is yours to fetch.

```bash
hermes plugins install damru/hermes-roster --enable
hermes gateway restart
hermes webapp
```

In **Hermes Market → Installed**, turn **Roster** on, then open **Roster** in the sidebar. A fresh install greets you with the one field that matters: paste the key, and the page takes care of the rest. Coming from the standalone version? [Stop its autopilot first](docs/user/cli.md#coming-from-the-standalone-version).

![The page: every alias with its elected model, the chart of the catalog, the weights panel](docs/user/img/dashboard.png)

Then:

1. **Paste your LLM Stats key** in the header banner and click **Save key**.
2. **Click *Refresh scores*** at the bottom. It makes one call per model, at most 45 a minute, so a full daily quota takes over five minutes; it cannot fetch the whole catalog in one day: run it again tomorrow, until the model count in the header stops moving.
3. **Pick a profile**, move a weight, and watch the incumbents follow.
4. **Save**, then **Write to Hermes** in the dialog: each `config.yaml` is backed up first, and only what changed is written.
5. **Auto** turns on the background pass, so the plan stays current with the page closed.

Prefer a terminal? The same steps, in commands:

```bash
hermes roster refresh-scores                 # fetch the scores (needs LLMSTATS_API_KEY)
hermes roster refresh                        # rebuild the model data
hermes roster select --format hermes         # the plan it would write
hermes roster update --apply --dry-run       # the changes, setting by setting
hermes roster update --apply                 # write them, backups first
```

No Webapp at hand? `hermes roster serve` opens the page on a port of its own. Settings, updates and removal: [Install and configure](docs/user/cli.md#install-and-configure).

## Plugin options

The standalone page reads three nested plugin settings under `plugins.entries.roster.settings.serve`, editable with `hermes plugins config roster` (or the Plugins hub):

| Setting | Default | Meaning |
|---|---|---|
| `serve.enabled` | false | Create and start the `roster-serve.service` systemd user service when true; stop, disable and remove it when false. |
| `serve.port` | 8765 | Port the service or `hermes roster serve` listens on. |
| `serve.lan` | false | Bind `0.0.0.0` instead of `127.0.0.1`; there is no sign-in, so anyone who reaches the port can change the Hermes config. |

The Hermes gateway checks the settings every five seconds and reconciles the unit after a change. The service restarts on failure and at boot, with user lingering enabled. `hermes roster serve-service` applies the current settings immediately. The foreground `hermes roster serve` keeps its existing `--port` and `--lan` options and refuses to run while `serve.enabled` is false. Full options and safety notes: [Command line — serve](docs/user/cli.md#serve).

## Documentation

| Document | What it covers |
|---|---|
| [User documentation](docs/user/README.md) | the reading order, and what each document answers |
| [The page](docs/user/ui.md) | onboarding in clicks, the weights panel, the tables, writing to Hermes — with screenshots |
| [Command line](docs/user/cli.md) | install and configure, onboarding in commands, every command and option, the weights file |
| [Method](docs/user/method.md) | how a model is chosen, and what the scores cannot tell you |

Your scores stay on your machine: [LLM Stats](https://llm-stats.com) publishes them, its Community plan forbids redistribution, and the page credits it.

*Any resemblance to a real Human Resources department is purely coincidental. Hermes Roster does not do performance reviews of people, only of models.*
