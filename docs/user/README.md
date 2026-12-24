# User documentation

Everything you need to run Hermes Roster: get the scores, compute a plan, write it into Hermes, and keep it up to date. One engine, two front ends — pick one and stay in it, or mix them; they read and write the same files.

| Document | Read it when |
|---|---|
| [Command line](cli.md) | you want a script, a cron-free schedule, or a plan printed in a terminal. Starts with the whole onboarding in commands. |
| [The page](ui.md) | you want to see the candidates, move a weight and watch the incumbents follow. Starts with the whole onboarding in clicks. Screenshots throughout. |
| [Method](method.md) | you want to know how a model is chosen: the seven axes, the score, prices, aliases, the minimum gap, where the data comes from and what it cannot tell you. |

Both onboardings need the same two things first: a clone (or the package), and a **free LLM Stats API key** of your own — the scores file is never shipped, because the Community plan forbids redistributing it.

## The screenshots

`img/` holds renders of the real page, taken from a running server. They are not drawings and not mock-ups: every image is captured by `tests/screenshots.py` from the HTML the app serves, so a page change is followed by re-running the script rather than by editing a picture.

They are rendered against a **throw-away Hermes home**, never against a real install: the page shows the profile's description and the profile list, and none of that belongs in published documentation. The recipe is the whole setup:

```bash
# a neutral first-run home: one empty alias map, minimal weights, no key
mkdir -p /tmp/roster-demo/hermes
printf '# Hermes Agent configuration\nmodel_aliases: {}\n' > /tmp/roster-demo/hermes/config.yaml
printf '{"version": 2, "delta": 3.5, "providers": ["nous"]}\n' > /tmp/roster-demo/roster-weights.json
: > /tmp/roster-demo/empty.env

# the documented views, data files of the clone, autopilot off
uv run roster serve --port 8766 --hermes-home /tmp/roster-demo/hermes --weights /tmp/roster-demo/roster-weights.json
python3 tests/screenshots.py --url http://127.0.0.1:8766/ --width 1600 --height 1050

# the onboarding banner: a second server whose .env holds no key
ROSTER_ENV=/tmp/roster-demo/empty.env uv run roster serve --port 8767 --hermes-home /tmp/roster-demo/hermes --weights /tmp/roster-demo/roster-weights.json
python3 tests/screenshots.py --url http://127.0.0.1:8767/ --only onboarding
```

The save dialog is captured after one real `update --apply` into that home, with two alias models edited back to older ones: the diff then shows a handful of changes instead of the sixty-six of a first write. Chromium must be installed, nothing else. Re-running the script on an unchanged page reproduces the committed files byte for byte.

Project-side documents (requirements, design system, architecture): [../project/README.md](../project/README.md).
