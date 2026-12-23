# Page-builder contract (Batch 11, static design artifact)

Each page is ONE standalone `.html` file next to `styles.css`, using the exact
shell below (only the `active` class moves; `<title>` and `<main>` content
change). No JavaScript. No external assets. Unicode glyphs for icons.

## Shell

```html
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>PAGE — FL Studio Plugin Pro</title>
<link rel="stylesheet" href="styles.css">
</head>
<body>
<div class="shell">
  <aside class="sidebar">
    <div class="brand">FL Studio Plugin Pro</div>
    <nav>
      <a href="overview.html"><span class="icon">⌂</span>Overview</a>
      <a href="connections.html"><span class="icon">⇄</span>Connections</a>
      <a href="capabilities.html"><span class="icon">☰</span>Capabilities</a>
      <a href="activity.html"><span class="icon">◷</span>Activity</a>
      <a href="settings.html"><span class="icon">⚙</span>Settings</a>
    </nav>
  </aside>
  <div class="content">
    <div class="header">
      <span class="status muted"><span class="dot"></span>Not detected</span>
      <button class="btn ghost" type="button">Refresh</button>
      <button class="btn ghost" type="button">Diagnostics</button>
    </div>
    <main class="main">
      <!-- page content -->
    </main>
  </div>
</div>
</body>
</html>
```

## Content rules (docs/DESIGN.md + DESIGN_REFERENCE.md binding)

1. Values are REPRESENTATIVE DETECTED-STYLE samples of what the real backend
   yields (docs/DESIGN.md "Real backend state per page"). Where a live session
   would be required, show `Not detected` / `Unknown` / `Awaiting verification`
   — never a fabricated successful connection, project name or activity row
   presented as detected. Design-sample data must sit under a visible
   `.state-note` (e.g. "Design sample values — runtime shows detected state").
2. Status vocabulary is fixed: Verified, Connected, Configured, Disconnected,
   Unavailable, Unknown, Checking, Qualified, Limited, Unsupported, In
   progress, Failed, Unresolved. Always dot + text (`.status ok/err/warn/muted`).
3. Paths, ports, IDs render in `.path` or `.mono`; long paths truncate with a
   `title` attribute and a full-value disclosure line.
4. No credentials. Credential state is the text "Protected credential stored".
5. Buttons are static (`type="button"`); primary = `btn primary`; destructive =
   `btn danger`; unavailable actions use `disabled` + helper explaining why.
6. State-variant pages open `<main>` with a `.variant-label` naming the
   simulated condition (e.g. "State variant — Connections / Disconnected (FL
   closed): design annotation, not a runtime state").
7. Use only classes defined in `styles.css` (shell, card, card-grid, row,
   status, btn, actions, table, field/helper, mono/path, banner, empty,
   state-note, variant-label) — if you need a structure the stylesheet does
   not cover, compose it from existing classes.
8. Line budget: each page ≤ 220 lines.
