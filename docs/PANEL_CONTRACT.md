# Control panel contract (Batch 12 implementation spec)

`flmcp panel` serves the Batch 11 design pages on loopback with REAL values
injected. Smallest implementation: stdlib `http.server` (ThreadingHTTPServer),
bound to `127.0.0.1` on an ephemeral port, system browser opened via
`webbrowser.open`. No pywebview dependency; no background service — the panel
lives while the command runs, Ctrl+C shuts it down. Read-only pages; the only
consequential buttons (tunnel start/stop, doctor) map to the same code paths
the CLI exposes and require a confirm parameter. The deliberate exception is
tunnel start: it never launches anything — it performs precondition reads only
and always answers 409 with the specific missing-operator-step reason (the CLI
`flmcp start` remains the only launch path).

## Modules

- `src/fl_studio_mcp/panel_data.py` — `collect(page: str) -> dict` returning
  the template keys for one page. Every key the templates use MUST come from
  here (single source of the real values).
- `src/fl_studio_mcp/panel_templates/` — the design pages converted to
  templates: `{{key}}` placeholders, `{{key | default}}`-free (defaults live in
  panel_data), one file per route (overview.html, connections.html,
  capabilities.html, activity.html, settings.html). The state variants stay
  static files served verbatim (they are design annotations, not runtime
  states).
- `src/fl_studio_mcp/panel.py` — the server: routes `/{page}.html`, static
  `styles.css`, `/action/<name>` POST endpoints (tunnel-start, tunnel-stop,
  doctor) each gated on `confirm=yes` and re-rendering the page afterward;
  binds `127.0.0.1`, ephemeral port, logs one line to stderr, shuts down on
  Ctrl+C.

## Template data keys (page → keys; values from the real surfaces)

- overview: `fl_status`, `fl_status_class`, `fl_edition`, `fl_pid`,
  `fl_api`, `bridge_status`, `bridge_status_class`, `bridge_protocol`,
  `bridge_version`, `bridge_compat`, `tunnel_status`, `tunnel_status_class`,
  `tunnel_id`, `tunnel_run`, `tunnel_pid`, `tunnel_recovery_note`,
  `project_status`, `project_status_class`, `project_title`, `project_channels`,
  `project_patterns`, `project_mixer`, `operation_status`, `operation_status_class`,
  `operation_name`, `operation_request_id`, `operation_receipt_note`,
  `refreshed_at`, `sample_note` (sample-attachment hint line).
- connections: `stdio_clients` (list of {name, config_path, status,
  status_class}), `tunnel_status`, `tunnel_status_class`, `tunnel_state_note`,
  `tunnel_id`, `tunnel_profile`, `credential_state`, `supervisor_note`,
  `recovery_log_path`, `can_start`, `can_stop` ("1"/"" gating button disabled),
  `sample_note` (sample-attachment hint line).
- capabilities: `capability_rows` (list of {family, capability, qualification,
  qualification_class, restriction, dependencies, limitations}) — sourced from
  the recorded inventory (LIMITATIONS/CAPABILITIES), the same rows as the
  design sample; `sample_note` (sample-attachment hint line).
- activity: `activity_rows` (list of {time, operation, result, result_class,
  client, duration}), `unresolved` (list of {request_id, action, note}) or empty,
  `sample_note` (sample-attachment hint line).
- settings: `paths` (list of {label, value, status, status_class, note}),
  `midi_rows`, `audio_deps` (list of {name, status, status_class, note}),
  `startup_prefs`, `diagnostics_status`, `version`, `doctor_report_path`,
  `sample_note` (sample-attachment hint line).

## Safety

- Bind `127.0.0.1` only; refuse other hosts.
- GET only for pages; POST only for the three actions; actions map to the same
  functions the CLI uses (startup helpers, doctor) — nothing new is authorized.
- No secrets in templates: the credential renders as the fixed
  "Protected credential stored" text from panel_data, never the value.
- Escape every injected value HTML-safely (the escaper is part of the
  template renderer; never `.format` raw HTML).
- Action responses carry the complete escaped UTF-8 reason in the page.
  `X-Panel-Reason` is a bounded Latin-1 summary with control characters
  removed; unsupported characters are replaced only in the header so a
  localized diagnostic cannot interrupt the HTTP response.

## CLI

`flmcp panel [--port N] [--no-browser]` — starts the server, opens the system
browser (unless --no-browser), prints the URL, blocks until Ctrl+C.
