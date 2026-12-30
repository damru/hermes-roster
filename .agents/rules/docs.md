---
description: Every change carries its documentation with it
---

# Documentation

A change is not finished until the document that describes it says the same thing. A doc line that describes the previous behaviour is a bug, not a stale detail.

| The change touches | Update |
|---|---|
| a command, an option, a file schema | `docs/user/cli.md` |
| a screen, a control, a screenshot | `docs/user/ui.md` |
| a formula, a weight, a default, the selection rules | `docs/user/method.md` |
| a token, a type size, a component, a state, an interaction rule | `docs/project/design.md` |
| the scope, a product rule, what the app refuses to do | `docs/project/prd.md` |
| a module, a route, the pipeline, the write path, the contract with Hermes | `docs/project/architecture.md` |
| a feature, the quick start, the highlights | `README.md` |
| the layout, an invariant of the repository, the verification steps | `AGENTS.md` |

- Do it in the same commit as the behaviour, not a follow-up.
- One source of truth per subject: the README summarises and links, `docs/user/` explains to a user, `docs/project/` constrains the code, and the code holds the value. Do not copy a formula or a table into two places.
- A number or a formula written in a document is read from the code, or computed by it, before being written down — never derived by hand.
- When a rule in `docs/project/design.md` and the page disagree, one of them is wrong: fix it in the same commit.
- The screenshots under `docs/user/img/` are renders of the page, never hand-made: after a change to the page, regenerate them with `python3 tests/screenshots.py` rather than editing an image. An image that shows a control the page no longer has is the same bug as a stale sentence.
- The same sync covers the page: a behaviour change updates the code, the doc that describes it and the `roster.html` text that shows it, in the same commit (see `.agents/rules/page.md`); `tests/test_ui_texts.py` guards dead paths and non-English UI text.
- New option, new doc row in the same table; removed option, row removed; a renamed flag leaves no trace of the old name.