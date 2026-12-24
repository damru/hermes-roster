# Design system

Rules for every change to the interface. Tokens first, then components, then the states and the themes. If a value is not a token, it is a bug: add the token or use an existing one.

## 1. Tokens

Colour is a role, not a decoration. Use the token that names the role; never a literal colour.

| Token | Role | Light | Dark |
|---|---|---|---|
| `--bg` | page background | `#0000f2` | `#19192f` |
| `--surface` | cards, panels, menus, dialogs | `#f2f2f2` | `#232347` |
| `--soft` | fields, hover fill, subtle blocks | `#e3e3f4` | `#2c2c58` |
| `--idle` | inactive block fill | `#ececf8` | `#282850` |
| `--ink` | text and borders on `--surface` | `#14143a` | `#f2f2f2` |
| `--head-ink` | section headings | `#000091` | `#f2f2f2` |
| `--muted` | secondary text, captions, metadata | `#5a5a80` | `#a9a9d6` |
| `--line` | structural separators | `#cdcde8` | `#34346a` |
| `--line-strong` | interactive edges, field borders | `#a6a6d8` | `#46468a` |
| `--accent` | the action colour: primary button, active control, selection | `#0000f2` | `#f2f2f2` |
| `--accent-ink` | text and knobs on `--accent` | `#f2f2f2` | `#0000f2` |
| `--accent-soft` | tinted surface for accents | `#dcdcff` | `#2f2f78` |
| `--mark` | focus ring, highlight | `#0000f2` | `#9a9aff` |
| `--paper` | light fill for an inverted control on the coloured band (never a card) | `#f2f2f2` | `#f2f2f2` |
| `--on-paper` | text on a `--paper` fill | `#14143a` | `#19192f` |
| `--on-bg` | text on the page background | `#f2f2f2` | `#f2f2f2` |
| `--on-bg-muted` | labels on the page background | `#c9caff` | `#a9a9d6` |
| `--on-bg-soft` | control fill on the page background | `rgba(242,242,242,.14)` | `rgba(242,242,242,.1)` |
| `--on-bg-line` | control border on the page background | `rgba(242,242,242,.32)` | `rgba(242,242,242,.25)` |
| `--good` / `--good-soft` | positive: saved, within budget, healthy | `#0b6b3a` / `#d8f0e2` | `#7ee2b0` / `#143324` |
| `--free` / `--free-soft` | negative and free offers: errors, destructive actions | `#c8402b` / `#ffe4df` | `#ff8a73` / `#3a1f1a` |
| `--warn` | caution: promotion, quota, temporary | `#8a4a00` | `#e0a84a` |
| `--link` | inline links | `#0000c0` | `#a9a9ff` |
| `--tip-bg` / `--tip-fg` / `--tip-line` | tooltips and popovers | `#0a0a33` / `#f2f2f2` / `#4a4ad0` | `#f2f2f2` / `#14143a` / `#a6a6d8` |
| `--t-frontier` … `--t-small` | quality tiers, in order | `#0b4f87` … `#c3dcee` | `#cfe6f8` … `#2c5f87` |

Rules

- Text on the page background uses the `--on-bg*` family. Text on a card uses `--ink` and `--muted`. Never mix the two.
- `--accent` marks **the** action or the **active** state of a control. One primary action per view.
- `--good` and `--free` carry meaning, never decoration. A status that is neither gets `--muted`.
- Tier colours (`--t-*`) are reserved for quality tiers and always come with the tier name.
- Literal colours are allowed in two places only: translucent layers (`rgba(…)` for scrims, shadows and hover overlays) and the diff highlights.
- An **inverted control** sits on the coloured band with a light fill: `--paper` background, `--bg` or `--on-paper` text. Never `--ink` on `--paper`, never `--accent` on `--accent`.
- Any other token present in the sheet but absent from the table above is legacy: do not extend its use.

## 2. Typography

- Body: `--font` (Mona Sans), 14px / 1.6. Long help text up to 80 characters per line (`ch`).
- Headings: `--head` (Oswald), weight 200–300. Page title `clamp(44px,8vw,88px)/1` with `-0.5px` tracking; section titles 30px / 1.15.
- Numbers, identifiers, file paths, logs: `--mono` (IBM Plex Mono), 11.5–13px.
- Labels above controls: 11px, weight 500, uppercase, `0.09em` tracking, `--on-bg-muted` on the page background and `--muted` on a card.
- Buttons: 12.5px, weight 500, uppercase, `0.06em`. Menu items and prose links drop the uppercase.
- Table headers: 11px uppercase `0.08em` `--muted`. Table cells: 13.5px.
- Chips: 11px uppercase, `0.06em`.
- Cap prose: a paragraph longer than three lines in a dialog belongs in a help tooltip or the documentation.

