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

```bash
uv run roster serve                                    # then, in another shell:
python3 tests/screenshots.py                           # all screenshots, into img/
python3 tests/screenshots.py --url http://127.0.0.1:8767/ --only onboarding
```

The onboarding image needs a server that has no key: start a second one with `ROSTER_DATA` on an empty folder (`ROSTER_DATA=/tmp/roster-fresh uv run roster serve --port 8767`) and point `--url` at it. Chromium must be installed, nothing else.

Project-side documents (requirements, design system, architecture): [../project/README.md](../project/README.md).
