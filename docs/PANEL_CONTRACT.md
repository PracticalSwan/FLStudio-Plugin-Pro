# Control panel contract (Batch 12 implementation spec)

`flmcp panel` serves the Batch 11 design pages on loopback with REAL values
injected. Smallest implementation: stdlib `http.server` (ThreadingHTTPServer),
bound to `127.0.0.1` on an ephemeral port, system browser opened via
`webbrowser.open`. No pywebview dependency; no background service — the panel
lives while the command runs, Ctrl+C shuts it down. The consequential buttons
map to the same code paths the CLI exposes and require a `confirm=yes`
parameter. The served templates carry real confirm-gated forms: tunnel
start/stop and doctor on Connections (Start/Stop disabled unless
`can_start`/`can_stop`), a three-button profile switcher that shows and sets
the stored profile, and the tunnel-configuration editor on Settings.

Tunnel start manages the tunnel like the CLI (operator decision 2026-12-27).

Trust model: the panel is a local surface with no user login, by contract. Any
local process or local user can reconfigure it and start the tunnel with an
arbitrary existing `.exe` — exactly as `flmcp start --client` can. The Host
fence (421) and Origin fence (403) block browser-based cross-site and
DNS-rebinding clients; `confirm=yes` guards interactive accidents only, it is
not authentication.
It pre-validates the recorded configuration and credential, naming the exact
missing step — the tunnel-client executable, the tunnel ID, or the stored
runtime credential (credential enrollment still needs a one-time interactive
terminal `flmcp start`) — and answers 409 with that specific reason when
something is missing. With everything present it spawns the supervisor
DETACHED (own process group, output appended to
`%LOCALAPPDATA%\FLStudioPluginPro\panel-start.log`) and returns 200; the
action returns immediately and status re-reads from the run directories.

## Modules

- `src/fl_studio_mcp/panel_data.py` — `collect(page: str, query: dict | None
  = None) -> dict` returning the template keys for one page; `query` carries
  the page's GET filter parameters (capabilities: `family`/`q`, activity:
  `result`/`q`) and unknown keys are ignored. Every key the templates use MUST
  come from here (single source of the real values).
- `src/fl_studio_mcp/panel_templates/` — the design pages converted to
  templates: `{{key}}` placeholders, `{{key | default}}`-free (defaults live in
  panel_data), one file per route (overview.html, connections.html,
  capabilities.html, activity.html, settings.html). The state variants stay
  static files served verbatim (they are design annotations, not runtime
  states). The header Refresh/Diagnostics controls are links (Refresh
  re-renders the page, Diagnostics opens capabilities.html); the capabilities
  and activity tables filter through GET forms (`Apply filters`), never page
  JS.
- `src/fl_studio_mcp/panel.py` — the server: routes `/{page}.html` (the query
  string reaches `collect` as a plain dict; actions are never reachable via
  GET), static `styles.css`, `/action/<name>` POST endpoints (tunnel-start,
  tunnel-stop, doctor, profile, settings) each gated on `confirm=yes` and
  re-rendering the page afterward (200 on success, 409 with the escaped reason
  on failure); binds `127.0.0.1`, ephemeral port, logs one line to stderr,
  shuts down on Ctrl+C. The Settings page carries its own doctor form (same
  `/action/doctor` code path).
  - `profile` (`POST /action/profile`, field `value` = `full|read|tempo`) —
    stores the remote profile used by the next `flmcp start` into the per-user
    start configuration.
  - `settings` (`POST /action/settings`, fields `profile`, `client` (official
    tunnel-client `.exe` path), `tunnel_id` (`tunnel_` + 32 lowercase
    characters), `tempos` (approved pair for the tempo profile), `midi_port`)
    — edits the tunnel-start configuration from the Settings page. A blank
    field keeps the stored value; every provided value is validated with the
    same rules the launcher applies (regular path + `.exe`, tunnel-ID
    pattern, tempo-pair parse, printable bounded port name).

## Template data keys (page → keys; values from the real surfaces)

Every page carries `header_status`/`header_status_class` (the FL-detection
truth for the shared header chip — never hardcoded) and `sample_note`.

