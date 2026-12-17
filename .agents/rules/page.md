---
description: The single-file web page: themes, text and what stays in Python
paths: "src/roster.html,tests/uitest13.js"
---

# Web page

- One file, `src/roster.html`; no build step, no framework
- The page displays; Python computes (`/api/bundle`); do not port engine logic to JS
- UI text in English
- Colours come from the CSS variables of `:root`
- In dialogs and menus use `--surface` and `--ink`; `--paper` and fixed hex colours stay light in dark mode
- Check a visual change in both themes
- Keep LLM Stats attribution and the link in the footer (required for public display)
- `tests/uitest13.js` must show no `ERR`
- `docs/DESIGN.md` is the authority for tokens, type, spacing and component rules: read it before adding or changing a component, and keep it true when a rule changes
- Tokens only: no literal colour, no undefined variable; a state that is off is drawn with the same tokens as the rest (see the design system, not a local exception)
- Labels stay visible everywhere except the icon-only top bar below 560px, and then with an `aria-label`
- Prices shown to the user are the input and output prices per million tokens; the blended cost is a computation detail, kept to the chart axis and the data table
- Verify the rendered result, not the declaration: read the computed style of the element in the page (and the class or attribute it depends on), because a rule can match and still not paint
- A visual proof is taken on the changed element, in both themes when colour is involved; if the browser driver times out, `chromium --headless --screenshot=... --window-size=... URL` still works
