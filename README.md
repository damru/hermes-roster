<p align="center"><img src="docs/banner.svg" alt="Hermes Roster: the best model for every alias, profile and slot"></p>

# Hermes Roster

**Pick the right model for every Hermes alias, profile and auxiliary slot: top quality, fair price, and the same answer every time you run it.**

Hermes lets you name models (`model_aliases`) and give each background task its own model (`auxiliary` slots), per profile. Choosing them by hand means comparing hundreds of models, scores and prices, then redoing it every month. Roster does it for you:

1. It reads the model catalogs of your providers (Nous, OpenRouter) and the quality scores published by [LLM Stats](https://llm-stats.com).
2. It blends the scores into a quality figure per task, using weights you control (reasoning, coding, agents, vision, price…).
3. It elects one incumbent per alias and per slot, and writes them into Hermes, after showing you what will change.

Two ways to use it, one engine: a **web page** to explore and tweak, and a **command line** to script and automate. Both run locally, nothing leaves your machine except the catalog download.

## Highlights

- **Reproducible**: same weights and same data, same selection. No hidden state.
- **Quality versus price**: one *Economy* weight slides from "best model, whatever the price" to "cheapest that is good enough".
- **Per profile and per slot**: each Hermes profile and each auxiliary slot (`vision`, `compression`, `title_generation`…) has its own weights.
- **Several providers at once**: Nous and OpenRouter candidates compete together, each with its own price.
- **Safe writes**: preview first, one backup of each `config.yaml`, then `hermes config set`.
- **Headless friendly**: Python standard library only, no install step.

## Quick start

You need Python 3 and, to write into Hermes, the `hermes` CLI.

```powershell
git clone <this repository>
cd hermes-roster
python src/roster.py serve
```

Open <http://127.0.0.1:8765>. The page lists your Hermes profiles and slots, shows who wins each alias, and saves your weights as you move them.

No page needed? Compute and print the selection:

```powershell
python src/roster.py select --format hermes
```

## Saving to Hermes

Your weights are **saved automatically** to `data/roster-weights.json` as you edit (it only touches Roster). Writing to Hermes is a separate, explicit step:

1. Click **Save**.
2. Choose the target profiles (or *All*) and read the list of changes.
3. Click **Write to Hermes**. Each `config.yaml` is backed up (`config.yaml.roster.bak-<timestamp>`), then the settings are written and a toast confirms each file.

A write takes about a second per setting, so it runs in the background with a progress count. From the command line, `update --apply` does the same ([docs/cli.md](docs/cli.md)).

## Commands at a glance

| Command | Purpose |
|---|---|
| `select` | Compute and print the selection (JSON or Hermes format). Writes nothing. |
| `update` | Write `live.json`; with `--apply`, write into Hermes. |
| `profiles` | List detected Hermes profiles and their description. |
| `refresh` | Rebuild the model data from the provider catalogs and the LLM Stats scores. |
| `serve` | Serve the page and its local API. |

Every file option has a default, so `python src/roster.py update` just works. Full reference: [docs/cli.md](docs/cli.md).

## How the choice is made

Each model gets a quality score per task from seven axes (reasoning, preference, coding, agents and tools, vision, long context, domains), averaged with your weights. A price score is added through the eighth weight, *Economy*. Each alias is a quality band; its incumbent is the model with the best blended score of quality and price in that band, and neighbouring aliases are kept at least *δ* quality points apart. Read the formulas in [docs/method.md](docs/method.md).

## Data and credits

- **Scores**: [LLM Stats](https://llm-stats.com), kept in `data/llmstats.txt`. Scores are not fetched automatically; replace the file to update them, then run `refresh`.
- **Prices and capabilities**: the Nous and OpenRouter model catalogs, downloaded by `refresh`. The data date is shown in the page footer.
- LLM Stats data is shown with attribution to LLM Stats. Check their terms before redistributing it.

More: [the page](docs/page.md) · [command line](docs/cli.md) · [method](docs/method.md)
