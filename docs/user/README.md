# User documentation

Everything you need to run Hermes Roster: get the scores, compute a plan, write it into Hermes, and keep it up to date. One engine, two front ends — pick one and stay in it, or mix them; they read and write the same files.

| Document | Read it when |
|---|---|
| [Command line](cli.md) | you want a script, a schedule without cron, or a plan printed in a terminal. Starts with the whole onboarding in commands. |
| [The page](ui.md) | you want to see the candidates, move a weight and watch the incumbents follow. Starts with the whole onboarding in clicks. Screenshots throughout. |
| [Method](method.md) | you want to know how a model is chosen: the seven axes, the score, prices, aliases, the minimum gap, where the data comes from and what it cannot tell you. |

Both onboardings need the same two things first: the plugin installed in Hermes, and a **free LLM Stats API key** of your own — the scores file is never shipped, because the Community plan forbids redistributing it.

## The screenshots

`img/` holds renders of the real page, captured by `tests/screenshots.py`, which plays the part of the Hermes tab around it. They are not drawings and not mock-ups, so a page change is followed by re-running the script rather than by editing a picture.

They are rendered against a **throw-away Hermes home**, never against a real install: the page shows the profile's description and the profile list, and none of that belongs in published documentation. The recipe is the whole setup:

```bash
# a neutral first-run home: one empty alias map, minimal weights, no key, your data files
export HERMES_HOME=/tmp/roster-demo/hermes XDG_DATA_HOME=/tmp/roster-demo/xdg
mkdir -p "$HERMES_HOME" "$XDG_DATA_HOME/hermes-roster"
printf '# Hermes Agent configuration\nmodel_aliases: {}\n' > "$HERMES_HOME/config.yaml"
cp ~/.local/share/hermes-roster/{llmstats,data-nous}.json "$XDG_DATA_HOME/hermes-roster/"
printf '{"version": 2, "delta": 3.5, "providers": ["nous"]}\n' > "$XDG_DATA_HOME/hermes-roster/roster-weights.json"

# the onboarding banner shows only without a key, the other views are captured with one (any value: nothing is fetched)
python3 tests/screenshots.py --only onboarding
LLMSTATS_API_KEY=unused python3 tests/screenshots.py --width 1600 --height 1050
```

The save dialog is captured after one real `update --apply` into that home, with two alias models edited back to older ones: the diff then shows a handful of changes instead of the sixty-six of a first write. It needs Chromium, Chrome or Edge (`--browser PATH`), nothing else. Re-running the script on an unchanged page reproduces the committed files byte for byte.

Project-side documents (requirements, design system, architecture): [../project/README.md](../project/README.md).
