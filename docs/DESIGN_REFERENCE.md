# Admin Panel Dashboard — extracted design reference (design-of-record input)

Source: "Admin Panel Dashboard" Figma Community file, extracted via programmatic
inspection of frame node IDs 18:1662, 21:2139, 21:7720, 21:6583, 22:9235,
22:9500, 22:10802, 24:2101, 25:7163, 25:7381 (values read from Figma, not
estimated from screenshots). Adaptation decisions are marked **[adaptation]**.

## License and attribution

- Creator identified 2026-12-26: **Majid Valizadeh (@majidvz)** — Figma Community
  file https://www.figma.com/community/file/1372994776309654608 . Community
  files are generally published under CC BY 4.0 (adaptation and commercial use
  permitted with attribution); the per-file license string is client-rendered
  and remains unconfirmed — confirm from the file page before any distribution
  that carries the panel's UI, and attribute this file as the visual-language
  reference regardless. **[adaptation]** Do not copy the reference's customer-management
  content, branding, illustrations or account system.
- Typeface: the reference uses **Neue Montreal** (Pangram Pangram — free-to-try
  does not grant embedding/redistribution rights). **[adaptation]** Use
  **Inter** (SIL OFL) as the replacement, with the native Windows monospace
  fallback for paths, ports, identifiers and technical output.

## Extracted tokens

### Colors

| Token | Value | Use |
| --- | --- | --- |
| sidebar-bg | #212529 | sidebar background |
| nav-active-bg | #343A40 | selected navigation item |
| secondary-dark | #495057 | secondary dark surfaces |
| text-muted | #6C757D | muted text |
| placeholder | #ADB5BD | placeholder text |
| surface-disabled | #E9ECEF | disabled surfaces |
| app-bg | #F8F9FA | page background |
| surface | #FFFFFF | content surfaces |
| primary | #0057FC | primary actions / focus |
| status-positive | #56BA28 | positive indicators |
| status-error | #FF1F25 | error indicators |

**[adaptation]** Accessible semantic *text* colors introduced for small text on
white (the reference's bright green/red fail contrast at small sizes):
`status-positive-text #2F6B1D`, `status-error-text #A82022`, plus
`border #DEE2E6` for card/separator borders.

### Typography (adapted compact scale, Inter)

| Role | Size / weight | Line height |
| --- | --- | --- |
| Page title | 28 px / 500 | 36 px |
| State heading | 24 px / 500 | 32 px |
| Section heading | 18 px / 500 | 26 px |
| Card heading | 16 px / 500 | 24 px |
| Navigation, labels, buttons | 14 px / 500 | 24 px (buttons 20) |
| Body | 14 px / 400 | 22 px |
| Table heading | 13 px / 500 | 20 px |
| Helper text | 12 px / 400 | 18 px |

Reference used Neue Montreal at 46/38/24/16/14/12 px with generous line
heights; the compact scale preserves the hierarchy for a small utility.
**[adaptation]**

### Layout (reference 1440×1024 → **[adaptation]** 1200×800, min 900×600)

| Property | Adapted value |
| --- | --- |
| Expanded sidebar | 208 px |
| Collapsed sidebar | 64 px |
| Top header | 56 px |
| Main padding | 24 px |
| Card padding | 16 px |
| Card/section gaps | 16–24 px |
| Button/input height | 40 px |
| Button group gap | 8 px |

### Spacing scale and radii

Spacing: 4, 8, 12, 16, 24, 32, 40, 48, 64 px (the reference uses multiples of
eight). Radii: 2 px small elements, 4 px progress bars, 6 px cards/inputs/
buttons, 8 px sidebar items. No pills, no exaggerated rounding.

## Component conventions (extracted)

- **Sidebar**: full-height charcoal; icon+text items; selected item = lighter
  charcoal (#343A40, 8 px radius), never a bright accent block; expanded and
  collapsed states explicitly designed.
- **Buttons**: solid blue primary; outlined secondary; muted disabled;
  right-aligned groups with 8 px gaps; 40 px height.
- **Tables**: compact typography, alternating neutral row surfaces, medium-weight
  column headings, search/filter row, pagination or bounded records, row
  actions, small status dots **with text**.
- **Forms**: stacked label/input/helper; blue focus borders; required markers;
  two-column layout with a supporting side panel.
- **States**: the application shell is preserved; only the content area changes
  (empty, error, in-progress, confirmation all keep the shell).

## Status vocabulary (project-mapped)

Verified · Connected · Configured · Disconnected · Unavailable · Unknown ·
Checking · Qualified · Limited · Unsupported · In progress · Failed ·
Unresolved. Never color-only; always dot + text. A configured local client is
not necessarily connected or active.
