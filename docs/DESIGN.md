# Desktop design brief

Mandatory reference: [Admin Panel Dashboard — Figma Community](https://www.figma.com/community/file/1372994776309654608/admin-panel-dashboard).

**Batch 11 route (2026-12-23, operator-directed): the Figma file step is removed.** The reference's visual system was extracted programmatically instead (see [DESIGN_REFERENCE.md](DESIGN_REFERENCE.md) — tokens, typography, layout, component conventions, licensing notes), and the design-of-record is the static HTML/CSS implementation under [`design/`](../design/) (the pywebview candidate stack — viewable directly in a browser). Owner approval of that design opened the Batch 12 gate (approved 2026-12-24); current batch state is tracked in [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md).

## Purpose
A small desktop control panel for connection, capability and operation status, not a second DAW. FL Studio remains the production interface. Functional proposed pages:
| Page | Core content |
| --- | --- |
| Overview | FL process/bridge/tunnel health; active project, verified counts, current operation, quick connect/diagnostics |
| Connections | Official tunnel setup/status/start/stop/reconnect; selected stdio client config; setup guidance and health |
| Capabilities | Search operation families, support classification, API/edition, installed plugins and limitations |
| Activity | Bounded local records with operation, time, result/evidence, client if known, errors and ongoing status |
| Settings | Installation/user-data paths, MIDI device, audio settings, optional dependencies, startup, diagnostics and upgrades |

## Figma workflow
Inspect reference screens and layers, licensing, spacing, typography, icons, colors, cards, sidebar, hierarchy, interactions and breakpoints. Build a compact design token/component inventory using actual values. Adapt content and create the five screens plus loading, disconnected, error, empty, long-path and operation-in-progress variants. Keep animations purposeful, restrained and accessible. Obtain owner review and record exact approved Figma file/node references in STATUS.md.

## Functional rules
Show actual detected status, not fabricated connected state or project data. Distinguish configured local client from active session. Do not display secrets; use official protected credential setup. No independent engine, account system, charts without actionable data or duplicate FL Studio production functions. Preserve existing client settings and only modify selected integrations. Use scalable text, clear focus, keyboard navigation, contrast and DPI-aware layout; verify Windows resizing and screenshot parity.

## Technology decision
Evaluate upstream GUI first; pywebview + HTML/CSS/JS is a candidate, not a committed stack. Choose the smallest implementation that meets Figma fidelity, native packaging, accessibility and measured overhead. Avoid maintaining multiple frontends. Implementation began only after the Batch 11 design gate (approved 2026-12-24) and Batch 12 authorization.

## Real backend state per page (Batch 11 design inputs, verified 2026-12-23)

Every screen binds to data the server already produces — no invented status:

| Page | Real data sources (module → what it yields) |
| --- | --- |
| Overview | `bridge_client.ping()` (identity, project_state ready/loading, bridge_version, pid); `project.metadata` + `transport.status`; `fl_render.fl_instance_count()`; tunnel runtime state from `%LOCALAPPDATA%\FLStudioPluginPro\tunnel-runs\<id>\run-*\{health.url,runtime.pid}` + supervisor `recovery.jsonl`; `cli` doctor checks (scripts installed, MIDI wake port, FL input enabled) |
| Connections | `startup` start-config (`%LOCALAPPDATA%\FLStudioPluginPro\start-config.json`: client path, tunnel id, profile full|read|tempo (default full), tempos); `newest_binding` operator-target-binding.json (binding kind, identity, fingerprint, timestamp); `startup.stop`/launch state; `approve-remote-target` printed env (serve-http readiness); wake port name + loopMIDI state |
| Capabilities | `_toolsets.describe()` (compact/flat counts, routers, unsupported list); generated `docs/TOOLS.md` registry; `plugin_database.search`; Patch Mine index state (`patch_mine.sqlite3` presence); docs/LIMITATIONS rows |
| Activity | ActionJournal (`FLMCP_JOURNAL_PERSIST`/`FLMCP_JOURNAL_PATH`; in-memory default) — operation, time, result, client; `recovery_status()` receipts (pending/dispatched/acknowledged/failed/rejected/reconciled/operator_acknowledged/abandoned/not_applied/unknown/partial + `none`/`invalid` non-receipt returns + request_id); mixer checkpoints (`mix_session`); render results/refusals (`fl_render`, `render_matrix`) |
| Settings | `paths` discovery (FL install, user data, bridge dir, plugin database, fLMCP managed dirs); MIDI output names + wake port; audio extra import checks (numpy/scipy/soundfile/sounddevice/librosa); `FLMCP_*` env configuration; package version |

State variants (each page × the six variants) map to real triggers: **loading** = first ping before bridge answer; **disconnected** = `RPCError "bridge unavailable"` with FL closed (`fl_instance_count()==0`) vs FL running; **error** = recovery receipts in `unknown`/`partial`/`invalid`, render refusal, tunnel supervisor give-up (crash-loop cap message); **empty** = journal with no records, no tunnel runs, Patch Mine unbuilt; **long-path** = >260-char project/sample paths through the real tools; **operation-in-progress** = `pending`/`dispatched` receipt, active render, tunnel launch mid-readiness. `not_applied` is a resolved receipt (readback proved a lost Piano-roll callback never applied) and renders muted like `abandoned`.
