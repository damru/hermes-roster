<p align="center"><img src="docs/banner.svg" width="640" alt="Hermes Roster: HR for your AI agents. We hire the best model for every role, at a fair salary."></p>

# Hermes Roster

*HR for your agents. Not Human Resources, Hermes Roster. The paperwork is just as tedious, only this one does it for you.*

**Pick the right model for every Hermes alias, profile and auxiliary slot: top quality, fair price, and the same answer every time you run it.**

Hermes lets you name models (`model_aliases`) and give each background task its own model (`auxiliary` slots), per profile. Staffing all those positions by hand means reading hundreds of résumés (scores), negotiating hundreds of salaries (prices), and starting over every month when a new candidate shows up. Hermes Roster runs the whole department:

| In a company | In Hermes Roster |
|---|---|
| Job board | The model catalogs of your providers (Nous, OpenRouter) |
| Résumés | Quality scores published by [LLM Stats](https://llm-stats.com) |
| Salary | Price per million tokens |
| Job description | The weights you set per profile and per slot (reasoning, coding, agents, vision, economy…) |
| Pay grades | Aliases: a rule per name — the default set (`free`, `small`, `medium`, `deep`, `frontier`, `balanced`) reads as a scale of pay grades, but an alias can be any rule you need |
| Org chart | Your Hermes profiles and `auxiliary.<slot>` entries |
| Hiring decision | The incumbent elected for each alias and slot |
| Spacing between pay grades | The minimum gap δ between neighbouring aliases, on the scale of pay grades only |
| Signed contract | A direct edit of `config.yaml` (or `hermes config set`), after a preview and a backup |

Two ways in, one engine: a **web page** to explore and tweak, and a **command line** to script and automate. Both run on your machine; the only thing that leaves it is the catalog download.

## Highlights

- **Reproducible**: same weights, same data, same selection. No favourites, no office politics.
- **Quality versus price**: one *Economy* weight slides from "best hire, whatever the salary" to "cheapest who is good enough"; a hard bound (`max_cost`) refuses a salary outright.
- **An alias is a rule, not a level**: a quality floor, optionally its own weights, a quality cap and price bounds. The default pay grades are one way to use them — `balanced` ranks the whole catalog with the profile's weights, `value` on price alone, `maxdom` on domains alone.
- **Scheduled by itself**: the autopilot rebuilds the data and rewrites the plan every 15 minutes to 24 hours, from its own daemon — a systemd user unit if you want it to survive a reboot, no cron entry, no agent task.
- **Real prices on screen**: every incumbent shows its input and output price per million tokens, not the blended cost the formula uses.
- **Per profile and per slot**: each Hermes profile and each auxiliary slot (`vision`, `compression`, `title_generation`…) has its own job description.
- **Several providers at once**: Nous and OpenRouter candidates compete together, each at its own price. The cheaper listing of the same model wins.
- **Safe writes**: preview first, a backup of each `config.yaml`, then only the settings that changed are written. Nobody is fired without a paper trail.
- **Headless friendly**: one dependency, `ruamel.yaml`, for fast writes into Hermes. Without it (plain Python, not installed), Roster computes and serves as usual and falls back to one `hermes config set` per setting.

## Quick start

1. **Install.** You need [uv](https://docs.astral.sh/uv/) and, to write into Hermes, the `hermes` CLI. `uv` installs Python and the one dependency (`ruamel.yaml`) on first run:

   ```bash
   git clone https://github.com/damru/hermes-roster
   cd hermes-roster
   uv sync
   ```

   No clone needed? Build the wheel once (`uv build`) and install it as a tool — `uv tool install dist/hermes_roster-*.whl` puts a `roster` command on your PATH, with its files in `~/.local/share/hermes-roster/` (override with `ROSTER_DATA`): same CLI and web app. Server flags (`--lan`, `--host`, `--background`) are in [docs/cli.md](docs/cli.md#serve-and-stop-the-web-page).

2. **Get the scores.** Create a free LLM Stats account and key following [docs/method.md](docs/method.md#getting-the-scores-yourself) (quota and key hygiene are detailed there), then build the data files the page ranks:

   ```bash
   uv run roster refresh-scores   # every scored model, into data/llmstats.json
   uv run roster refresh          # provider catalogs and prices
   ```

   (`uv run` drops away once the wheel is installed as a tool.)

3. **Serve and open.** `uv run roster serve`, then open <http://127.0.0.1:8765>.

![Hermes Roster at startup: incumbent per alias in the Profile card, weights panel docked beside the chart](docs/img/dashboard.png)

4. **What startup looks like — two cases.**
   - **Data already on disk** (weights file plus refreshed scores/catalogs): your Hermes profiles and declared auxiliary slots are detected, and the incumbents already chosen show per alias with their in/out prices and the total cost.
   - **Fresh install**: the page still works, on built-in defaults — the default alias ladder (`free`, `small` 25, `medium` 40, `deep` 50, `frontier` 58, `balanced` 0 — rules in [docs/cli.md](docs/cli.md#weights-file)), the calibrated profile specs, and the `default` profile starting from the `default` weight preset (every preset in [docs/method.md](docs/method.md#quality-seven-axes)). Until scores and catalogs exist the tables stay empty and the onboarding banner walks you through step 2 — paste the key right there when it asks.

5. **Tune, then save.** Move radar points or sliders, or click a preset inline in the panel's instructions — incumbents follow live. **Save** writes your weights file; pushing the plan into Hermes is the next section.

![The weights panel: preset pills inline in the instructions, radar and sliders](docs/img/weights.png)

No page needed? Compute and print the selection, and set a single weight for one run without touching any file:

```bash
uv run roster select --format hermes
uv run roster select --axis coding=1 --axis economy=0     # the best coder, whatever it costs
```

## Saving to Hermes

Your weights are **saved automatically** to `.roster/roster-weights.json` in the Hermes root (`data/roster-weights.json` when no Hermes root is found) as you edit. That file only belongs to Hermes Roster. Writing to Hermes is a separate, explicit step:

1. Click **Save**.
2. Choose the target profiles (or *All*) and read the list of changes.
3. Click **Write to Hermes**. Each `config.yaml` is backed up (`config.yaml.roster.bak-<timestamp>`), then the settings are written and a toast confirms each file.

All settings of a profile are written in one go, with Hermes's own config code (a few seconds in total); it runs in the background with a progress count. From the command line, `update --apply` does the same ([docs/cli.md](docs/cli.md)).

## Scheduled updates

```bash
uv run roster autopilot --install --minutes 360 --profiles default   # systemd user unit, survives a reboot
uv run roster autopilot --status
```

At each period the daemon rebuilds the data from the local scores file, then writes the saved plan to the chosen profiles — and writes nothing when the selection did not change. It never calls the LLM Stats API: that file keeps its own daily schedule (the workflow, or `refresh-scores`). The page's **Auto** button drives the same daemon, with a switch, a period preset and the list of profiles to write.

## Commands at a glance

| Command | Purpose |
|---|---|
| `select` | Compute and print the selection (JSON or Hermes format). Writes nothing. `--axis name=value` sets one weight for the run. |
| `update` | Write `live.json`; with `--apply`, write into Hermes. Same `--axis` override. |
| `revert` | Put the weights (all, or some profiles/slots) back to those of the last write to Hermes. |
| `profiles` | List detected Hermes profiles and their description. |
| `refresh` | Rebuild the model data from the provider catalogs and the LLM Stats scores (a new recruiting round). |
| `serve` | Serve the page and its local API on `127.0.0.1`. `--background` runs it detached; `--lan` binds all interfaces (unauthenticated). |
| `stop` | Stop the background server. |
| `autopilot` | Run the schedule in its own daemon: rebuild the data and write the saved plan every 15 minutes to 24 hours. `--install` puts it under a systemd user unit so it survives a reboot without `serve`. Also `--background`, `--minutes`, `--profiles`, `--status`, `--stop`, `--uninstall`. |

Every file option has a default, so `uv run roster update` just works. Full reference: [docs/cli.md](docs/cli.md).

## How the choice is made

Each candidate gets a quality score per task from seven axes (reasoning, preference, coding, agents and tools, vision, long context, domains), averaged with your weights. A price score comes in through the eighth weight, *Economy*.

An alias is then a rule that picks one model: a quality floor and, optionally, its own weights and bounds. A floor above zero makes a **band** — the default set is a scale of pay grades, its bands kept at least *δ* quality points apart so the org chart has no two identical levels. A floor of zero makes an **open rule** on the whole catalog: the profile's weights (`balanced`), a single axis (`maxdom`), price alone (`value`), or a budget (`max_cost`). Each weight, its origin and its effect is described in [docs/method.md](docs/method.md); the interface rules are in [docs/design.md](docs/design.md).

## Data and credits

- **Scores**: [LLM Stats](https://llm-stats.com). `data/llmstats.json` (see [docs/method.md](docs/method.md)) is local and never shipped — the Community plan forbids redistribution. `refresh-scores` builds it from the API with your own key (`LLMSTATS_API_KEY` in `.env`), or `--scores FILE` reads any file in the same format; the autopilot refreshes it every 24 hours by default. `refresh` builds `data/data-<provider>.json` from it and from the provider catalogs.
- **Prices and capabilities**: the Nous and OpenRouter model catalogs, and [models.dev](https://models.dev) for the direct providers (Anthropic, OpenAI, Mistral, Google, OpenCode), downloaded by `refresh`. The data date is shown in the page footer.
- LLM Stats data is shown with attribution to LLM Stats. Check their terms before redistributing it.

*Any resemblance to a real Human Resources department is purely coincidental. Hermes Roster does not do performance reviews of people, only of models.*

More: [command line](docs/cli.md) · [method](docs/method.md) · [design system](docs/design.md)