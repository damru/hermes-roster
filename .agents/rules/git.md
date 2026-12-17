---
description: Commit, branch and push conventions
---

# Git

- Conventional Commits: `<type>(<scope>): <subject>`, imperative, lower case, 72 characters at most
- One concern per commit; the tests pass on each commit
- Branches: Conventional Branch (`feature/...`, `bugfix/...`, `chore/...`)
- Never push without the user asking
- Do not commit `data/roster-weights*.json` (nor a `.roster/` folder), `data/live.json`, `data/serve.*` (see `.gitignore`)
- A remote URL carries no credential: SSH (`git@github.com:owner/repo.git`), or HTTPS with a credential helper. A token pasted into `origin` sits in plaintext in `.git/config` and leaks through any `git remote -v`
- When a remote has to be inspected, redact it: `git config --get remote.origin.url | sed -E 's#(https://[^:]+:)[^@]+@#\1***@#'`
- Never print a token, a key or a secret in a command output, a commit, or a document
