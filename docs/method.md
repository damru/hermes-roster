# Method and data

How Hermes Roster turns scores and prices into a choice. The page's folded *Method and data* section holds the same material with live figures.

## Quality: seven axes

[LLM Stats](https://llm-stats.com) publishes 13 indices (the overall score and 12 category indices). Hermes Roster groups them into seven axes:

| Weight | What it measures | Raising it does | LLM Stats indices |
|---|---|---|---|
| Reasoning | multi-step deduction and maths | moves the pick towards models that are strong on reasoning benchmarks, usually more expensive | Reasoning, Math |
| Preference | general answer quality (the overall score) | keeps the overall level of the answer, all task types mixed | overall score, used as a proxy (LLM Stats publishes no arena ranking) |
| Coding | code generation and repair | takes the code specialists even when their general score is lower | Coding |
| Agents & tools | tool calls, search, autonomous loops | favours models that stay reliable in long tool chains | Agents, Tools, Search |
| Vision | images, screenshots, documents | favours models that read images; the ones with no vision index leave the mean | Vision |
| Long context | quality over long prompts | favours large windows that keep their quality on long inputs | Long Ctx |
| Domains | professional writing, finance, legal, health | favours domain specialists; few models have these indices | Writing, Finance, Legal, Health |
| Economy | price, not quality | trades quality for price: at 1 the ranking is on price alone, at 0 on quality alone | none: derived from the input and output prices |

Each index is first rescaled to the mean and standard deviation of the overall score, then the indices of an axis are averaged. The quality of a task is `Q = Σ wᵢ·Qᵢ / Σ wᵢ` over the axes available for the model.

What a weight is:

- A **share**, not a threshold: the eight numbers are renormalised to sum to 1, so only their ratios matter. `[0.2, 0.3, 0, 0.1, 0, 0, 0, 0.4]` and `[2, 3, 0, 1, 0, 0, 0, 4]` are the same profile.
- A weight of **0 removes the axis** from `Q`: the axis is ignored, not made cheap. A model with no index on an axis is not penalised either — the denominator `Σ wᵢ` only counts the axes it has.
- The last one, **Economy**, is not an axis of quality. It sets `α = 1 − economy` in the blended score, and the profile's `λ` says what it buys: the number of quality points the task accepts to lose for a doubling of the price (`λ = 0` on quality alone, `λ = ∞` on price alone).
- The weights of a **profile** apply to its bands and to any alias that has no weights of its own; an **alias** with weights ranks the whole catalog with them; an **auxiliary slot** has its own set plus a sufficient quality.

## Price: the eighth weight

- Effective cost `C = 0.75·input + 0.25·output` ($ per million tokens; the 0.75 is the input share, adjustable per slot).
- Free models: cost equal to the floor, whatever the list price of their paid twin.
- Price score `E = 1 − log(C / floor) / log(ceiling / floor)`, clamped to [0, 1], with floor $0.10 and ceiling $60 (served by `GET /api/state` as `cost_floor` and `cost_ceil`).

## The blended score

With `α = 1 − economy`:

```
S = α · Q'/100 + (1 − α) · E        Q' = Q × 100/60
```

LLM Stats scores top out near 60, so Q is rescaled to 100 inside S. Floors, gaps and thresholds stay in LLM Stats points. `economy = 0` ranks on quality alone; `economy = 1` on price alone.

What the economy weight buys is read as `λ`, the quality points accepted for a doubling of the price:

```
λ = 60 · (1 − α) / (α · log₂(ceiling / floor))       α = 1 − economy
```

λ is 0 at economy 0 and grows without bound as economy approaches 1. The page shows it per profile in the *Incumbents* table, so a weight can be chosen by its effect rather than by its number.

## Aliases and the minimum gap

An alias is a named rule that picks one model: a **floor** on the LLM-Stats score plus, optionally, its **own weights** (the profile's otherwise). The floor decides what kind of rule it is.

- **Floor above 0: a band.** A model takes the band with the highest floor it reaches, so the bands partition the catalog (frontier above 58, deep 50–58, medium 40–50, small below 40, by default). The bands of a profile are chosen **together** to maximise the sum of their `S`, subject to `Q(upper) − Q(lower) ≥ δ` for neighbouring bands (δ = *Min. gap*, 3.5 by default). If two incumbents would be too close, one is moved up or down. Near-ties (`ΔS < 0.01`) go to the fewest dominated incumbents, then the larger sum, then the lower cost.
- **Floor 0: an open rule.** No band and no minimum gap: the alias simply takes the model with the best `S` over the whole catalog, scored with its own weights when it has some (or with the profile's). That is how a specialised alias is defined — `domains` at 100 % gives the best model for that axis, `economy` at 100 % the cheapest — and, with the profile's weights, the best model of everything at once. When every quality weight is 0, the quality counts as 0 and the ranking is made on price alone. The default `balanced` alias is this case with the profile's weights.

`free` is neither: the best free model of the profile.

Either kind can carry bounds, applied before the score: a quality cap `sat` (beyond it, quality stops counting and the cheaper model wins, as for an auxiliary slot) and effective-cost bounds `min_cost` / `max_cost`, a hard filter — a weight trades quality against price, a bound refuses the model outright.

## Auxiliary slots

Each slot has its own weights and a **sufficient quality** `sat`: the quality used is `min(Q, sat)`, so beyond it the cheaper model wins. Each slot gets a **fallback chain**. First come the **twins** of the incumbent: the same model (free and paid are kept apart) at the other enabled providers, only when their prices are exactly the same (a promotion or any other price difference makes it another offer, not a fallback). Then a **fallback** from another publisher: a paid model when the incumbent is free and a free one when it is paid, so a quota or credit limit on one side does not leave the slot without a model. When no model of the opposite kind is eligible (for example `approval` and `mcp` never use free models), it is an equivalent model from another publisher. The `sat` defaults are hand-picked, not measured.

## Equivalence

Model A rules out B only if A is at least as good and as cheap, and either the quality gap is notable (more than 3.5 points) or B costs more than 25% more. Otherwise they are equivalent.

## Data

| File | Content |
|---|---|
| `data/llmstats.json` | LLM Stats scores, not versioned (the daily workflow publishes it as a run artifact, `refresh-scores` and `refresh` download it), rewritten by CI or by `refresh-scores`: `models` with `id`, `name`, `ratings` (the `conservative_rating` of every category the API gives), `evaluated` (benchmarks behind each rating) and `seen` (date of the last read), plus `unrated`, the models read with no general rating and the date they were read. It mirrors the API's own model list, so it holds every rated model. The 13 columns below are chosen when the file is read (`catalog.pick_categories`), so a new column needs no API call. The older text format `name\|score\|reasoning\|coding\|agents\|math\|search\|writing\|vision\|tools\|longctx\|finance\|legal\|health` is still read. Input of `refresh`. |
| `data/data-<provider>.json` (`data-nous.json`, `data-openrouter.json`) | Built data, not versioned: scored models with price, capabilities, context length, plus the build date, the counted funnel and `unrated`, the models the catalog serves that the scores file does not rate — with their prices and capabilities, so the page can list them: they are never incumbents. |
| `data/nous.json`, `data/openrouter.json` | Downloaded catalogs (not versioned). |

Calculations read only `data*.json`: after `refresh`, reload the page to see the new data. The page's *Refresh catalog* button runs the same rebuild on the selected providers and re-renders itself. Scores are only fetched on request: `refresh-scores` (LLM Stats API, key in `.env`) first takes the last generation the CI pushed — its run artifact, whatever became of the commit — then rewrites `llmstats.json` — for the models it already holds, the top 50 of the general ranking, and every model the data files report as `unrated`, least recently read first, as far as the plan's daily calls go — or replace it by hand, then run `refresh`.

## Limits

- Several indices (Math, Search, Long Ctx, Finance, Legal, Health) are missing for many models; Finance, Legal and Health are often almost identical for one model.
- Scores published by the labs depend on their own evaluation choices.
- Nothing here validates the choice on your own tasks.
- The Preference axis uses the overall score as a proxy: LLM Stats publishes no arena ranking.
- Models without a score cannot be incumbents.

## Credits

Scores: [LLM Stats](https://llm-stats.com), methodology at <https://llm-stats.com/methodology/llm-stats-score>. Prices: the Nous portal and the OpenRouter API; for Anthropic, OpenAI, Mistral, Google and OpenCode, the [models.dev](https://models.dev) catalog.
