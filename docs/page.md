# The web page

Start it with `python src/roster.py serve`, then open <http://127.0.0.1:8765> (`--port` to change it). It only listens on your machine.

## Top bar (always visible)

- **Min. gap**: the minimum quality gap, in LLM Stats points, between the incumbents of two neighbouring aliases (None, 2, 3.5, 5). Bigger gap = more distinct aliases.
- **Providers**: which catalogs compete. They add up: all their models are candidates together, each with its own price. Only tick providers whose key Hermes has, otherwise a written model would be unusable.
- **Highlighted profile**: the profile shown in the tiles, the scatter plot and the incumbents.
- **Reset all**: back to the default weights, slots and aliases.
- **Save**: opens the write-to-Hermes modal (below).

## Weights

Pick a profile or an auxiliary slot, then shape its weights:

- Drag a point on the **radar** or use the **sliders**. The other axes share the remainder, so the weights always sum to 1.
- The eight axes: Reasoning, Preference, Coding, Agents & tools, Vision, Long context, Domains, and **Economy** (price). More Economy means cheaper winners.
- The dashed outline is the default value; a modified entity is flagged *custom* in the tables.
- On a phone, the panel slides up from the bottom; close it with the cross.

The bar at the bottom of the panel:

| Button | Action |
|---|---|
| **Import** | Load a weights file, or a `profiles` file (see [cli.md](cli.md)). |
| **Export** | Download the whole configuration as `roster-weights.json`. |
| **Copy** | Copy the configuration JSON to the clipboard. |
| **▾ next to Copy** | Copy the weights of the entity you are editing to one or several other profiles or slots. |
| **Save** | Same as the top-bar Save. |

Everything you change is saved automatically to the weights file (`data/roster-weights.json` by default). This file belongs to Roster; Hermes is untouched until you write.

## Reading the results

- **Quality versus cost**: each point is a model, bands are aliases, circled points are the incumbents of the highlighted profile. `Ctrl` + wheel or the `+` / `−` buttons zoom, drag pans, double-click resets.
- **Incumbents**: one row per profile, one column per alias; and one row per auxiliary slot with its fallback model.
- **Aliases**: set each alias's quality floor, add one (e.g. `tiny` from 30) or delete one. `free` picks the best free model.
- **Slots**: add or remove the `auxiliary.<slot>` entries Roster manages.
- **Method and data** (folded): sources, formulas, parameters, limits, and the date of the data.

## Save modal: writing to Hermes

1. **Save** opens a modal and computes the preview.
2. **Target**: tick the profiles to write, or *All*. The preview updates.
3. The list shows `[profile] key: old -> new` for every setting that would change. *Nothing to change* disables the button.
4. **Write to Hermes** backs up each `config.yaml` (`config.yaml.roster.bak-<timestamp>`), writes through `hermes config set`, shows progress, then one toast per modified file (path and backup).

Roster writes `model_aliases.<alias>.{model,provider}` and `auxiliary.<slot>.{model,provider,fallback_chain}`. An alias you removed in Roster is not deleted from Hermes.

If the write fails, the toast and the status line show Hermes's own error; files already written keep their backup.