## 3. Space, border, radius, elevation

- Page: content column max 1120px, padding 28px top and sides, 64px bottom.
- Cards: padding 22px, 20px between cards. Compact dialogs: 10–12px.
- Gaps: 6–10px inside a control row, 8px between buttons, 9–10px between form rows.
- Border: 1px. `--line` for structure (card edge, table row, divider), `--line-strong` for interactive edges (field, menu, dialog).
- Radius: 2px is the default (buttons, cards, menus, chips, tooltips, table cards). 4px for compact fields. 6px for a compact dialog shell. 10px for a modal card. 999px for pills and switches.
- Elevation: one shadow for menus and popovers (`0 8px 28px rgba(0,0,0,.3)`), one for modal cards (`0 12px 40px rgba(0,0,0,.3)`). Nothing else casts a shadow.
- Motion: 150ms ease for a state change on a control. No entrance animation, no decorative motion.

## 4. Layout and breakpoints

- At ≥1260px the weights panel is docked permanently (the body reserves 412px on the right) and the Profile card's *Edit weights* button is hidden there — it exists only for the overlay/sheet modes below 1260px. An icon-only refresh button rides the Profile title line (rediscover profiles from disk without reloading — no text label next to the title); the selector sits in the card's action row with the profile description (same `.wsub` quote box as the weights panel) directly under it, and the chart's axes are explained in its legend paragraph, not in a title helper. *Edit weights* hides whenever the panel is open (`body.wopen`), docked or sheet — it exists only to open a closed panel.

- 1260px and up: side panel visible, content keeps its column.
- 760px and below: single column; the editor panels stack.
- 560px and below: the top control bar goes icon-only (see 5.1).
- A control row wraps before it shrinks below its content width. Never truncate a label to make a row fit; wrap or move to a menu.

## 5. Components

### 5.1 Buttons

- **Default**: transparent fill, 1px `--ink` border, `--ink` text, 2px radius. Hover: `--soft` fill.
- **Primary**: `--accent` fill, `--accent-ink` text, `--accent` border. One per view. Hover: same fill, brightness 0.93.
- **Tertiary**: no border, underline, `--ink` text, for reversible or secondary affordances inside a panel.
- **Destructive**: `--free` for text and border. Never a filled destructive button.
- **Menu item**: no border, left-aligned, label always visible, 13.5px, hover `--soft`.
- **Icon-only**: allowed **only** in the top control bar at 560px and below, and only for an action whose icon is unambiguous. In that mode the button is square (`padding: 10px 12px`), the icon margin is reset, and an `aria-label` is mandatory. Everywhere else — menus, dialogs, tables, cards — the label stays visible.
- Disabled: `opacity: .45`, cursor default, no hover fill.

### 5.2 Fields

- Background `--soft`, border 1px `--line-strong`, radius 2px (in a card) or 4px (in a compact dialog), text `--ink`, 13px.
- A unit or a range hint sits outside the field in `--muted`, 12px, never inside.
- Two controls that carry the same value in two forms are joined by a muted mono glyph (`=`), so the row reads as one value.

### 5.3 Switch

- Track 34×19, radius 999px, 1px border. Thumb 13px, 2px inset.
- **Off**: transparent track, `--line-strong` border, thumb `color-mix(in srgb, var(--ink) 60%, var(--line-strong))` — visible, muted.
- **On**: track `--accent`, border `--accent`, thumb `--surface` — the surface shows through as a hole.
- 150ms on transform and colour. `role="switch"`, label or `aria-label` required. The visual state follows a class set by script, not only the `:checked` pseudo-class.

### 5.4 Dialogs

- **Compact**: 340px wide (92vw on a phone), header with title and close, body in a two-column grid (label column, control column), one-line status in mono `--muted`, footer with Cancel (default) and Apply (primary). No explanation paragraph: it belongs in a `?` tooltip.
- **Standard**: modal card, 10px radius, content up to 720px, same footer rule.
- Both close on Escape and on a click outside. The close control is the `×` glyph in the header, never a second Cancel.

### 5.5 Menus and multi-selects

- Anchored to their trigger, `--surface`, 1px `--line-strong`, 2px radius, 6px padding, elevation shadow. Groups inside a menu open with a non-selectable small-caps heading centred on its own 1px `--line` rule (label riding the separator line) — never by suffixes in the labels.
- Entries keep their labels, 13.5px, hover `--soft`. A checkbox list is preferred over a native multi-select when the list is short and the choice is a set, with an `all` / `none` shortcut in the list header.

