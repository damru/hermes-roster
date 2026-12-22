<p align="center"><img src="banner.svg" width="640" alt="Hermes Roster: HR for your AI agents. We hire the best model for every role, at a fair salary."></p>

# Hermes Roster

*HR for your agents. Not Human Resources, Hermes Roster.*

**Pick the model for every Hermes alias, profile and auxiliary slot from quality scores and prices, with weights you control — and get the same answer every run.**

Candidates come from your providers' catalogs (Nous, OpenRouter, models.dev). The résumé is the LLM Stats quality score, the salary is the price per million tokens. You set the weights per profile and per slot — the last one, *Economy*, slides from "best hire, whatever the salary" to "cheapest who is good enough". An alias is a named rule: a quality floor, optionally its own weights, a cap, a price ceiling.

Nothing is written into `config.yaml` without a preview that lists the changes setting by setting, and every file it touches is backed up first. One engine, two front ends: the `roster` command line, and a local page.

## Install

```bash
uv tool install hermes-roster
roster refresh-scores          # needs LLMSTATS_API_KEY
roster refresh
roster serve                   # http://127.0.0.1:8765
```

From a clone instead: `git clone https://github.com/damru/hermes-roster && cd hermes-roster`, then `uv run roster <command>`; the environment and `ruamel.yaml` are installed on the first call.

**The one rough edge:** you need your own scores. `refresh` fails outright without them, and the scores file cannot be shipped — LLM Stats' Community terms forbid redistribution. So either a free `LLMSTATS_API_KEY` of your own, or `--scores FILE` in the same JSON shape. After that everything works offline.

## Documentation

| Page | What it covers |
|---|---|
| [Method](method.html) | The score, λ, the seven axes plus economy, aliases, bands and the minimum gap |
| [Command line](cli.html) | Every command and option, the scores file format, the autopilot |
| [Design](design.html) | The page's tokens, type, spacing and component rules |

Source, issues and releases: [github.com/damru/hermes-roster](https://github.com/damru/hermes-roster).
