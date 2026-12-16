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
