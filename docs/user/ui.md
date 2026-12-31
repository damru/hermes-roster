# The page

The **Roster** entry of the Hermes sidebar, in the Webapp and the Desktop app; [`hermes roster serve`](cli.md#serve) opens the same page on a port of its own. Everything the command line does, with the candidates in front of you: the incumbents per alias, the chart of every model, and the weights you move while the plan follows.

The same standalone page can stay up as `roster-serve.service` when the nested Hermes setting `serve.enabled` is true. `serve.port` and `serve.lan` configure its listener; turning `enabled` false removes the service. This changes no control on the page: [Command line — serve](cli.md#serve) has the setup and the network warning.

## Onboarding, from the page

1. **Install the plugin**, for a Hermes that has the plugin SDK (checked with 1.1.2):

   ```bash
   hermes plugins install damru/hermes-roster --enable
   hermes gateway restart
   hermes webapp
   ```

   Hermes shows no plugin page until you allow it: in **Hermes Market → Installed**, turn **Roster** on. Updating, removing and every setting: [Install and configure](cli.md#install-and-configure).

2. **Open Roster** in the sidebar. A fresh installation has no scores yet, so the header asks for them:

   ![The onboarding banner: paste the LLM Stats key, or follow the link to get one](img/onboarding.png)

3. **Get a key and paste it there.** *Where do I get one?* opens the page that explains it: create a free [LLM Stats](https://llm-stats.com/developer) account, copy the API key, paste it in the field and click **Save key**. The banner disappears; the key is written to roster's `.env` file (mode 600), which belongs to you alone and is never versioned. `LLMSTATS_API_KEY` set in the environment wins over the file.

4. **Fetch the scores.** Click **Refresh scores** at the bottom of the page. It spends one call per model, at most 45 a minute (over five minutes for a full daily quota), and cannot finish the whole catalog in one day: run it again the next day until the model count in the header stops growing — [Method](method.md#getting-the-scores-yourself) explains the quota. The tables fill in as the data arrives.

5. **Read the plan.** Your Hermes profiles and their `auxiliary` slots are detected on load; each alias shows the model elected for the profile chosen in **Profile**, its in/out price, and the total.

   ![The page: aliases with their incumbents, the chart, and the weights panel on the right](img/dashboard.png)

6. **Tune.** Move a radar point or a slider in the **Weights** panel, or click a preset there. The incumbents follow immediately; the profile is flagged *custom* until you save or revert.

7. **Save, then write to Hermes.** **Save** stores the weights in `<data>/roster-weights.json`; the dialog then lists the changes for the profiles you tick and writes them into `config.yaml`, each file backed up first. Nothing is written to Hermes until you press **Write to Hermes**.

No page wanted? [Command line](cli.md) is the same engine.

## The screen

- **Header**: the model count and data date, and — only while something is missing — the onboarding banner.
- **Control bar**: *Min. gap*, the gap required between two neighbouring aliases; *Providers*, which decide the candidates; then the more-actions menu (import, export, revert all, reset all), **Auto**, and **Save**. In the *Providers* menu, each provider carries a small coral **free** pill: click it to reduce that provider to its free models (its paid ones leave the analysis); the pill takes its soft coral fill only when the option is on; it stays dim at rest, on hover and after a touch. The choice is saved with the weights (`free_only`).
- **Profile** card: the profile selector, its description (`description:` in `profile.yaml`, else the built-in short label), the incumbent per alias as cards, and the chart of the whole catalog behind them.

  ![The chart: every model by effective cost and score, the aliases as bands, the incumbents circled](img/scatter.png)

  Each point is one model, the vertical axis is the LLM Stats score used to rank aliases, the horizontal axis the effective cost the formula uses (`0.75 × input + 0.25 × output`), on a log scale. Bands are the aliases, the dashed line is the best quality reached at increasing cost, and the circled points are the incumbents of the profile on screen. Ctrl + wheel zooms, drag pans, double-click resets.

- **Weights** panel: docked on the right at 1260px and more, a sheet below that, opened by **Edit weights**.

  ![The weights panel: preset pills, the radar, the sliders, and the incumbent per alias](img/weights.png)

- **Tables**: *Incumbents by profile and alias* (one row per profile), *Aliases*, *Auxiliary slots*, *Staff keys*, then *Method and data*, folded, which holds the formulas and the funnel of the catalog.
- **Footer**: the providers in use, the data date, the *Refresh catalog* and *Refresh scores* buttons, the LLM Stats attribution, the app version.

## Tuning the weights

The radar and the sliders edit the same eight weights, for the entity chosen in **Profile** or for the auxiliary slot clicked in its table.

- **Presets** — `default`, `assistant`, `coding`, `intern`, `researcher`, `writer` — sit inline in the panel's instructions. One click sets all eight weights at once; hover for what each one is for.
- **Seven quality axes** weight the quality `Q`; only their ratios matter, so raising them all changes nothing. The eighth, **Economy**, is not a quality axis: at 0 it ranks on quality alone, at 1 on price alone. A weight of 0 removes its axis.
- **Copy** copies the current weights to another profile or slot; **Revert to saved** brings back the weights of the last write to Hermes; **Reset this weight** puts one back to its default.
- The dashed outline on the radar is the default value, so a deviation is visible at a glance.

What each weight measures and how `Q` is computed: [Method](method.md#quality-seven-axes).

## Aliases and slots

An alias is a named rule that picks one model — a `model_aliases.<name>` key in Hermes. The **Aliases** table shows its floor, its bounds, the model it elected and the price. A floor above 0 makes a band of the minimum gap; a floor of 0 makes an open rule over the whole catalog, optionally on its own weights (`balanced` ships that way, with the profile's weights). A quality cap or a price ceiling is set per row: a cap stops rewarding quality, a bound refuses the model outright.

![The aliases table: floor, bounds, the elected model and its price, one row per alias](img/alias.png)

An auxiliary slot is a background task of Hermes (`auxiliary.<name>`) with its own weights and its *sufficient quality*: beyond that level a better model gains nothing and the cheaper one wins. Each slot also gets a fallback chain, so a quota or a credit limit on one provider does not leave the slot without a model.

![The auxiliary slots: one row per slot, with its incumbent, its fallback and its weights](img/auxiliary.png)

Rows are added and removed in place; a removal asks whether the key should also be deleted from the Hermes config: **Remove from config too** deletes it from both, **Keep in config** removes it from the plan only. A key that is not in the configs is removed from the plan only and the page says so; a real config failure keeps it in the plan.

## Staff keys

The **Staff keys** table holds the elected settings: mother keys of 1 to 5 dot-separated segments (`team.review`) written at the root of `config.yaml` as `<key>.model` and `<key>.provider`, next to the aliases and the slots. Hermes receives the model elected for that key's weights — the same mechanics as an auxiliary slot, with the `default` preset by default (click a row to adjust them and its sufficient quality). The key `model` alone receives `model.default` instead: the default model of every new session, flagged with a warning in the table and in the editor. The key `cron` receives the top-level `cron.model` and `cron.model_provider` instead: the model every unpinned scheduled job runs on, independent of the chat model, flagged the same way. A key may not extend another (one key, one position).

Rows are added and removed in place; a removal asks whether the key should also be deleted from the Hermes config, parents included; **Keep in config** removes the key from the plan only, and the key `model` is never deleted from the config: its button stays disabled and `model.default` remains. The row leaves the plan at once and a pending toast follows the config deletion in the background: the row comes back and the page says so when the deletion fails, and the toast confirms once it is done. A key that is not in the configs is removed from the plan only and the page says so.

## Saving and writing to Hermes

Two steps, deliberately.

1. **Save** writes the weights file — `<data>/roster-weights.json`. This is your plan; nothing in Hermes changes.
2. **Write to Hermes** is the dialog **Save** opens: tick the target profiles (or take them all), read the list of changes setting by setting — old value struck through, new value in place — then confirm.

![The save dialog: target profiles, the changes one by one](img/apply.png)

Each `config.yaml` is backed up under `<data>/backups/` before being touched (`config.yaml.roster.bak-<UTC ts>` for the root profile, `profiles/<profile>/…` otherwise), only the settings that differ are written, the write is verified by reading the file back, and the retention (`--backup-keep`, `--backup-max-age`, defaults 10 and no age limit) applies. Restore a previous version with `hermes roster backups` / `hermes roster restore`. *Cancel* or Escape leaves the configs untouched.

## Autopilot

**Auto** turns on a background pass: the model data is rebuilt, the plan is recomputed for every profile and slot, and Hermes is updated with what changed for the ticked profiles — with the page closed, as long as the Hermes gateway runs.

![The autopilot dialog: the switch in the header, the period, the profiles written at each pass](img/autopilot.png)

The switch sits in the dialog header. Pick a period between 15 minutes and 1 day (presets, or any number of minutes), tick the profiles a pass may write, **Apply**. The status line reads `running` when a gateway is there to run the passes, `stopped` otherwise, then the next pass and the last result. The scores keep their own daily clock, so a short period never burns the LLM Stats quota.

The same switch in a terminal: `hermes roster autopilot` ([Command line](cli.md#autopilot)).

## Reading the tables

- **Profile Q** is the quality weighted by the profile's own axes — what the selection uses. **Score** is the overall LLM Stats score, the same for every profile: a model with the best overall score can lose on Profile Q.
- An ↑ or ↓ arrow on an incumbent means the minimum gap moved it up or down; hover it to see the unconstrained choice.
- The model table lists **every** catalog entry: the scored ones first, then the ones LLM Stats does not rate, marked `no score` with their real prices. Those are never candidates.

![The model table: score, alias, in/out prices, effective cost, capabilities and context](img/models.png)

## Keeping the data fresh

![The footer: providers, data date, catalog and scores refresh, attribution, version](img/footer.png)

- **Refresh catalog** downloads the provider catalogs and rebuilds the data from the scores file already on disk.
- **Refresh scores** calls the LLM Stats API (needs the key), then rebuilds. Slow, quota-bound, and the one to run on a fresh install.
- The data date is the date of the last rebuild; the page never fetches anything by itself.

## If something looks wrong

| Symptom | Cause |
|---|---|
| *Roster is unreachable* | the backend half is off: `hermes plugins enable roster`, then `hermes gateway restart`. |
| Every table is empty | no scores: the header banner asks for the key, then *Refresh scores*. |
| A model shows `no score` | LLM Stats does not rate it; it can never be an incumbent. |
| A cell is `–` or "no model inside the bounds" | the alias binds `min_cost` / `max_cost` too tightly for the catalog. |
| A profile is flagged *custom* | its weights differ from the last save; **Revert to saved** undoes it. |
| An alias is missing in Hermes | `update` writes what the plan holds; an alias deleted from the config has to be re-added, or the removed one deleted with `remove`. |