### 5.6 Help

- A 17px circle with `?`, `--soft` fill, `--line` border, `--muted` glyph, `cursor: pointer`. The text lives in `data-tip`; the bubble shows on hover or keyboard focus (`:focus-visible`) — never on plain programmatic focus, so a dialog focusing the `?` when it opens stays clean. One shared mechanism for every helper on the page (preset buttons included): the bubble is `position: fixed`, placed from the trigger's rect by `placeTip` and clamped to the viewport, so it is never clipped by a scrolling ancestor (the weights panel scrolls). Clicking a `?` inside a `<label>` is swallowed (`preventDefault`) so the label's control does not toggle.
- Tooltips use the `--tip-*` trio, max 280px wide, 13px, sentence case, no uppercase.
- A destructive or irreversible action states its consequence in the button label or the confirmation, not only in a tooltip.

### 5.7 Status, chips, tables

- **Status line**: one line, monospace, 11.5px, `--muted`, ellipsis on overflow, the full text in `title`. Error state: `--free`.
- **Chip**: 11px uppercase, `--soft` by default; `good`, `free`, `warn`, `accent` variants take their tinted pair.
- **Table**: header 11px uppercase `--muted`, cells 13.5px, 1px `--line` row separators, numbers in mono. No zebra stripes, no vertical rules.
- **Incumbent cards** (`.inc`): the graph's selected-point treatment — 2px `--mark` border, `--mark` tinted 10% fill — so a card and its circled scatter point read as the same object; inside, the metadata lines are the table's ticked `.ml` lines (Q/score/price), same indicators in cards and cells.
- **Preset buttons**: small pill `btn` (999px radius, `capitalize`, 11px) with a sprite icon per preset (`i-code`, `i-writer`, `i-search`, `i-chat`, `i-compass`, `i-tag`); the description rides in a floating tip bubble (`data-tip`, tip tokens) on hover/focus — never a paragraph under the row; the pills continue the panel's lead paragraph inline (no separate block, no card) — presets are a shortcut inside the instructions, not a section of their own; icon-only at ≤560px like the header controls.
- **Metadata lines** (`.ml`): stacked mono lines under a model name — one per fact (Profile Q, score, price) — each led by a 5px square in `color-mix(in srgb, var(--mc) 55%, transparent)`: `--accent` for Q, `--warn` for score/fallback, `--good` for price. The tick is the only marker: no label beyond the value's own name, no separator rules between lines.

![Metadata lines in table cells: Profile Q, score and in/out price, one ticked line each](../user/img/models.png)
- **Toast**: transient, top layer, `--tip-bg` / `--tip-fg`, `--free` border for an error, dismisses itself after 8 s and on a click (or Escape when focused): a message the user can drop without waiting.

## 6. States and interaction

- Hover: `--soft` fill on a transparent control, brightness 0.93 on a filled one. Never move or scale an element.
- Focus: `outline: 2px solid var(--mark); outline-offset: 2px` on every focusable element, including the summary of a disclosure and an `svg` with `tabindex`.
- Disabled: opacity, not a colour change.
- A control that writes something durable says what it writes, in its label or its confirmation.

## 7. Themes

- Light is the default; dark applies through `prefers-color-scheme: dark` unless the document is pinned to light.
- Both themes override the same token set. A component never has a theme-specific rule except where this document says so (translucent diff highlights).
- Check every new colour in both themes. A colour that reads well on light and disappears on dark is a defect.
- Contrast: body text at least 4.5:1 against its background, large text and glyphs at least 3:1. When a token fails, fix the token, not the usage.

## 8. Accessibility

- Every icon-only control has an `aria-label`; every toggle is a `role="switch"` with its state.
- Touch targets at least 40×40px.
- Colour never carries a state alone: a state also changes shape, fill, or text.
- `title` or `aria-label` on any control whose effect is not obvious from its label.
- Keyboard order follows the visual order; Escape closes the topmost layer.

## 9. Checklist before shipping an interface change

1. No literal colour, no undefined token.
2. Checked in light **and** dark.
3. Every interactive element has a visible focus state.
4. One primary action per view; destructive actions use `--free` and say what they destroy.
5. Labels visible everywhere except the top bar below 560px, and then with an `aria-label`.
6. Nothing truncated at 390px wide; rows wrap instead.
7. Numbers, identifiers and logs in mono; prose in the body font.
8. Before/after evidence captured on the changed element, in both themes when the change touches colour.
