---
description: The single-file web page, its themes, its text and what stays in Python
paths: "src/hermes_roster/roster.html,desktop/plugin.js,tests/uitest13.js"
---

# Web page

- One file, `src/hermes_roster/roster.html`; no build step, no framework
- The page displays; Python computes (`/api/bundle`); do not port engine logic to JS
- The page runs in a sandboxed frame: no `fetch`, storage, popup or clipboard; it talks to its parent (`docs/project/architecture.md`, Inside Hermes)
- UI text in English
- Colours come from the CSS variables of `:root`
- In dialogs and menus use `--surface` and `--ink`; `--paper` and fixed hex colours stay light in dark mode
- Check a visual change in both themes
- Keep LLM Stats attribution and the link in the footer (required for public display)
- `node tests/uitest13.js` exits 0
- `docs/project/design.md` is the authority for tokens, type, spacing and component rules: read it before adding or changing a component, and keep it true when a rule changes
- Tokens only: no literal colour, no undefined variable; a state that is off is drawn with the same tokens as the rest (see the design system, not a local exception)
- Labels stay visible everywhere except the icon-only top bar below 560px, and then with an `aria-label`
- Prices shown to the user are the input and output prices per million tokens; the blended cost is a computation detail, kept to the chart axis and the data table
- Verify the rendered result, not the declaration: read the computed style of the element in the page (and the class or attribute it depends on), because a rule can match and still not paint
- A visual proof is taken on the changed element, in both themes when colour is involved: `python3 tests/screenshots.py --only NAME --out DIR`
- Backend-page sync, absolute: when a change alters an endpoint, a `/api/state` field, a flag, a default, a file layout or a behaviour the page describes, the matching text in `roster.html` is updated or removed in the same commit. Drift between code and page text is a bug.
- `tests/test_ui_texts.py` enforces the mechanical part in CI: no dead pre-packaging paths in the page, docs or rules, no non-English UI text.