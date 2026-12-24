# Project documentation

What this repository is for, and what it must stay true to. Read these before changing behaviour, the interface, or the way data reaches Hermes; the user set ([../user/README.md](../user/README.md)) describes the same tool from the outside and must stay in agreement.

| Document | Answers |
|---|---|
| [Product requirements](prd.md) | why the app exists, who it is for, what it must do, what it refuses to do, and what it will not become |
| [Design system](design.md) | the interface: colour roles, type scale, spacing, component contracts, themes, the pre-ship checklist |
| [Architecture](architecture.md) | how it is built: modules and their boundaries, the data pipeline, the write path into Hermes, the autopilot process, the local API, adding a provider |

## Where the rest lives

- `AGENTS.md`, at the root: the map of the repository, its invariants, the commands that verify it. It is the entry point for anyone — human or agent — changing code.
- `.agents/rules/`: one file per concern (documentation, code, page, Hermes safety), with the rule applied to each.
- `README.md`, at the root: the user-facing pitch, a quick start, and links into the user set.

## The rule that keeps these three true

A behaviour change moves every surface that describes it in the same commit: the code, the user document that explains it, the project document that constrains it, and the page text that shows it. Drift between the three is a bug, not a stale detail.
