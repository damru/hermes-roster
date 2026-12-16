---
description: Commit, branch and push conventions
---

# Git

- Conventional Commits: `<type>(<scope>): <subject>`, imperative, lower case, 72 characters at most
- One concern per commit; the tests pass on each commit
- Branches: Conventional Branch (`feature/...`, `bugfix/...`, `chore/...`)
- Never push without the user asking
- Do not commit `data/roster-weights*.json` (nor a `.roster/` folder), `data/live.json`, `data/serve.*` (see `.gitignore`)
