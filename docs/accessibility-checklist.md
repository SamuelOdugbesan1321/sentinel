# Accessibility checklist (Update 7)

Scope: the Sentinel dashboard (`frontend/`). Tested in Chrome on Windows at 100% browser zoom
(about 1280 CSS px wide at 150% display scaling) on 2026-11-08, dark and light colour scheme.
WCAG 2.1 level AA is used as the reference list. This is a self-check by the author and is **not
a conformance claim or an independent audit**.

Status words: **Measured** = computed by a script; **Checked manually** = done by hand by the
author (see the test log); **Implemented** = built in but not separately tested; **Not tested**.

## Checklist

| # | Requirement (WCAG) | How the dashboard meets it | Status | Evidence |
|---|---|---|---|---|
| 1 | Text contrast 4.5:1 (1.4.3) | Colour tokens for text, muted text, links, badges, header | Measured, light and dark | `docs/contrast-results.md`, `tools/contrast_check.py` |
| 2 | Non-text contrast 3:1 (1.4.11) | Form-control borders use `--control-line`; focus ring and accent colour checked | Measured | same files; card and table borders (about 1.4:1) are decorative and are not claimed |
| 3 | Not colour alone (1.4.1) | Severity, alert status and PSI reading always show a symbol and a word (triangle Critical/Significant, diamond Warning/Moderate, circle Info/Stable; open, half and tick for alert status) | Checked manually | screenshots of Alerts, Rules, Metrics |
| 4 | Keyboard operable (2.1.1) | Skip link, side navigation (Up/Down, Home/End), paging buttons, forms, rule and alert actions, navigation toggle | Checked manually | test log items 1, 2, 3, 8 |
| 5 | Focus visible (2.4.7) | Visible outline on all controls, separate header focus colour | Checked manually; ring colour measured (row 2) | screenshots show the focus ring |
| 6 | Bypass blocks (2.4.1) | "Skip to content" link as the first stop | Checked manually | test log item 1 |
| 7 | Labels and errors (3.3.1, 3.3.2) | Visible labels; per-field error text, `aria-invalid`, `aria-describedby`, focus moves to the first invalid field | Checked manually in the Update 7 rule-form test | Update 7 UI test screenshots |
| 8 | Name, role, value (4.1.2) | ARIA tabs (vertical), `aria-pressed` on trend buttons, `aria-expanded` and `aria-controls` on the toggle, button names that include the rule name and window end | Checked manually with Narrator if test log item 7 says ok | test log item 7 |
| 9 | Status messages (4.1.3) | `role="status"` regions for results, errors and paging ("Showing 1-10 of 93") | Checked manually with Narrator if test log item 7 says ok | test log item 7 |
| 10 | Zoom to 200% (1.4.4) and reflow at 320 CSS px (1.4.10) | Fluid layout; tables scroll inside their own box, the page does not | Checked manually | test log items 4, 5 |
| 11 | Light and dark colour scheme | `prefers-color-scheme` tokens | Measured (both themes) and checked manually | `docs/contrast-results.md`, test log item 6 |
| 12 | Charts have a text alternative | SVG `role="img"` with a text summary, and "Show the values as a table" | Implemented | `frontend/src/MetricsView.jsx` |
| 13 | Page titles (2.4.2) | `document.title` changes with the section | Implemented | `frontend/src/App.jsx` |
| 14 | Reduced motion | Navigation animation is turned off under `prefers-reduced-motion` | Implemented | `frontend/src/App.css` |
| 15 | Target size (2.5.8, WCAG 2.2) | Toggle is 40 px; other controls use normal button padding | Not measured | |

## Manual test log (as reported by the author, 2026-11-08)

| # | Check | Result |
|---|---|---|
| 1 | Skip link is the first Tab stop and moves focus to the content | ok |
| 2 | Side navigation: Up/Down, Home/End, then Tab enters the panel | ok |
| 3 | Paging: Next with Enter keeps focus on the button and changes the page | ok |
| 4 | Zoom 200%: nothing cut off, no page-level horizontal scroll | ok |
| 5 | Zoom 400% (about 320 CSS px): same check | ok |
| 6 | Light colour scheme (emulated in Chrome DevTools): text readable, input borders visible | ok |
| 7 | Narrator: tab names, alert acknowledge message and paging status are announced | ok |
| 8 | Navigation toggle: Tab order, Enter/Space, hidden tabs leave the Tab order, state kept after refresh | ok |

## Known gaps (not claimed)

- No test with other screen readers (NVDA, JAWS, VoiceOver, TalkBack) or with mobile devices.
- Only Chrome on Windows was used; Firefox and Safari were not tested.
- Windows forced-colours (high-contrast) mode was not tested.
- Automated audit: a Lighthouse accessibility run on the Metrics, Alerts and Rules views is recorded in docs/lighthouse-results.md (Update 8). It detects only a subset of problems; axe has not been run. The Audit view added in Update 10 was not part of the Lighthouse run.
- No testing with disabled users.
- Contrast was measured on CSS colour tokens, not on rendered pixels.
- The dashboard has no authentication; the reviewer name is self-declared.