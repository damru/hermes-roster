<!--
  ╔═══════════════════════════════╗
  ║    Hermes Roster — Pull Request    ║
  ╚═══════════════════════════════╝

  PR title must follow Conventional Commits:
  feat(scope): description  |  fix(scope): description  |  docs: …
  The title also drives the release-notes label (conventional-labels).
-->

## 🔍 Background

<!--
  What drives this change? Link the source of truth so reviewers understand
  the *why* before reading the diff.
-->

| Reference | Link |
|---|---|
| Issue / request | _link or quote_ |
| Docs | `docs/user/` · `docs/project/` |

---

## 📦 Backlog

<!--
  Hermes Roster tracks no Epic/Story system: name the issue or request this
  addresses, or state why none applies (chore, tooling, hotfix).
-->

- _issue, request, or why none_

## 🛠️ Implementation

<!--
  Summarise the notable implementation choices a reviewer needs to understand
  the diff. Not a tutorial — just the non-obvious decisions.
-->

-
-

## ✔️ Ship criteria

### Code quality
- [ ] PR title follows [Conventional Commits](https://www.conventionalcommits.org/)
- [ ] Python tests pass (`uv run tests/test_packaging.py tests/test_engine.py tests/test_api.py tests/test_scores.py tests/test_cli.py tests/test_ui_texts.py`, lancé fichier par fichier)
- [ ] `actionlint` passes on every workflow touched
- [ ] Visual proof attached when the UI changes (before/after, localized on the modified element)

### Documentation (tick all that changed)
- [ ] `docs/user/cli.md` — command, option or file layout changed
- [ ] `docs/user/ui.md` — screen, control or screenshot changed
- [ ] `docs/user/method.md` — scoring, data sources or calculation changed
- [ ] `docs/project/design.md` — page structure or behaviour changed
- [ ] `docs/project/prd.md` / `architecture.md` — scope, module or route changed
- [ ] screenshots regenerated (`python3 tests/screenshots.py`) when the page changed
- [ ] `README.md` — install or quick-start changed

---

<!-- Indiquer le nom exact des modèles utilisés, ou « Aucun ». -->
<sub>🤖 Implementation : `TBD` ·  🕵 Code review : `TBD`</sub>