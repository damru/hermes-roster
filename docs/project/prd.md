# Product requirements

## The problem

Hermes lets a user name models (`model_aliases`) and give each background task its own model (`auxiliary.<slot>`), per profile. Staffing those positions by hand means reading hundreds of quality scores, comparing hundreds of prices, and starting over whenever a provider changes its catalog. The choice is also invisible: nothing says why a model was picked, and nothing reproduces the same pick next month.

## Who it is for

A Hermes user who runs several profiles, uses more than one provider, and wants the model choice to be a decision they control rather than a hand-maintained list. They are comfortable in a terminal, keep their Hermes config in git or at least care about it, and choose explicitly whether the standalone page runs in the foreground or as a user service.

## What it must do

1. **Elect one model per alias, per auxiliary slot, per profile**, from the provider catalogs and a quality score source.
2. **Let the user weight the axes** (reasoning, preference, coding, agents & tools, vision, long context, domains) and slide quality against price with a single *Economy* weight. A weight change is visible immediately, and the same weights and data always produce the same selection.
3. **Let an alias be a rule, not a level**: a quality floor, optional own weights, a quality cap and price bounds. The default set is a ladder of bands; an alias with floor 0 ranks the whole catalog.
4. **Show the price the user pays** — input and output, per million tokens — not only the blended cost the formula uses.
5. **Write into Hermes safely**: a preview listing every changed setting, a timestamped backup of each `config.yaml` under `<data>/backups/` with a configurable retention, only the settings that differ, a read-back verification, and nothing written when the selection did not change.
6. **Be operable from two front ends over one engine**: the `hermes roster` command for scripting and a tab of the Hermes Webapp and Desktop app for exploring; both read and write the same files, and neither computes anything the other cannot.
7. **Keep the data fresh without a scheduler of its own**: the Hermes gateway rebuilds the data and rewrites the plan at a period the user sets, and the quality scores refresh on their own slower clock. No cron entry, no systemd timer, no agent-scheduled task.
8. **Work offline after the data is fetched**, except for the downloads themselves.
9. **Carry staff keys as elected positions**: a key the user wants Hermes to hold (up to 5 dot-separated segments) is a mother key written at the root of `config.yaml` — Hermes receives `<key>.model` and `.provider`, the model elected for that key's weights like an auxiliary slot (`model` and `cron` have their own target keys, see [cli.md](../user/cli.md#update)).
10. **Keep the standalone page persistent only by explicit choice**: nested `serve.enabled`, `serve.port` and `serve.lan` settings reconcile a restart-proof systemd user unit, with no new command-line options. Disabling the setting removes the unit.

## What it refuses to do

- **Distribute the scores.** The LLM Stats Community plan forbids redistribution: no scores file ships in the repository or an artifact. The user brings a key, or a file in the same format.
- **Write to Hermes without a paper trail.** No silent edit, no write without a backup, no destructive default.
- **Decide from anything but the scores and the prices.** No favourites, no hand-picked exceptions per model, no "latest wins".
- **Refuse a model on quality.** A cap or a weight changes the trade-off; only an explicit cost bound removes a candidate.
- **Pretend to measure what it cannot.** The method document states the limits (uneven index coverage, proxies, hand-picked constants) instead of implying a validation on real tasks.

## Non-goals

- An unmanaged or implicitly enabled page service: Hermes hosts the tab, the commands and the autopilot, and its sign-in protects them. The standalone page has no sign-in and its systemd user unit exists only while `serve.enabled` is true; it is local only unless `serve.lan` or `--lan` is enabled.
- A general model router at request time: the output is configuration, not a proxy.
- Judging models on the user's own tasks: no harness, no evaluation runs.
- Managing anything else in `config.yaml` than `model_aliases`, `auxiliary` and the elected staff keys.
- A second copy of the selection maths in the page: the browser displays what the engine computed.

## Constraints

- The Hermes plugin SDK and no Python package to install: `ruamel.yaml`, for the fast, line-preserving write into `config.yaml`, comes with Hermes; without it the tool still works and falls back to one `hermes config set` per setting.
- The page is a single HTML file, no build step, no framework; its only external asset is the Google Fonts stylesheet, with local fallbacks.
- The upstream score provider may change its API and caps the call rate; the data pipeline has to stay within a daily quota and resume across days.
- The interface rules are in [design.md](design.md); the module boundaries in [architecture.md](architecture.md).