- overview: `fl_status`, `fl_status_class`, `fl_edition`, `fl_pid`,
  `fl_api`, `bridge_status`, `bridge_status_class`, `bridge_protocol`,
  `bridge_version`, `bridge_compat`, `bridge_compat_class`,
  `tunnel_status`, `tunnel_status_class`,
  `tunnel_id`, `tunnel_run`, `tunnel_pid`, `tunnel_recovery_note`,
  `project_status`, `project_status_class`, `project_title`, `project_channels`,
  `project_patterns`, `project_mixer`, `operation_status`, `operation_status_class`,
  `operation_name`, `operation_request_id`, `operation_receipt_note`,
  `refreshed_at`, `sample_note` (sample-attachment hint line).
- connections: `stdio_clients` (list of {name, config_path, status,
  status_class}), `tunnel_status`, `tunnel_status_class`, `tunnel_state_note`,
  `tunnel_id`, `tunnel_profile`, `credential_state`, `credential_state_class`,
  `supervisor_note`,
  `recovery_log_path`, `can_start`, `can_stop` ("1"/"" gating button disabled),
  `config_profile`, `config_client`, `config_tunnel_id`, `config_tempos`,
  `config_midi_port` (the stored tunnel-start configuration; no secrets),
  `profile_full_disabled`, `profile_read_disabled`, `profile_tempo_disabled`
  (attribute text disabling the active profile's switcher button),
  `sample_note` (sample-attachment hint line).
- capabilities: `capability_rows` (pre-rendered `<tr>` HTML; narrowed by the
  GET filter: exact `family` and/or case-insensitive `q` substring across all
  text columns, with an honest no-match row when nothing qualifies),
  `family_options` (pre-rendered `<option>` list, active family marked),
  `q` (escaped echo of the search text), `sample_note` (sample-attachment hint
  line). Rows are sourced from the recorded inventory
  (LIMITATIONS/CAPABILITIES).
- activity: `activity_rows` (pre-rendered `<tr>` HTML from the persisted
  journal plus the current receipt; narrowed by the GET filter: exact
  `result` word and/or case-insensitive `q` substring, with an honest no-match
  row when nothing qualifies), `unresolved` (pre-rendered rows) or empty,
  `result_options` (pre-rendered `<option>` list derived from the real result
  word set, active value marked), `q` (escaped echo), `sample_note`,
  optional `note` when only receipt-based rows are shown.
- settings: `paths` (list of {label, value, status, status_class, note}),
  `midi_rows`, `audio_deps` (list of {name, status, status_class, note}),
  `startup_prefs`, `diagnostics_status`, `version`, `doctor_report_path`,
  `credential_state`/`credential_state_class` (the same collected DPAPI-store
  truth the connections page shows — never hardcoded),
  `wake_port_name`/`wake_port_state`/`wake_port_class` (the detected MIDI
  wake-port truth, matching the MIDI table),
  `config_profile`, `config_client`, `config_tunnel_id`, `config_tempos`,
  `config_midi_port` (the stored tunnel-start configuration; no secrets),
  `sample_note` (sample-attachment hint line).

## Safety

- Bind `127.0.0.1` only; refuse other hosts.
- GET only for pages; POST only for the five actions; actions map to the same
  code paths the CLI exposes (startup stop/start-configuration storage, the
  detached `flmcp start` spawn, doctor) — nothing new is authorized.
- No secrets in templates: the credential renders as the fixed
  "Protected credential stored" text from panel_data when the DPAPI store
  exists, "Not detected" when it does not (the text follows the store's
  existence, never leads it) — never the value.
- Escape every injected value HTML-safely (the escaper is part of the
  template renderer; never `.format` raw HTML).
- Action responses carry the complete escaped UTF-8 reason in the page.
  `X-Panel-Reason` is a bounded Latin-1 summary with control characters
  removed; unsupported characters are replaced only in the header so a
  localized diagnostic cannot interrupt the HTTP response.

## CLI

`flmcp panel [--port N] [--no-browser]` — starts the server, opens the system
browser (unless --no-browser), prints the URL, blocks until Ctrl+C.
