# Changelog

FL Studio Plugin Pro changes are listed under Unreleased; the historical releases below are upstream fLMCP history. This project adheres to
[Semantic Versioning](https://semver.org/).

## [Unreleased]

- Remote-verification capture round (2027-01-02, build `1.0.0+batch14.0`): a real ChatGPT verification
  session against the 13.9 release exposed two product gaps, both fixed at the root. The live-capture
  trust path gained named-cause diagnostics: `mixer_listen`'s preflight now reports FL's Windows
  audio-session volume/mute and the communications-ducking preference (optional `pycaw` in the
  `[audio]` extra — raw-ctypes session reads stay forbidden per the recorded AudioSes access
  violation), a muted/attenuated FL session hard-fails the calibration with `fl_session_warning`
  instead of returning silently wrong numbers, and a stable FL-only process-tap offset (≤3 dB,
  healthy session) earns `capture_trusted` via `offset_explained` with certification-grade
  `corrected_*`. The calibration offset itself was corrected to compare sample peak against FL's
  sample-peak meter (true-peak intersample overshoot no longer pollutes the path-gain estimate),
  `mixer_compare_masking` discloses a failed state restore instead of swallowing it, `inspect_flp`
  carries the parsed bytes' sha256 for remote lineage checks, and `fl_skill_read` serves a skill's
  reference files (genre packs, instruments map) that tunnel connectors previously could not fetch.
  Version swept to `1.0.0+batch14.0` with offline gates green (release/build tests 47, ruff,
  TOOLS.md check, flbench 50/50 strict, full suite). Live-qualified on this machine: ChatGPT-parity
  Streamable HTTP round-trip (288 tools, bearer auth, wrong-token rejection), headed panel audit of
  all five pages, the sample source-add → download → validate pipeline through the product tools,
  and the root cause of the v5.6 blocked step — FL's Windows audio session sat muted at volume 0.0
  (endpoint loopback captured foreign apps; the FL-only `wasapi_process` tap measured the same bars
  −18.95 LUFS against the −17.99 certified render, repeatably, once the session was restored).

- Mix-density release round (2027-01-02, build `1.0.0+batch13.9`): the version label moved across the
  eight release spots (pyproject, README, server.json, mcpb manifest + pyproject + pin, package
  `__init__`, bridge `BRIDGE_VERSION`, piano-roll `PIANO_ROLL_BUILD`) with the offline gates green
  (release/build tests 47 passed, ruff, TOOLS.md check, flbench 50/50 strict). The production
  arrangement's loudness gap was attacked at mix level under a swarm-audited design: insert-fader
  rebalance with the kick and drum bus held as peak anchors (Bass +3.5, Chords +3.0, Clap +2.0,
  OpHat +1.5, Lead +1.0, Closed-hat +1.0 dB) and note-level density in the drop's sparse second
  halves (pattern 2 local bars 9-16: 52 closed-hat 16th notes, 24 open-hat figures, 8 clap
  backbeats, +0.15 pad and +0.10 bass-root velocity lifts; P2 384→468 notes, groove locking, stabs,
  single climax and arrangement untouched; saved sha 01907f9f). Certification used paired offline
  renders, which also closed the December render anomaly as procedural: FL's CLI render exports the
  last-saved state, and the chain is now saved, so renders carry it (drop half-2 −21.79→−17.99 LUFS,
  +3.80; build +2.54; full programme −13.42→−12.83; crest 11.2→10.1; LRA 12.9→9.5). A live
  endpoint-loopback capture failed to receive mid-pass while FL's internal meters stayed healthy —
  the recorded Windows session-level capture instability re-confirmed live; certification therefore
  moved to offline renders and live-capture iteration was stopped per the honest-stop rule.

- Panel UI round 8 (2027-01-01): an operator-reported defect probed to root cause — the Quick-actions
  Connect button crossed its card's left border at wide viewports because the non-wrapping `.actions`
  row overflowed when the auto-fit grid narrowed the card (flex-end pushes overflow out the left side);
  buttons now wrap inside the box. The same sweep (5 pages × 3 viewports, border-crossing + page-overflow
  + text-clip probes) caught two more: the Activity table visually escaped its card with unreachable
  columns (wide card tables now scroll within their own box), and a `td:first-child` nowrap rule turned
  the unresolved-receipt note row into one unbreakable line that set the table's min width past the card
  (colspan rows now wrap). All pages re-verified clean at 1514/1920/1280 widths.

- v5.3 connector-blocker resolution (2026-12-30, build `1.0.0+batch13.8`): the ChatGPT v5.3 session
  blocked at Step 4 with `mixer_peak_watch` returning `tracks: []` despite hundreds of samples and no
  transport interruption. Live investigation proved the tool was honest at every step: FL Studio itself
  was in a zombie transport — the FL Studio ASIO wrapper failed to grab its WASAPI output endpoint on
  relaunch, so the playhead never advanced (`position_ticks` frozen across a 2.5 s window) and all 17
  mixer meters read exactly 0.0; the device-level silent filter therefore dropped every row. The repair
  was environmental (a clean FL restart re-grabbed the stored Realtek endpoint; the registry value was
  verified correct at rest and left unchanged), and both previously failing calls were re-verified live
  on the production arrangement (drop 33-49: 9 tracks, Master −4.4 dBFS, no suspect flags, no clipping;
  intro 1-9: identical). The one justified contract hardening from the report was implemented:
  `mixer_peak_watch` now attaches an explicit `meter_note` ("the window heard no audio — playback may
  not have been running, FL's audio output device may have failed to initialize, or every source is
  muted … must not feed any gain decision") whenever a completed, un-interrupted window measures no
  tracks at all, instead of returning a bare successful-looking empty result. Verified: `mixer_listen`
  already refuses `capture_trusted=true` whenever the native Master meter is unreadable (audited, no
  change needed). Regression test models the dead-device transport as a state machine. Review lane:
  no material findings.

- Control-panel UI defect round (2026-12-30, build `1.0.0+batch13.7`): an operator-reported
  sweep (scrollbar resizing, middle alignment, text alignment, placement) probed all five panel
  pages at two viewports with a DOM overflow probe and fixed every confirmed defect. The viewport
  scrollbar gutter is reserved (`scrollbar-gutter: stable`) so navigating between short and tall
  pages no longer shifts content sideways by the scrollbar width; every dead pose-as-interactive
  control is now real or gone — header Refresh/Diagnostics buttons are links on all five pages,
  the Settings "Run doctor" button posts the same confirm-gated `/action/doctor` code path as the
  CLI (proved end to end with a live POST), the settings "Check for updates" button (no backend)
  was removed in favor of an honest statement, and the single-option fake profile `<select>`
  became a plain display with a pointer to the real profile switcher buttons. The capabilities
  and activity tables gained working server-side GET filters (family + substring search,
  result + substring search) with derived option lists, escaped value echo, and honest no-match
  rows — actions stay POST-only and confirm-gated; query strings never reach them. Annotation
  helpers now flow under their status pill as their own line and long unbroken paths wrap inside
  cards (`overflow-wrap: anywhere`), the overview Recovery-log card no longer prints the same
  path twice, and the settings Tunnel-credential line renders the collected DPAPI-store state
  instead of a hardcoded "Protected credential stored" — the underlying `_credential_state` also
  stopped claiming "stored" (muted) when a valid tunnel identity has no stored key, a state-lie
  defect the new test caught (fail-to-pass). 100 panel tests pass including the new filter,
  dead-button-sweep, and credential-truth regressions; the full battery (ruff, TOOLS.md gate,
  suite, flbench 50/50) is green. Panel contract and key documentation updated.

- Save recovery and meter-aware pattern length: a byte-identical save remains unresolved until
  verified persistence or explicit local operator disposition; it no longer changes tempo or
  dispatches a second save automatically. Bar-based pattern lengths are checked against the
  native project meter and 512-step limit before the setter, rather than assuming 4/4.

- Meter integrity, calibrated live loudness, and mastering-guide workflow (2026-12-29,
  build `1.0.0+batch13.6`): a ChatGPT v5.1 session surfaced two live measurement defects, both
  reproduced live and fixed. Impossible meter readings (master "4.2184" = +12.5 dB with a -1 dB
  limiter engaged) are torn/transient reads from FL's unsynchronized meter storage, latched by the
  watch loop's max-hold — the device now re-reads any over-unity peak after 30 ms (transients are
  replaced, persistent over-unity arrives flagged `suspect`), `mixer.snapshot` gets the same guard,
  and per FL's manual "inserts cannot clip": over-unity insert readings now report
  `over_0dbfs` instead of `clipping` (only the Master track can clip), and `mix_doctor`'s "runs
  hot" insert finding is downgraded to a low-severity note. Live capture loudness was measured
  ~9.5 dB below FL's native Master meter on the wasapi-process backend (and the desktop loopback
  ~+4 dB hot with device processing) — `mixer_listen` now calibrates every capture against the
  native Master meter over the same window (`calibration.capture_offset_db`,
  `capture_trusted` within ±1 dB, `corrected_*` advisory fields otherwise), Windows wasapi
  capture results carry `endpoint_volume`/`endpoint_mute` preflight metadata, and `loudness_report` marks
  captures under 30 s as `measurement_scope: partial_window`, suppressing the target-gap flag
  that manufactured a phantom "-18 LU under target" shortfall. The mastering guide gains a
  calibrated live-path workflow (delta-based limiter drive, native peak verification,
  certification rules), sourced delivery targets corrected by audit (Apple: -1 dBTP verified from
  the Apple Digital Masters brochure while the -16 LUFS Sound Check figure is documented as a
  third-party measurement / community default - Apple publishes no music loudness target; club/
  EDM -8..-6 LUFS; EBU R 128 tolerances updated to the current V5), and guide defects found by
  audit were fixed: `all_tracks` has no
  `layout` argument (live-rejected), a bass-guide worked example assumed ppq 960 where the
  verified PPQ is 96/192, the sound-selection stretch-rate formula was INVERTED
  (`rate = loop_bpm/target_bpm` -> `target_bpm/loop_bpm`; rate > 1 speeds up), and the
  arrangement guide gained the pattern-longer-than-tile trap warning (a pattern longer than
  its 4-bar default tile restarts at every placement, so bars 5-8 never play).
- Playlist/arrangement and add-a-sound producer flow (2026-12-29, same build): the live
  playlist clip-placement gap was re-verified against the official 2026 scripting reference
  (API 46 - the playlist module has no placement function; its only clip surface is
  performance-mode triggerLiveClip) and the stubs now name the qualified alternative
  (`project_flp_arrange`). A render-measured negative proof established that a clip longer
  than its pattern's loop plays only the loop length (a 48-bar clip of a 512-step pattern
  rendered silent past bar 32), so the qualified 48-bar flow is an offline note SPLIT:
  Pattern 2 receives the bar-33+ notes via the copy-on-write builder enrich path (enrich
  refuses existing indices, preserving Pattern 1 byte-for-byte), then both patterns are
  placed as clips (P1@1x32 + P2@33x16) - live-qualified end to end on the operator's
  production project (render bars 33-40 at -15.8 dBFS RMS; live Song-mode peak watch bars
  33-41: Master -4.1 dB, 9 tracks hot, no interruptions). The producer add-a-sound flow is
  documented and proven: Patch Mine index built (5,916 states), plugin_patch_mine_search ->
  patch_mine.extract_channel_graft -> flp_build channel graft (live-proven with a factory
  FL Slayer guitar), plus a new instruments-and-plugins.md reference mapping the operator's
  installed generators to instruments, advertised in the server instructions.
- Pattern-length guidance, save-verification fixes and craft-guide discoverability (2026-12-28,
  build `1.0.0+batch13.5`): a live probe proved FL's native `setPatternLength` silently CLAMPS above
  512 steps (32 bars in 4/4) — a 48-bar single-pattern request left the pattern at 512 and was caught
  by the readback gate. `patterns.set_length` therefore refuses >512 steps pre-dispatch with guidance
  (longer arrangements need multiple patterns) instead of stranding an unknown receipt, and the
  readback gate still refuses a native clamp as unverified. The typed save gains a post-poll
  persistence re-check (FL's UI thread can write the save bytes after the 3 s window closes, e.g.
  when saving during playback) and, for script-edit-only sessions where FL's save is a native no-op
  (its dirty flag misses script edits), reconciles the observed no-op receipt, marks the project
  dirty with a benign native write, and re-dispatches the save so the bytes actually land.
  This recovery mechanism is superseded by the unresolved-receipt correction above. The session console, compact router description and
  server instructions now advertise the authored craft guides (`skill_read`) so remote clients read
  the mixing/mastering/arrangement guides before improvising; the guides' own stale 512-step
  loop-length claims were corrected.
- Five-auditor corrective sweep (2026-12-28, build `1.0.0+batch13.3`): containment refinement (stray cleanup
  exempts workspace windows such as plugin editors, scans ~1 s for late dialogs, logs closed windows with
  their class; a stray tool form now proves the script never ran, so the Piano-Roll receipt finalizes
  non-blocking `rejected` while a generic message dialog stays `unknown`); the picker/browser navigation
  actions (`ui.showPicker`, `ui.browserNavigate`, `ui.browserSelect`) joined the non-blocking `failed`
  receipt class and reject pre-dispatch while FL is busy or on malformed arguments; `fl_ping` names the
  local remedy for an unreadable receipt file. Music generation: `gen_emit_chord_progression` and
  `gen_emit_bassline` gained a fail-closed `repeats` (1..8) parameter so a 4-bar progression fills an 8-bar
  section without manual note duplication. Mixer: `mixer_apply_intent` refuses to derive gain from a
  peak window that external playback stop truncated (`transport_interrupted` now blocks the plan).
  Runtime hygiene: `flmcp stop` retires stop-marked run directories, `panel-start.log` rotates at 2 MiB,
  and launch-argument parsing accepts only rooted `.flp` paths. Steering: doctor, `--command uvx` and the
  Windows installer, and every missing-audio-dependency tool hint no longer reference the unrelated
  upstream PyPI name (`flmcp-studio`) — uvx mode is refused with an explanation; the README gained a
  compact "Start here" operator quickstart; CI now also runs the Python 3.10 and 3.13 support boundaries
  (the 3.10 leg promptly caught that mcp 2.3.x serializes ~1.5 KB of generated schema titles into the
  compact surface and rejects unknown router arguments the newer SDK tolerated — the schema-budget gate
  is now SDK-version-aware and the wave-1 fixture no longer sends undeclared parameters); the flbench
  release-versions gate checks the README label too.
- Stray-dialog wedge hardening (2026-12-27, build `1.0.0+batch13.2`): the live ChatGPT session wedged when a
  Piano Roll Tools-menu trigger landed its Enter on "limiter / transposer" instead of ComposeWithLLM (one
  dropped/merged navigation key). The tool form stayed open, FL refused every edit with "Operation unsafe at
  current time", and the generic `ui.openPianoRoll` receipt went unresolvable — blocking all later writes,
  transport stop included, for a remote session with no CLI recovery. Layered fixes: the trigger now refuses
  to click while a non-workspace FL form is visible (`open_tool_forms`), detects a wrong-item activation
  after posting Enter (closes only windows that appeared with our own activation, then reports the miss with
  the dialog caption), and the device rejects Piano Roll selection/staging pre-dispatch while a popup menu
  or a "Piano roll - " tool dialog is focused, so the receipt settles as a clean rejection. Window-navigation
  actions (`ui.openPianoRoll`, `ui.showWindow`, `ui.scrollToChannel`) finalize a definitive native error as
  non-blocking `failed` instead of write-class `unknown` — they cannot touch score/mixer/transport state and
  callers re-verify selection. Blocking notices and `fl_ping` now name the exact reconcile paths
  (`fl_reconnect(acknowledge_request_id=…)` for automatic tempo/Piano Roll verification, `flmcp recover`
  locally), and lost Piano Roll callbacks carry the hint in their result. FL's terse "Operation unsafe"
  errors name the offending dialog when one is visible.
- Playback-window honesty (2026-12-27, operator report "user interference stops the transport"):
  the live action journal proved the only transport stops during the ChatGPT session were the
  peak-measurement windows' own designed play/stop, and a controlled interference drill
  (minimize/restore, in-window clicks and wheel while playing on FL 26.2.1 + `1FL Studio ASIO`)
  stopped nothing. The real gap was silence: `_watch_peaks` never checked whether playback was
  still alive, so an external stop mid-window silently under-measured. All three watchers
  (`mixer_peak_watch`, `mixer_diagnose`, level-aware `mixer_apply_intent`) now poll the transport
  status during the window and report `transport_interrupted` with a re-run hint when playback
  died externally.
- Post-qualification corrective round (2026-12-27, build `1.0.0+batch13.1`): the live ChatGPT session exposed
  that `project_save` cannot resolve a project opened from FL's command line — such projects (double-click
  included) never enter FL's recent-files list, so after edits drifted the fingerprint the resolver only saw
  a stale prior-session entry and refused. Save resolution now also consults FL's process command line
  (`fl_windows.fl_command_line_projects`): the launch-argument `.flp` joins the candidate pool, must exist,
  and in the extension-less-title branch must still content-match the live fingerprint; post-save
  verification resolves with the same launch arguments. Fail-closed semantics unchanged (exactly-one-match
  or refuse; 17 new resolver/reader tests prove the argv witness and the old verdicts). Second finding: the
  drum emitters wrote flat velocity, so every groove machine-gunned — the authored house pack velocity
  contour (kick 104 with 112 bar downbeats, clap 108/100, closed hats 84 on 0/8 else 62, open hats 66) now
  ships in `gen_emit_drum_pattern_step_seq` (default on, `velocity_contour=False` keeps flat) through a new
  native bridge action `channels.setStepVelocityContour` that writes a whole contour in one pass with
  per-step readback; exposed as `channel_set_step_velocity_contour` — flat catalog 268 (was 267), compact
  stays 15. Both fixes live-qualified on the b15 fixture drill: in-place save via argv resolution and via
  the recent-list path (both `saved`/`verified`/flag 0), contour spot-checks read back 112/104/62/66 on the
  real grid.
- Closing audit round (2026-12-27): five read-only auditors swept the full-profile, panel-GUI and
  `fl_skill_read` surface. The panel settings editor now loads the stored config tolerantly and
  validates the merged result with the launcher's rules (the GUI can repair a configuration the
  launcher refuses, e.g. tempo-without-tempos or a moved client `.exe`); `flmcp stop` and the panel
  Stop/doctor no longer require a launchable config (`load_config(..., launch=False)`); tunnel start
  pre-validates the tempo pair instead of spawning a child that dies in the log; oversized panel POST
  bodies up to 1 MiB are drained so the 413 is reliably delivered on a kept-alive connection; a late
  Piano-roll receipt appearing after the stability proof now voids the `not_applied` proof (the write
  applied; re-run `flmcp recover --verify-readback` to reconcile); `fl_skill_read` reads byte-bounded
  and maps OS errors to tool errors; a hand-edited `tunnel_id` can no longer steer panel/doctor reads;
  approval logs json-escape project titles; stored client paths are absolute. 21 new regression tests
  (including the first `fl_skill_read` guard matrix and a full-profile native mutation-dispatch
  harness); documentation drift from the full-profile change corrected across 13 files; untested
  darwin/macOS and FL-year claims trimmed to tested scope; unreferenced upstream `demo.gif` removed.
- GUI management of the tunnel (2026-12-27, operator decision): the control panel now manages the tunnel like the CLI — a confirm-gated `profile` action stores the remote profile (`full`/`read`/`tempo`) used by the next `flmcp start`, a Settings-page tunnel-configuration editor (`settings` action: profile, tunnel-client path, tunnel ID, approved tempo pair, MIDI port — blank field keeps the stored value, every provided value validated with the launcher's rules), and `tunnel-start` launches the supervisor detached (own process group, output appended to `%LOCALAPPDATA%\FLStudioPluginPro\panel-start.log`) after pre-validating the recorded configuration and credential, still answering 409 with the exact missing step when the client, tunnel ID or stored credential is absent (credential enrollment keeps its one-time interactive terminal run); live confirm-gated forms for start/stop, profile switching, settings and doctor on the loopback panel, loopback-only as before. Plus a new read-only `fl_skill_read` tool (meta group) serving the authored production skills as a TOOL for tunnel connectors that do not surface MCP resources — flat catalog 267 (was 266), compact stays 15.
- Full remote access by default (2026-12-26, operator decision): the dedicated tunnel (`flmcp start`) and `flmcp serve-http` default to the new `full` remote profile — the complete local tool surface (266 flat + 15 routers) served over the authenticated transport with local-parity behavior: the operator binding ceremony does not apply, tunnel sessions persist a durable action journal, and the fail-closed receipt model is transport-independent. The restricted `read` (3 read tools) and `tempo` (4 tools) profiles remain explicit opt-ins (`--profile read|tempo`); MCP authorization-spec conformance (OAuth 2.1 resource server, audience-bound tokens) is unchanged.
- Batch 13 release qualification (2026-12-26): full-system qualification of the 1.0.0+batch12.1 candidate — offline gate set (suite, ruff, TOOLS.md, stdio, flbench 50/50, wheel + clean-install stdio), Windows install lifecycle (clean/upgrade/uninstall/rollback, [audio] extra from PyPI, truthful doctor on configured and bare machines), license/attribution audit (0 blocking; Figma reference attribution completed — creator Majid Valizadeh; per-file license confirmation owed before publication), and a from-clean-start house production live on a disposable fixture. Fixed the built-in `house` drum style to match the authored reference pack (open hats on offbeat 8ths — not odd 16ths, which read as garage — clap on beats 2/4, closed hats on the remaining 16ths) with a fail-to-pass regression test; live rewrite verified all four acceptance grids exactly. Publication remains a separate authorized action; publication-gate follow-ups recorded in the plan (PyPI name collision with the upstream line, release-identity metadata, untested darwin/FL-year claims).
- Full audit fixes (2026-12-26): receipt recovery hardened in three directions — multi-action Piano-roll stages now carry a bounded `multi` kind so a lost callback on a stage like clear+transpose can never be reconciled as a completed clear from an empty readback (the `import_notes` merge already covers the common clear+add path; this closes the unmerged classes fail-closed); the automatic `not_applied`/clear reconciliation now requires a stability re-export a beat later, so a callback stalled mid-flight cannot be recorded as never-applied; multi-action contract, pacing, menu-settle, digest canonicalization, recovery dispositions and queue-residue behavior are pinned by 23 new regression tests (digest unit tests, late-receipt target/identity mismatch, partial/rejected dispositions, selection mismatch, export failure, unstable readback, CLI positive path and flag precedence). The loopback panel got a Host/Origin fence (421 on a foreign Host kills DNS-rebinding reads, 403 on a foreign Origin kills cross-site POSTs) with unread bodies drained before fence responses; bridge JSON files beyond 16 MiB are treated as absent instead of parsed on every poll; window-message posts check PostMessageW results; version metadata is consistent across the package, bridge script, Piano-roll script, `server.json` and the MCPB manifest at `1.0.0+batch12.1`; resolved `not_applied` receipts render as a muted Activity row like `abandoned`. Live-verified same-generation: compose → injected loss → `flmcp recover --verify-readback` → `not_applied` → re-dispatch completed; full offline gates green (suite, ruff, TOOLS.md, stdio, flbench 50/50, wheel install check).
- Piano-roll Tools-menu trigger fix (2026-12-26): the P1 drift was unpaced key posting — FL's two-column Tools menu merges back-to-back posted key events, so the unpaced Up-press sequence landed fewer rows than posted and script tools hit wrong menu rows. `_post_keys` now paces every press (60 ms) and the menu settle is awaited before the mutation trigger; measured live 3/3 consumptions at the derived row paced versus unpredictable misses unpaced.
- Automatic Piano-roll receipt recovery (2026-12-25): a lost Piano-roll callback no longer deadlocks the mutation surface until an FL restart. Every mutating Piano-roll operation now captures a digest-only pre-state snapshot of the score before dispatch (no raw note data enters the receipt), and `flmcp recover --verify-readback` (also `fl_reconnect(acknowledge_request_id=...)`) resolves an unresolved callback from independent evidence: a late native receipt reconciles it, a real score export compared against the pre-state digest proves the edit never applied (`not_applied`, a new resolved status — re-read the target before re-issuing destructive edits), a lost clear reconciles from an empty readback, and anything ambiguous stays blocked with a specific reason. The fail-closed model is unchanged: blocking states, the recovery-read allowlist and operator dispositions all behave exactly as before, and remote profiles remain excluded.
- Batch 10 remainder qualification (2026-12-25): trap / boom-bap / drum'n'bass / techno live briefs verified against the genre packs on a five-channel disposable (onset grids, velocity bands, swing windows, hat rolls, ghost snares — the 2026-12-23 single-channel eval's skipped hat checks are now executable), plus existing-multitrack editing (mixer rename/volume/pan/routing, channel retarget, pattern rename) and VST tasks (Fruity Delay 3 load, descriptor stability, preset stepping with fresh fingerprints, parameter targeting with restore, malformed-argument refusal keeping the bridge live).
- P1 recorded (2026-12-25, resolved 2026-12-26 by the paced-trigger fix above): FL's Piano-roll Tools menu had drifted so the posted Up-press offset missed `ComposeWithLLM` — Piano-roll script tools failed with unknown receipts on affected builds. Root cause and fix in the 2026-12-26 entry; residual wrong-row risk is documented in docs/LIMITATIONS.md. The new automatic receipt recovery degrades correctly: it resolves when readback works and stays blocked fail-closed when it does not.

- Batch 12 desktop panel (2026-12-26): `flmcp panel [--port N] [--no-browser]` serves the approved Batch 11 design as a live loopback dashboard (overview/connections/capabilities/activity/settings) with real data from ping, doctor, the tunnel run directory, the action journal and receipt state — every dynamic value HTML-escaped, truthfully rendered offline states, no secrets. Action POSTs (tunnel stop, doctor) are gated on `confirm=yes`; tunnel start deliberately never launches from the panel and always answers 409 with the missing-operator-step reason. Loopback-only bind, Host/Origin fence (421/403), Latin-1-safe `X-Panel-Reason` header, bounded request bodies and `not_applied`/`abandoned` muted chips are covered by the panel contract (docs/PANEL_CONTRACT.md).
- Batch 11 design (2026-12-24): the Figma step was replaced at operator direction by a programmatic extraction of the reference dashboard into `docs/DESIGN_REFERENCE.md` (tokens, layout scale, node references, attribution rules); the design-of-record is the static HTML/CSS tree under `design/` (5 pages + state variants) rendered and approved before Batch 12 implementation.
- Batch 10 music production skills (2026-12-23): eight authored skills served to every client as `fl://skills` + `fl://skills/{name}` resources — harmony & progression, melody & motif, drum programming (six genre packs), bass & groove lock, arrangement architecture, sound selection & layering, mixing balance, and mastering & delivery with a closed render-measure-trim loop to a declared LUFS/true-peak target. Only primary-sourced numbers state facts (BS.1770-5, EBU R 128, Spotify; Apple flagged unverified); genre values are labeled community defaults; every skill carries parameter tables with defaults + escape hatches, machine-executable acceptance checks, anti-pattern pairings, variation axes, and a worked example. A CI pin fails any skill naming an action that does not exist in the tool registry.
- Automatic tunnel recovery (2026-12-23): the dedicated launcher (`flmcp start`) now supervises the official runtime for the whole session and relaunches it automatically when it exits unexpectedly — same prepared profile, same approved binding, exponential backoff (2–60 s), a crash-loop cap (give up after 5 failures in 10 minutes; one healthy 5-minute tenure resets the count) and a durable `recovery.jsonl` per run. `flmcp stop` writes stop markers into every live run directory before touching any process, so a deliberate stop never resurrects; recorded bindings from an automatic re-bind now describe the fingerprint inference instead of claiming a fresh human vouch.
- Batch 09 (2026-12-23): BS.1770/EBU metering cross-validated against `ffmpeg ebur128` — an LRA defect (fabricated decay windows) was found and fixed (steady tones now read 0.0 LU); `flmcp start` re-binds automatically after an FL restart when the loaded project still matches the recorded fingerprint; extension-less FL 26 window titles resolve by content match for verified saves (post-dispatch verification and completion carry the live fingerprint); a render-matrix harness documented honest boundaries (CLI mp3 export fails on the tested install; sample rate not stored in the handled FLP format); destination locks gained owner tokens and downloads refuse userinfo URLs.
- Batch 08 (2026-12-22): five plugin descriptor/preset tools (parameter descriptors with physical/display units, endpoint probing with restore, named-preset enumeration, wrap-safe preset loading) and a six-tool samples group (magic-byte validation incl. extensible WAV/FLAC containers, managed import with provenance sidecars, copy-on-write FLP attach, allowlisted real-internet download with per-file license recording, offline fade/stretch DSP).
- Batch 07 (2026-12-20): offline per-clip arrangement operations on saved FLP projects (delete/move/duplicate/trim clips, marker removal) through a copy-on-write transaction engine with rollback and versioned restore points.
- Batch 06 (2026-12-20): operator-mediated remote target binding with consistent-approval capture, cross-client authorization invariants, per-client guides, three-concurrent-client qualification.
- Batch 05 remote transport: loopback-first authenticated Streamable HTTP (`flmcp serve-http`) with a static bearer token (`FLMCP_HTTP_TOKEN`), DNS-rebinding protection (allowed hosts/origins) and the restricted remote read/tempo profiles served with the same authentication and approval gates. The full local tool surface is loopback-only: non-loopback binds are refused unless `FLMCP_REMOTE_PROFILE` selects a restricted profile.
- OAuth 2.1 resource-server support for the HTTP transport (`FLMCP_OAUTH_ISSUER`/`FLMCP_OAUTH_RESOURCE` with resource URLs derived for loopback binds) plus bearer hardening (case-insensitive scheme handling, 32-character minimum token). Token verification now fails closed when the JWKS cache expires and a refresh fails (stale signing keys are no longer accepted during issuer outages), and array-valued `scp` scope claims normalize correctly (string, array, and malformed claim shapes).
- Operator-mediated remote target approval: `flmcp approve-remote-target` records the target identity, the project's structural fingerprint and the operator's vouching (API 45 cannot produce the native `project_binding_verified` flag), and `remote_health` reports `operator_bound` and `approval_state_matches`. The approval capture reads the fingerprint twice around a second identity check and refuses when the loaded project or bridge identity changes during capture, printing the captured project so the vouching is informed.
- Multi-client coordination for remote tempo writes: `transport.status` carries a mutation revision, and `remote_set_tempo` refuses a stale revision before any native dispatch when a peer write lands between the client's read and its call instead of replaying; verified live with three concurrent clients (ZCode, Claude Desktop, ChatGPT).
- `subscriptions/listen` is intentionally not served on the stateless JSON Streamable HTTP transport, which omits the subscription capability and change-notification advertisements there (the SEP-2575 request/response pair cannot be held open in stateless JSON responses); stdio continues to serve subscriptions normally.
- `prompts/get` with an unknown prompt or a missing required argument now returns JSON-RPC -32602 (invalid params) on both protocol eras instead of an internal-server-error mapping; tool execution errors keep the SDK-default `isError` result shape (documented decision).
- Test-only conformance utilities: token-injecting reverse proxy for the official MCP conformance suite (`scripts/conformance_proxy.py`; loopback-only listen and upstream, bounded request bodies) and loopback OAuth 2.1 authorization-server fixture for end-to-end tests (`tests/oauth_authority.py`); both are test-harness-only.

- Batch 04: channel-specific Piano Roll event-editor addressing and process-bound visibility recovery; native 192 PPQ / 3/4 fixture exercised with duplicate names and exact-tick edits. Restrict project-bound remote access until independently verified native project binding is available, after missed API 45 load callbacks. Strict pattern-length host validation/readback retained. Intermittent native callback and unresolved pattern-length receipt block the full qualification gate.

- Batch 04 pattern-length host correction: reject coercive or conflicting length arguments in typed/raw/batch paths; require matching target and step-length receipts before acknowledging. Live three-unit length changes and pre-dispatch refusals verified on the retained 96 PPQ/4/4 fixture. No native script reload or project lifecycle change.

- Batch 04 authorized installation and representative native requalification: exact tick matching, disambiguation, 32-step grids, routing, transforms and selection verified. Explicit pre-edit score rejections no longer create an uncertain mutation receipt; contradictory receipts remain invalid and post-dispatch errors remain unresolved. Official manual function-name cross-check added. Reload invalidates previous remote generation approval; no automatic reapproval. Broader native qualification remains blocked.

- Batch 04 audit corrections: strict step and native target validation, exact note matching and ambiguity handling, bounded timing/transform inputs, verified score-content replacement and rollback, readback checks, group-relative mixer linking and explicit unavailable operations. Require corrected controller revision and score mutation protocol for affected writes. Source regression only for changed native implementations; existing-generation legacy-write refusal verified. Native requalification remains blocked.

- Batch 04 checkpoint: installed native API inventory, exact-tick Playlist selection/readback, strict typed note arrays and target indices, rollback-capable note replacement and optional exact-tick Piano Roll readback. Subsequent callback sequencing correction passed native reads, note edits/transforms, step-grid and routing verification. Strict note-match/route validation and optional route-name guard added; alternate native PPQ/meter and broader coverage remain pending; no remote surface expansion.

- Hardened the restricted remote tempo contract with a generation-bound mutation revision, exact millibpm validation and stale replay rejection. Added Windows per-tunnel lifecycle ownership, authenticated-readiness credential commit, explicit local configuration and conservative completed-profile retention. Qualified the corrected schema through actual ChatGPT guarded writes, stale replay rejection, competing local/remote mutations and controlled interruption/recovery.

- Imported the pinned upstream 1.0.0 baseline, retained both MIT notices and disabled upstream publishing automation.
- Bound FLP inspection allocation to actual file size and reject changing-size reads.
- Fixed registry-path test isolation and strict live-check result validation.
- Added baseline qualification evidence, capability inventory and read-only CI. Qualified representative live FL Studio 26.2.1/API 45 stdio, MIDI, notes, routing, mixer, save/reopen and sample-backed audio render; documented name-only generator limitation.
- Hardened protocol 3 correlation, recovery receipts, shared journal/memory/checkpoints, render no-clobber and native target checks. Short-lived Piano Roll requests replace indefinite legacy queues. Verified the paired scripts, native edited-save-reopen-render and Claude local stdio health on the qualification host; Batch 02 remains incomplete.

## [1.0.0] — 2026-12-10

Production-stable 1.0 release: **Patch Mine** binary `.fst`/`.flp` state harvesting and synth/mixer-chain grafting, **Git-for-Beats** crash-safe batched `.flp` transactions with `.flmcp/versions/` history/diff/rollback, **Windows FL-only WASAPI Process Loopback** (matching macOS 14.2+ CoreAudio Process Tap parity), **Producer Ears 2.0** (7-band Fruity Parametric EQ 2 RBJ biquad optimizer + Fruity Limiter true-peak ceiling with live checkpointed apply, section contrast & stdlib PNG plots), **persistent per-project memory** (`<Song>.flmcp.json`), **native `.fsc` score I/O & `ev 234` Automation Clip compiler**, **offline 24-bit one-shot synth & 3-band HPSS drum transcriber** powering playable `audio_remix_to_flp`, interactive **MCP App Session Console** (`ui://flmcp/session-console`), **persistent Action Journal** with safe stop-on-blocked & `allow_global_undo` guards, **8 guided prompts**, **FLBench 50/50** offline engine self-test across 10 categories, and **14-tool compact default** (−92.4% schema footprint across all 253 capabilities) — verified on Windows 11 FL Studio 2026 and Apple Silicon macOS FL Studio 2026.

### Added

- **Patch Mine — binary `.fst` & `.flp` state harvester and grafting (`patch_mine.py`).**
  Added incremental SQLite indexing and semantic search over FL Studio's factory/user generator
  `.fst` presets, mixer chain presets, and `.flp` projects (`plugin_patch_mine_index`,
  `plugin_patch_mine_search`), plus real binary grafting of generator channels (`ev 201`/`212`/`213`)
  and multi-slot Mixer FX chains (including all three historical `ev 225` bases `0x7000`/`0x2000`/`0x3000`
  and exact `ev 98` slot framing) directly into `project_flp_build` (`patch_path`, `patch_graft`,
  `mixer_chains`) and batched `.flp` transactions.
- **Batched `.flp` Transactions & Git-for-Beats version store (`flp_transaction.py`).**
  Added `project_tx_begin`, `project_tx_queue`, `project_tx_preview`, `project_tx_commit`,
  `project_tx_abort`, `project_versions`, `project_version_diff`, and `project_version_rollback`
  with an immutable SHA-256 archived history under `.flmcp/versions/`, live project path resolution
  (window title + recent-files MRU cross-check), concurrent-edit abort guards via
  `general.getChangedFlag()`, and optional `reopen=True` reloading in FL Studio.
- **Windows FL-only WASAPI Process Loopback (`win_process_loopback.py`, `live_audio.py`).**
  Added pure-`ctypes` Windows 10 2004+ / Windows 11 `ActivateAudioInterfaceAsync` process-tree
  loopback (`backend="wasapi_process"`, auto-selected under `backend="auto"` when a single FL
  Studio instance is running, with graceful fallback to endpoint loopback), isolating FL Studio
  audio from desktop notifications and browsers — matching macOS CoreAudio Process Tap parity.
- **Real Playable Remixes, Offline One-Shot Synth & Drum Stem Transcriber (`audio_synth.py`, `drum_transcribe.py`, `stem_separation.py`).**
  Added `audio_synthesize_oneshot` (royalty-free 24-bit WAV synthesis for tuned 808s with pitch
  glide, kick, snare, closed/open hi-hat, tempo-synced risers, and impacts) and
  `audio_transcribe_drums` (3-band HPSS onset classifier with BPM & swing estimation). Upgraded
  `audio_remix_to_flp` to transcribe the separated drum stem and synthesize key-tuned 808 +
  Kick/Snare/Hi-Hat Sampler channels (or graft a Patch Mine `.fst` 808) with headroom-balanced
  velocities (`use_transcribed_drums`, `synthesize_oneshots`, `patch_mine_808`).
- **Native FL `.fsc` Score I/O & `ev 234` Automation Clip Compiler (`fsc_scores.py`, `flp_automation.py`).**
  Added `piano_roll_export_fsc` / `piano_roll_import_fsc` (verified against all 609 FL 2026
  factory `.fsc` scores, supporting both 20-byte legacy and 24-byte modern note records) and
  `project_flp_add_automation` plus `kind="automation_clip"` in `project_flp_build` / transactions
  (exact `ev 234` envelope codec supporting all 13 FL curve modes `0..12`, byte-for-byte
  round-tripped across all 1,114 envelopes in FL 2026's 168 factory `.flp` files).
- **Producer Ears 2.0 & Persistent Project Memory (`ears_pro.py`, `project_memory.py`).**
  Added `mixer_fit_eq2_master` (7-band Fruity Parametric EQ 2 RBJ biquad optimizer + Fruity
  Limiter inter-sample True Peak ceiling guard, with optional checkpointed live `apply=True`), `mixer_analyze_sections` (section loudness,
  crest/LRA/stereo/energy contrast, Intro vs Drop health flags), pure-stdlib PNG spectrogram &
  energy-curve plotting, and `project_memory_get` / `project_memory_update` (atomic per-project
  `<Song>.flmcp.json` sidecar storing roles, target loudness/ceiling, musical context, and decisions).
- **MCP App Session Console (`session_console.py`, `ui://flmcp/session-console`).**
  Added `fl_session_console` (with MCP Apps `_meta.ui.resourceUri`) and the `ui://flmcp/session-console`
  HTML resource (`text/html;profile=mcp-app`, strict `default-src 'none'` CSP, zero external CDNs,
  JSON-RPC 2.0 `postMessage` bridge supporting both compact routers and flat tools for Refresh,
  Version Diff, Version Rollback, Patch Morph, and Checkpoint Rollback).
- **FLBench offline engine self-test & benchmark (`flbench.py`, `scripts/run_flbench.py`).**
  Added `fl_run_benchmark` and `scripts/run_flbench.py`, which run 50 end-to-end producer tasks
  across 10 categories against the offline engines without FL Studio running (50/50). The suite
  grew from 40 tasks in 8 categories to cover the v1.0 engines (transactions, Patch Mine grafting,
  automation clips, `.fsc` scores, one-shot synthesis and drum transcription).
- **Two new guided MCP prompts (8 in total).** *Version-Safe Arrangement Edit*
  (`version_safe_arrange`) walks `project_memory_get` → `project_tx_begin` →
  `plugin_patch_mine_search` → `project_tx_queue` → `project_tx_preview` → user confirmation →
  `project_tx_commit` → `project_memory_update`. *Master to a Reference* (`master_to_reference`)
  walks `project_memory_get` → `mixer_diagnose` → `mixer_listen` / `mixer_analyze_sections` →
  `mixer_fit_eq2_master` / `mixer_auto_match_reference` → `audio_loudness_report` →
  `project_memory_update`. *Review a Mix* now reads project memory and uses section analysis and
  the EQ2 master fitter; *Flip Audio to Drum & Bass* offers `audio_remix_to_flp` as the offline,
  ready-to-render option.
- **`flmcp doctor` v1.0 diagnostics.** Informational, read-only lines for Windows FL-only WASAPI
  process loopback (build 19041+, else endpoint-loopback fallback), the optional `[audio]` extra
  (numpy, scipy, soundfile, librosa located with `find_spec`, never imported, with the exact
  `pip install "flmcp-studio[audio]"` hint), the Patch Mine index (patch count, or a
  `plugin_patch_mine_index` hint) and Action Journal persistence (`FLMCP_JOURNAL_PERSIST` /
  `FLMCP_JOURNAL_PATH`).
- **Session Console live telemetry, diff & morph upgrades.** The `ui://flmcp/session-console`
  resource boots with the latest energy/meter telemetry when `session_console` provides it,
  alongside the version-diff and patch-morph views.
- **`live_check.py` v1.0 bridge reads.** Read-only live checks for `project.loadStatus`,
  `project.changedFlag`, `ui.snapMode`, `ui.browserNavigate` (`direction=0`) and
  `transport.stepEdit`; structured "not available" answers from older FL builds count as N/A.
- **Live Bridge & Window Additions (`device_FLStudioMCP.py`, `fl_windows.py`, `tools/ui.py`, `tools/transport.py`, `tools/project.py`).**
  Added `OnProjectLoad` tracking (`project_load_status`), `project_changed_flag`, FL Browser
  navigation/preview/select (`ui_browser_navigate`, `ui_browser_select`), global snap mode
  (`ui_snap_mode`), Step Edit mode + MIDI note passthrough (`transport_step_edit`), and Win32/macOS
  main-window title detection, Save-As dialog dismissal, and single-instance `.flp` reopening.
- **Persistent Action Journal & Global Undo Safety Guard (`action_journal.py`).**
  Added optional atomic on-disk journal persistence (`FLMCP_JOURNAL_PERSIST=1` / `FLMCP_JOURNAL_PATH`)
  with corrupt-file quarantine, and required explicit `allow_global_undo=True` in `fl_rollback`
  before firing FL Studio's unscoped global `project.undo` (while scoped mix checkpoints and
  deterministic inverses run without it).

### Changed

- **v1.0 model guidance.** The server instructions now teach project memory at session start,
  batched `tx_*` transactions with `versions` / `version_diff` / `version_rollback`, Patch Mine
  indexing and grafting, closed-loop mastering (`fit_eq2_master`, `analyze_sections`), one-shot
  synthesis and drum transcription, `.fsc` score I/O, Windows process-loopback capture and the
  Session Console.
- **Flat presets include the v1.0 project tools.** `core` (48 tools) adds project memory, the
  `project_tx_*` transaction tools and the version store; `lean` (63) and `mix` (77) add
  `project_memory_get` / `project_memory_update`. `compact` stays at 14 and `all` at 253.
- **Release metadata.** PyPI classifier `Development Status :: 5 - Production/Stable`; `server.json`
  documents `FLMCP_JOURNAL_PERSIST`, `FLMCP_PATCH_MINE_DB` and `FLMCP_USER_DATA_DIR`; the Claude
  Desktop `.mcpb` bundle gains a *Keep session history* option (`FLMCP_JOURNAL_PERSIST`) and states
  that it ships the core package: audio analysis, stems and EQ2 fitting need the `[audio]` extra
  through a local Python or `uvx --from "flmcp-studio[audio]"`.
- **Compact 14-tool surface covers all 253 capabilities (−92.4% schema footprint).**
  All 27 new typed tools route cleanly through the existing 14-tool compact default (28,810 chars
  vs. 378,010 chars for `FLMCP_TOOLSETS=all`), keeping tool count fixed at 14 while adding 11 new
  power engines.

### Fixed

- **FL 2026 unsaved-changes guard & crash-safe `.flp` commits (`tools/project.py`, `flp_transaction.py`, `fl_windows.py`).**
  Stopped gating `project.changedFlag` on the 5 s heartbeat (which goes stale on FL 2026 without
  `OnIdle`), switched commits to two-phase pending/finalized manifest persistence before replacing
  the `.flp`, restricted archived filenames to a strict version regex, and separated
  `reload_requested` from confirmed `OnProjectLoad` `reloaded` state.
- **Isolated `fl_run_benchmark` execution (`flbench.py`, `tools/meta.py`).**
  Running `fl_run_benchmark` inside a live MCP server now executes `python -m fl_studio_mcp.flbench`
  in a child process so `os.environ` and `bridge_client.get_client()` are never mutated mid-session.
- **Real remix BPM detection, stem overwrite guard & isolated silent capture (`stem_separation.py`, `drum_transcribe.py`, `live_audio.py`, `win_process_loopback.py`).**
  `audio_remix_to_flp` now estimates tempo from the source mix or drum stem (reporting `bpm_source`)
  instead of falling back to the style default on DSP harmonic stems; `overwrite=False` protects the
  default `<flp>_stems` directory; `backend="auto"` keeps FL-only silent captures isolated instead
  of switching to the full desktop mix; activation timeout releases `op_ptr` immediately.
- **Transient-I/O clobber protection, safe rollback ordering & live EQ2 readback (`project_memory.py`, `action_journal.py`, `ears_pro.py`, `tools/mixer.py`).**
  Transient `OSError` reads in project memory and the persisted journal can no longer overwrite
  saved state with empty defaults; `fl_rollback` stops at the first blocked entry unless
  `skip_blocked=True`; `mixer_fit_eq2_master(apply=True)` reads current EQ2/limiter values when
  omitted, refuses writing EQ boosts after the limiter, and holds ceiling when true peak exceeds target.
- **FL 2026 UI/bridge accuracy, Session Console flat-switch & binary FLP edge cases (`device_FLStudioMCP.py`, `session_console.py`, `prompts.py`, `flp_builder.py`, `patch_mine.py`, `fsc_scores.py`, `cli.py`).**
  Aligned `ui_snap_mode` codes with FL 2026 `midi.py` (with named grid values), mapped
  `ui_browser_navigate(tab=...)` to `FPT_Left`/`FPT_Right`, wired `passthrough_notes=False` in
  Step Edit, cleared stale `tool_actions` when switching Session Console from compact to flat mode,
  preserved `.fsc` note `group`, enforced pre-FL 12 & `ev 225` base safety for tracks `>= 64`,
  fixed prompt parameter names, and added `sounddevice` + UTF-8-safe stdout handling to `flmcp doctor`.

## [0.9.0] — 2026-12-09

14-tool compact default (−90.8% schema overhead vs. 226 flat typed tools), native macOS 14.2+ CoreAudio Process Tap live loopback (zero drivers), zero-click macOS `reg.xml` install/doctor parity & Accessibility dialog support, factory Plugin Database / AU discovery, 4-stem separation (Demucs MPS/CUDA/CPU + built-in DSP) with one-shot playable `audio_remix_to_flp`, closed-loop reference matching & unmasking, standalone FL 24–26 `.flp` song compiler with live-rendered Audio Clips, local semantic sample library indexer/similarity search, project-aware musical co-composer, and universal VST semantic sound design & patch morphing (verified live on Windows FL Studio 2026 and Apple Silicon macOS FL Studio 2026).

### Added

- **Native macOS 14.2+ live audio loopback via CoreAudio Process Tap (`mac_audio_tap.py`).**
  Added zero-driver live audio capture on macOS using Apple's `AudioHardwareCreateProcessTap`
  (compiled on-demand via Xcode CLT `clang` and content-hash cached), automatically isolating
  FL Studio's `OsxFL` process when running (or global system output otherwise) with `backend="coreaudio_tap"`
  and preferred under `backend="auto"` for `audio_capture_live`, `mixer_listen`, `mixer_compare_masking`,
  `mixer_auto_match_reference`, and `mixer_auto_unmask`.
- **Zero-click macOS `reg.xml` install & doctor parity (`mac_reg.py`).** `flmcp install` and
  `flmcp doctor --fix` now read and atomically update FL Studio's macOS registry mirror
  (`~/Library/Preferences/Image-Line/reg.xml`, creating a one-time `.flmcp.bak` backup) to
  auto-assign and enable `fLMCP Bridge` on macOS, plus inspect macOS Accessibility permission
  (`AXIsProcessTrusted`) and CoreAudio Process Tap readiness in `flmcp doctor`.
- **Hands-free macOS Accessibility & modal dialog handling (`fl_windows.py`).** Added
  `macos_accessibility_trusted()`, macOS `open_dialogs()` detection (including sheets and
  custom-drawn modal titles), macOS `answer_record_prompt()` dismissal for FL's Recording modal
  dialog, and `Cmd+Opt+Y` piano-roll script triggering in `_mac_piano_roll_script`.
- **Factory Plugin Database & Audio Units (AU) discovery (`plugin_database.py`).** `plugin_search`
  now merges FL Studio's factory bundle (`Data/System/Plugin databases/...` and legacy
  `Data/Patches/Plugin database`) alongside the user's `Plugin database` (including
  `Installed/Effects/AU` and `Installed/Generators/AU` on macOS).
- **4-stem audio separation & one-shot remix-to-FLP pipeline (`stem_separation.py`).** Added
  `audio_separate_stems` (neural Demucs with automatic Apple Silicon MPS / CUDA / CPU selection
  when installed, plus built-in zero-download STFT HPSS + Mid/Side + LR4 DSP separation) and
  `audio_remix_to_flp` (separates 4 stems, analyzes key/BPM/harmony, composes kick-locked 808
  + drums, places all 4 stems directly on Playlist lanes 1–4 as playable Audio Clips, and
  compiles a verified ready-to-render `.flp` remix project offline, `dry_run=True` by default).
- **Closed-loop iterative mixing & mastering engine (`mix_converge.py`).** Added
  `mixer_auto_match_reference` (live loopback Measure -> Compute Delta -> Apply Master EQ /
  headroom / stereo -> Re-Measure loop against a reference WAV or 7 calibrated genre profiles
  with monotonic error checking and automatic best-checkpoint rollback on True Peak overshoot)
  and `mixer_auto_unmask` (live A/B spectral clash detection -> targeted EQ pocket carving on
  the secondary track + optional low-end sidechain + before/after overlap verification).
- **Offline `.flp` song & template compiler (`flp_builder.py`) + binary note decoding.** Added
  `project_flp_build` to compile brand-new standalone FL Studio 26 `.flp` projects or enrich
  existing `.flp` files copy-on-write with Sampler/Audio Clip channels (real local WAV paths),
  stock generators, exact 24-byte `FL_PatternNotes` (event 224) binary notes, Mixer track names,
  and multi-section Playlist arrangements (`sections` shorthand + clips/markers), round-trip
  verified before atomic write. Extended `flp_parser` to decode `event 224` notes.
- **Local semantic sample library indexer & audio-similarity search (`sample_library.py`).**
  Added `audio_index_samples` (incremental SQLite index scanning FL Studio's factory/user/Browser
  sample folders with pure-stdlib WAV DSP + optional `[audio]` support for FLAC/OGG/MP3) and
  `audio_search_samples` (search by category, enharmonic-aware root key, BPM with half/double-time,
  character tags like `dark`/`punchy`/`subby`, and 8-D acoustic cosine `similar_to` ranking).
- **Project-aware musical context engine & multi-track co-composer (`compose_context.py`).**
  Added `gen_analyze_musical_context` (Krumhansl-Schmuckler key/scale inference, bar-by-bar chord
  detection, call-and-response gap windows, 16-slot groove extraction), `gen_compose_companion`
  (`bass_locked` with FL native slide notes, `countermelody`, voice-led `harmony_pad`, and
  `drum_variation` with bar 4/8 fills and 32nd hi-hat rolls), and `gen_transfer_groove`.
- **Universal VST/Synth semantic sound design & patch morphing engine (`sound_design.py`).**
  Added `plugin_map_controls` (cached 24-control canonical ontology mapper for stock and 3rd-party
  VST synths/FX), `plugin_shape_sound` (12 musical sound-design intents with backup snapshots and
  optional live loopback audio audition), and `plugin_patch_morph` (snapshot, list, restore,
  locked-group seeded `mutate`, and smooth A/B `morph`).

### Fixed

- **macOS FL Studio install & `reg.xml` discovery (`paths.py`).** `fl_install_dir()` now locates
  `/Applications/FL Studio*.app/Contents/Resources/FL` (with `FLMCP_FL_INSTALL_DIR` override),
  unlocking all factory `.fst` plugin/mixer presets, factory `Packs/`, and `.flp` macro auditing
  on macOS. `user_data_dir()` and `sample_search_dirs()` also read FL Studio's macOS registry
  mirror (`~/Library/Preferences/Image-Line/reg.xml`).
- **macOS CLI rendering hang (`fl_render.py`).** `project_render` now monitors `OsxFL` output
  header/size stability on macOS and terminates `OsxFL` cleanly once the export finishes instead
  of timing out when `OsxFL` remains open after writing the rendered file.
- **FL Studio Ogg-in-WAV factory sample decoding (`sample_library.py`).** Added transparent
  extraction and decoding of Image-Line's Ogg-Vorbis-in-WAV container (`0x674F`/`0x6750`), which
  accounts for ~94% of FL Studio 2026's bundled factory `.wav` Packs on Windows and macOS.

### Changed

- **Compact 14-tool mode is now the default (`FLMCP_TOOLSETS=compact`).** Consolidated the compact
  router surface from 16 to **14 tools** (4 discovery tools + 10 zero-overlap domain routers:
  merged `fl_mix_workflow` into `fl_mixer` and `fl_session` into `fl_project`) and made `compact`
  the default preset across the server, `Dockerfile`, `server.json`, and `mcpb/manifest.json`
  (bringing default tool count cleanly into TDQS's 3–15 sweet spot and cutting default schema
  overhead by ~90%). Set `FLMCP_TOOLSETS=all` (or call `fl_enable_toolsets`) for all 226 flat
  typed tools.
- **Router schema, annotations, and compact discovery polish.** Added explicit JSON Schema `enum`
  lists for every compact router's `action` parameter, computed per-router `destructive_hint`
  truthfully from member tools (`fl_transport` and `fl_playlist` are non-destructive), enriched
  `fl_search_tools` and `mixer_diagnose` results with direct `router`/`router_action` targets when
  compact mode is active, extended `mixer_bulk` ReDoS preflight to compact `fl_mixer` calls, and
  tightened router + discovery descriptions for sibling disambiguation and behavioral transparency.

## [0.8.0] — 2026-12-06

Compact router preset (−92.5% schema tokens) & dynamic toolset loading, live Windows WASAPI loopback audio capture & spectral masking analysis without closing FL Studio, fast scoped checkpoints & per-action rollback journal, user/factory `.fst` presets, 19 calibrated FX intents, sidechain/send/auto-fix macros, and offline copy-on-write `.flp` Playlist arrangement patching (213 default tools; verified live on FL Studio 26.2.0.5858, API 45).

### Added

- **Compact router preset & dynamic toolset loading.** Added `FLMCP_TOOLSETS=compact`
  (12 domain router tools + 4 core discovery tools = 16 tools, ~5.3k tokens — a 92% schema
  reduction vs. `all`'s ~71k tokens) with full Pydantic argument validation, `action="help"`
  signatures, and unambiguous short action aliases. Added always-available `fl_search_tools`
  (search the full catalog including unloaded groups) and `fl_enable_toolsets` (dynamically
  add/remove groups, presets, or individual tools with MCP `tools/list_changed` notification).
- **Live audio capture without closing FL Studio & spectral masking analysis.** Added pure-stdlib
  Windows WASAPI shared-mode loopback capture (`ctypes` COM, zero extra packages) plus
  cross-platform `sounddevice` input/loopback device support (e.g. BlackHole on macOS). Added
  `audio_list_loopback_devices`, `audio_capture_live`, `mixer_listen` (live section audition +
  BS.1770 LUFS / True Peak / LRA / 6-band tonal balance / reference diff), and
  `mixer_compare_masking` (sequential A/B solo capture and 8-band spectral clash analysis with
  automatic solo/mute/transport restoration).
- **Scoped fast mix checkpoints, pruning, and per-action session rollback journal.** Added
  `tracks=[...]` scoping to `mix_checkpoint_save` (and switched automatic checkpoints in
  `mixer_organize`, `mixer_gain_stage`, `mixer_apply_intent`, and `mixer_apply_chain` to capture
  only affected tracks, skipping plugin parameter paging on fader/routing-only edits). Added
  `mix_checkpoint_delete` (single delete or prefix pruning via `prune_prefix`/`keep_latest`),
  plus zero-overhead in-session write journaling (`fl_history` and `fl_rollback` supporting
  `checkpoint`, exact `inverse`, and FL native `project.undo` strategies).
- **User & factory `.fst` preset loading, expanded FX intents, and mixing macros.** Added
  `plugin_search_presets` (deduplicating user presets over factory presets under FL's
  `Plugin presets` and `Mixer presets`) and optional `preset` parameter on `mixer_load_effect`.
  Expanded calibrated FX intents from 15 to 19 (`de_ess`, `saturate_warm`, `stereo_widen`,
  `mono_bass`). Added `mixer_setup_sidechain`, `mixer_setup_send`, and `mixer_auto_fix`
  (all `dry_run=True` by default with scoped rollback checkpoints).
- **Offline copy-on-write `.flp` arrangement patching, asset audit, and version diff.** Added
  `project_flp_arrange` (places/replaces pattern clips, timeline markers, and Playlist track
  names in a new `.flp` copy while preserving untouched FL events including FL 26 `172` escape
  chunks byte-for-byte, verified by round-trip parse before atomic write), `project_audit_flp`
  (resolves `%FLStudioFactoryData%` / `%FLStudioUserData%` / `%Data%` macros, reports missing
  samples/plugins, unrouted channels, and unused patterns), and `project_diff_flp`.

### Improved

- `voice_to_midi.Note.as_piano_roll_note` now accepts optional `quarters_per_bar` (default `4.0`)
  instead of hardcoding 4/4 timing.
- Updated `README.md` tool-group counts (213 default tools) and `mcpb/manifest.json` preset guidance.

## [0.7.1] — 2026-12-05

Support for dynamic mixer FX slot counts (up to 25 slots per track) in FL Studio 2026.2, verified live on FL Studio 26.2.0.5858 (API 45).

### Fixed

- **Dynamic mixer FX slot capacity (FL Studio 2026.2+).** The bridge now queries
  `mixer.getSlotCount(track)` through a single `_slot_count(track)` helper (with a 10-slot
  fallback on older FL builds without the API) across `mixer.fxSlots`, `mixer.trackInfo`,
  `plugins.listMixerTrack`, `mixer.setSlot`, `mixer.loadEffect`, mixer layout/snapshot,
  and checkpoints instead of hardcoding 10 slots. `fx_intents.resolve_target` now
  validates explicit `slot` indices against the live `mixer.fxSlots` response instead of
  rejecting indices above 9, and reports full-rack auto-load errors accurately. Updated
  MCP tool descriptions, server instructions, and `docs/FL_API_2026.md` accordingly.

## [0.7.0] — 2026-12-02

Calibrated musical FX intents, pure-Python `.mid` import/export, Mix Doctor v3, bulk mixer & auto-organize workflows, zero-config macOS virtual CoreMIDI wake, and FL Studio 2026 exclusives (197 default tools).

### Added

- **Calibrated musical FX intents & level-aware dynamics.** `mixer_list_intents` and
  `mixer_apply_intent` expose 15 musical FX intents with dry-run previews, optional stock
  effect loading, track-output peak-aware compression/limiting thresholds, checkpointed
  application, readback verification, and unit-aware third-party control matching (including
  bare `Ratio` controls).
- **Pure-Python Standard MIDI File (`.mid`) import & export.** `piano_roll_import_midi` and
  `piano_roll_export_midi` read SMF formats 0 and 1 and write format 0 using only the
  standard library — preserving native project PPQ, score meter (such as `7/8`), and MIDI
  channel ↔ FL note color mapping, skipping muted notes by default (`include_muted`),
  reporting same-pitch overlaps, bounding untrusted input size/event/note counts, and
  validating `.mid`/`.midi` export destinations (including Windows extended-length paths and
  ADS/device-name rejection).
- **Bulk Mixer edits, auto-organize & named colors.** `mixer_bulk` applies validated,
  linear-time regex/index edits (mute, unmute, solo, unsolo, color, route, reset solos,
  unmute all) with `dry_run` preview; `mixer_organize` plans and applies insert allocation
  and optional stem buses with channel-identity-verified checkpoint rollback and unreadable-route
  guards. Named colors (e.g. `orange`, `cyan`) work across mixer, channel, pattern, and
  playlist color setters with strict validation on writes.
- **Mix Doctor v3 & 11 stock FX chains.** Added EQ overlap clash, missing high-pass filter,
  post-final-limiter FX ordering, and ungrouped-stem bus diagnostics to `mixer_diagnose`
  (tagging suggestions unavailable in `lean` mode), and expanded the stock FX catalog from
  5 to 11 chains.
- **Zero-config macOS virtual CoreMIDI wake.** Automatically creates an `fLMCP` CoreMIDI
  virtual source (`MIDISourceCreate` / `MIDIReceived`) when no matching destination exists,
  preserves the live virtual endpoint across `fl_reconnect`, distinguishes unverified virtual
  delivery (`midi_wakes == 0`) in `flmcp doctor`, and translates macOS AppleScript focus,
  missing-FL, and permission errors cleanly.
- **FL Studio 2026 exclusives & targeting consistency.** Added capability-gated
  `channel_reroll_loop_starter`, `playlist_select_tool` (including official `interpolate` /
  `EETool_IP`), and `piano_roll_set_timeline_selection`, plus explicit `channel`/`pattern`
  targeting on `voice_to_piano_roll`, `voice_notes_to_piano_roll`, and
  `gen_emit_drum_pattern_notes`.

### Fixed

- **Piano Roll safety & correlation.** Require successful explicit target selection across
  direct Piano Roll edits and generators, block target-switching controller calls (including
  `pattern_select`) while a Piano Roll request is queued, correlate pyscript state files by
  unique `request_id`, preserve original notes on failed appends (`clear_first=False`), and
  restore legacy `tsnum * steps_per_beat / 4` timing for compound step divisions.
- **Channel Rack global indexing & Python 3.14 compatibility.** Pass `useGlobalIndex=True`
  in `channels.setTargetFxTrack` for filtered Channel Racks and replace deprecated
  `Path.is_reserved()` in checkpoint validation (zero deprecation warnings on Python 3.14).

## [0.6.1] — 2026-11-29

Tool schema quality, sibling disambiguation, Glama inspection readiness, and refreshed demo.

### Improved

- **100% JSON Schema parameter descriptions and tool disambiguation.** Added explicit
  `Field(description=...)` metadata to all 463 parameters (including nested Pydantic
  `$defs` models and prompt arguments), cleanly dedented every tool docstring with
  `inspect.cleandoc`, and expanded action/usage/sibling guidance across all 188 default
  tools and server instructions.
- **Registry container, docs, and demo.** Added a minimal stdio `Dockerfile` alongside
  `glama.json` for automated MCP registry inspection, refreshed `docs/demo.gif` on FL
  Studio 26.1.7, and documented live macOS CoreMIDI verification results in `README.md`.

## [0.6.0] — 2026-11-29

Safe mixing, real audio ears, FL-native piano roll & rhythm controls, offline `.flp`
inspection, and CoreMIDI wake on macOS.

### Added

- **Mix checkpoints and verified rollback.** `mix_checkpoint_save`, `mix_checkpoint_list`,
  `mix_checkpoint_diff` and `mix_checkpoint_restore` (with `dry_run`) capture mixer
  controls, routing, EQ, FX slots and plugin parameters outside FL's scanned folders and
  verify restores by readback.
- **Section auditioning, auto-gain-staging and stock FX chains.** `arrangement_set_selection`
  and `arrangement_clear_selection` let `mixer_peak_watch` and `mixer_diagnose` loop a
  specific bar range (`start_bar`/`end_bar`) and restore the transport afterwards.
  `mixer_gain_stage` previews (`dry_run=true`) and applies peak-based fader staging after
  saving a checkpoint. `mixer_list_chains` and `mixer_apply_chain` load and tune five
  stock FL effect chains (`vocal_clean`, `drum_bus`, `bass_control`, `master_gentle`,
  `parallel_reverb`).
- **CLI rendering and BS.1770 loudness / reference analysis.** `project_render` now
  renders saved `.flp` projects (`wav`, `mp3`, `flac`, `ogg`) through FL Studio's CLI
  while interactive FL is closed. `audio_loudness_report` measures ITU-R BS.1770-4 gated
  LUFS, LRA, True Peak (4× oversampled dBTP), crest factor, 6-band tonal balance and
  stereo/low-end correlation. `audio_compare_reference` diffs a mix against a reference
  track with prioritized EQ, level and stereo suggestions.
- **Offline `.flp` inspection.** `project_inspect_flp` parses saved `.flp` projects in
  pure Python (including FL 26 extended events and 88-byte playlist rows), reporting
  metadata, sample and wrapped plugin paths, channel routes, patterns, mixer names,
  arrangements, playlist tracks, clips and markers in project ticks.
- **FL-native piano roll and FL 2025/2026 rhythm APIs.** Piano-roll notes and generators
  follow the score's meter (`tsnum`/`tsden`). Added `piano_roll_edit_notes` (filtered
  in-place edits) and native `slide`, `porta`, `color`, `fcut`, `fres`, `pitchofs`,
  `release` and `muted` fields. Added `channel_get_step_params`, `channel_set_step_param`
  (including `repeat` for hi-hat rolls), `channel_fill_steps`, `plugin_fpc_pads`,
  `pattern_move`, `pattern_duplicate_data`, track EQ in Hz/dB (`mixer_set_eq_band`
  `gain_db`/`freq_hz`/`bandwidth`), and timed note-offs on `channel_trigger_note`.
- **macOS CoreMIDI wake & repeat trigger.** Native `ctypes` CoreMIDI wake backend and
  IAC diagnostics in `flmcp doctor`, plus a best-effort frontmost `Cmd+Opt+Y` piano-roll
  trigger with manual fallback.
- **One-call overview, batches and curated toolsets.** Added `project_snapshot`,
  `fl_batch` (up to 32 ordered actions), and the `mix` preset (54 tools). Expanded `lean`
  (52 tools) with mixing and undo essentials.
- **CLI improvements.** Added Codex CLI config registration/removal (`--client codex`),
  `flmcp doctor --fix`, and opt-in Windows loopMIDI installation (`--install-loopmidi`).

### Changed

- Legacy guaranteed-fail API placeholders (9 tools) are hidden from the default catalog
  (188 supported tools) and require explicit opt-in via `FLMCP_TOOLSETS=all,unsupported`.
- Updated the *Project Overview* and *Review a Mix* prompts and server instructions to use
  `project_snapshot`, mix checkpoints, section auditioning and project-meter bars.

### Fixed

- `ComposeWithLLM.pyscript` now resolves its directory from `__file__` (matching the
  controller bridge), fixing OneDrive-redirected Documents and relocated FL user data
  folders. `file_bridge.py` resolves `FLMCP_USER_DATA_DIR` dynamically.
- Piano-roll menu navigation accounts for promoted single-script subfolders and detects
  duplicate script names instead of selecting the wrong entry.
- `audio_melody_to_piano_roll`, `gen_emit_dnb_groove` and `song_to_dnb_flip` accept
  `channel`/`pattern` targets, with independent `drum_channel`/`bass_channel`/`melody_channel`
  routing on `song_to_dnb_flip`.
- Stabilized `test_partial_response_is_retried` under CPU load and detached `loopMIDI`
  stdio handles during `install` / `doctor --fix`.

## [0.5.0] — 2026-11-23

Mixing by measurement: a mix diagnosis, peaks held over playback, faders in dB
and plugin parameters in their own units.

### Added

- **`mixer_diagnose`** reviews the whole mix and lists problems worst first:
  Master clipping or short on headroom, hot inserts, inserts that send nowhere,
  solos left on, bypassed slots and switched-off FX chains, muted inserts that
  carry channels, silent tracks, faders pushed above +3 dB and channels playing
  straight into Master. Each finding carries its evidence, a fix and usually
  the tool call that applies it. With `listen_seconds` it plays the song first
  and judges the loudest moment, not one instant. The *Review a Mix* prompt
  starts with it.
- **`mixer_peak_watch`** plays for a few seconds (or listens to what's already
  playing) and holds each track's loudest peak, in linear and dBFS.
- **`plugin_set_param_value`** sets a plugin parameter to a value in its own
  units, such as "-6 dB", "2.5 kHz", "120 ms" or "30%". The bridge searches
  the normalized value whose display text matches, in one FL callback, and
  reports `verified`, `clamped` and the parameter's range. It leaves
  non-numeric parameters unchanged.
- **`mixer_set_volume_db`** sets a fader in dB through FL's fader law and
  checks what FL then shows (within 0.05 dB).
- **Load effects into the mixer.** `mixer_load_effect` puts any effect from
  FL's Plugin database (FL's own or any plugin the Plugin Manager scanned) into a track's next
  free FX slot, by name. `plugin_search` lists the database. The
  `ui.launchAudioEditor` trick comes from karl-andres/fl-studio-mcp#10.
- **FX slot control.** `mixer_set_slot` turns a slot on or off and sets its
  mix (dry/wet). `mixer_set_slots_enabled` toggles a track's whole FX chain.
  `mixer_fx_slots` now reports each slot's state and mix.
- **`mixer_peaks`** reads the meters of one or every mixer track (linear, dBFS
  and a clipping flag), so a model can check levels while FL plays.
- **Recording options.** `transport_recording_options` and
  `transport_set_recording_options` read and set the metronome, count-in,
  wait for input, loop record and step edit, and toggle overdub. Peaks and
  overdub/loop record were suggested in #5 by @marcostolosa.

### Fixed

- `mixer_load_effect` loads presets from another drive than FL's (it copies
  them to the temp folder first, because FL takes only relative paths), uses
  the folder of the FL that runs the bridge rather than the registry's (which
  every installed FL version shares), and resolves relative preset paths.
- Resolving an effect by name matches names only, so "fruity delay" no longer
  also matches "Fruity Reeverb 2" through its "Delay reverb" category. Only a
  real "x64" suffix is stripped from plugin names ("Max64" stays).
- `mixer_set_slot` and `mixer_set_slots_enabled` report the state they set,
  because FL's readback lags within a call.
- `transport_set_recording_options` is no longer marked idempotent: it can
  toggle overdub.
- A Windows API buffer is freed even when looking up the Documents folder fails.
- The FL user data folder follows a Documents folder moved to OneDrive and the
  path in FL's registry settings. `FLMCP_USER_DATA_DIR` overrides it.

### Changed

- GitHub Actions run on their Node 24 releases.

## [0.4.0] — 2026-11-22

Works on FL Studio 2025 and 2026 again, on MCP SDK 2.x, and installs with one
command.

### Breaking

- **The PyPI distribution is now `flmcp-studio`.** `fl-studio-mcp` on PyPI belongs
  to a different project, and PyPI rejects `flmcp` as too similar to `f1-mcp`.
  Install with `uvx flmcp-studio install`. The command is `flmcp` (plus a
  `flmcp-studio` alias for uvx). The import package (`fl_studio_mcp`) and the
  legacy `fl-studio-mcp` command stay. The MCP client entry is renamed to
  `flmcp`, and `flmcp install` removes the old `fl-studio-mcp` entries.
- **The TCP bridge is gone.** FL Studio 2025/2026 run controller scripts in a
  sandboxed sub-interpreter without threads or sockets (#1). The bridge now
  uses a file transport (protocol 2). Re-run `flmcp install` so FL gets the new
  `device_FLStudioMCP.py`.
- **Requires `mcp>=2.3,<3`.** The server moved from the removed
  `mcp.server.fastmcp` to `mcp.server.mcpserver` (#3).

### Added

- **Claude Desktop bundle (`mcpb/`).** `npx @anthropic-ai/mcpb pack mcpb`
  builds `flmcp-<version>.mcpb`, a one-click install for Claude Desktop that
  runs the PyPI package with uv and exposes the tool groups and the timeout as
  extension settings. CI validates and packs it on every push.
- **File + MIDI-wake transport (protocol 2).** Atomic command and response
  files, a once-a-second heartbeat with bridge/FL/API versions, a
  cross-process lock, `time_ns` ids that survive clock rollback, stale-command
  suppression on FL start, batched actions, and fail-fast "bridge unavailable"
  when FL isn't listening. An optional CC 119 / ch 16 wake through a loopMIDI
  port named `fLMCP` brings round-trips down to tens of milliseconds.
  Thanks to @cgradusov (#2) and @marcostolosa (#4, #5), whose PRs first proved
  a file-based transport inside FL 2025's sandbox.
- **`flmcp` CLI.**
  - `flmcp install` copies the FL scripts into FL's real user data folder,
    creates the loopMIDI port, assigns the controller, and registers the server
    with Claude Desktop, Claude Code, Cursor and VS Code, backing up configs
    first.
  - `flmcp doctor` checks files, outdated scripts, the MIDI port and controller
    assignment, FL process, heartbeat, live ping and version mismatch.
  - `flmcp config` prints per-client snippets, including Codex.
  - `flmcp uninstall` removes everything again.
  - Running `flmcp` with no arguments starts the server, so `uvx flmcp-studio` just
    works.
- **The FL scripts ship inside the wheel**, so installing from PyPI/uvx needs no
  git clone.
- **MCP 2 features.** Every tool has a title and read-only / destructive /
  idempotent annotations, and returns structured output.
- **6 guided prompts:** *Make a Beat*, *Write a Chord Progression*, *Hum to
  Melody*, *Flip Audio to Drum & Bass*, *Review a Mix*, *Project Overview*.
- **Toolsets:** `FLMCP_TOOLSETS` (`all`, `core`, `lean` or any group list) and
  `FLMCP_DISABLE_TOOLS`. The new `fl_list_toolsets` tool lists them.
- **FL Studio 2026 API support** (gated, so FL 2024/2025 keep working):
  - `pattern_set_length`, which really sets the length now (in bars, beats or
    steps; FL's unit turned out to be steps, not beats as documented).
  - New `pattern_clear` tool, which empties a pattern's notes and steps.
  - `pattern_clone` can copy into a chosen pattern (`dest_index`).
  - New `channel_get_swing` / `channel_set_swing` tools for the Channel rack swing.
  - New `ui_show_picker` tool, which opens the plugin or project picker.
  - `project_metadata` reports title, author and genre.
  - `mixer_count` reports `insert_count`.
- `fl_introspect` tool, backed by the new `meta.introspect` bridge action. It
  lists which scripting functions the running FL build exposes, with optional
  docstrings.
- `fl_ping` warns when the bridge script inside FL is older than the server and
  tells you how to update it.
- `server.json` for the official MCP Registry (`io.github.geezoria/flmcp`).
- CI on Windows/macOS/Linux × Python 3.10/3.12/3.13 with a wheel smoke test,
  issue and PR templates, `CONTRIBUTING.md`, `SECURITY.md`, `AGENTS.md`, and a
  generated `docs/TOOLS.md` (`scripts/gen_tools_doc.py`).
- `docs/FL_API_2026.md`: FL 2026 scripting API changes (API 45).
- `scripts/live_check.py` (replaces `smoke_test.py`) runs every read-only tool
  against a running FL through the real MCP server. With `--write` it also runs
  the edits, each one restored afterwards, a pattern lifecycle, and every
  piano-roll tool on a scratch pattern. 104 checks pass on FL 26.1.7.

### Changed

- `scripts/install_windows.ps1` / `uninstall_windows.ps1` are thin wrappers
  around `flmcp install` / `flmcp uninstall`.
- Bridge, CLI and FL user data folder detection honour FL's *Shared data*
  registry setting and `FLMCP_BRIDGE_DIR`.
- Rewrote README, ARCHITECTURE and LIMITATIONS for the new transport.
- **Piano-roll tools need no setup on Windows.** The server runs ComposeWithLLM
  from the piano roll's Tools menu with posted window messages, so it doesn't
  depend on the script being the selected one, on focus, or on Ctrl+Alt+Y. FL
  doesn't come to the front and the mouse and keyboard stay free. It falls
  back to the hotkey, and results report which one ran in `trigger`
  (`tools_menu` or `hotkey`).

### Fixed

- Tool errors reach the model. MCP 2 replaces any exception that isn't a
  `ToolError` with "Error executing tool X", so the model never learned that a
  bridge call failed with, say, a bad index, or that a call timed out. Every
  tool now passes its error text on.
- Mixer tools check the track against the project's inserts. FL 2026 projects
  can have fewer than 125. FL raised a bare "Index out of range" for most
  calls, and `channel_route_to_mixer` silently routed to the last insert
  instead.
- `channel_solo` can unsolo. On FL 26.1.7 a second `soloChannel()` call
  doesn't undo a solo, so the other channels stayed muted. The bridge now
  unmutes every channel, as FL's own Solo button does. Found by an end-to-end
  run through Claude Code.
- `transport_play` reports the state it switched to. FL's `isPlaying()` lags
  within a callback, so the tool used to answer `is_playing: false` right after
  starting playback.
- When ComposeWithLLM doesn't answer, the piano-roll tools empty the request
  queue. Queued edits used to run on the next unrelated script run.
- `pattern_clear` no longer returns `cleared: false` after a successful clear.
  FL 26.1.7 clears without asking for confirmation.
- Pattern tools no longer treat `patterns.patternCount()` as the highest
  pattern index. It is 0 in a fresh project even though *Pattern 1* exists,
  so `pattern_set_length` and friends rejected valid patterns, and
  `pattern_create` / `pattern_list` could miss or overwrite patterns after a
  gap. Indices are now checked against `patternMax()`, and "in use" means
  having content or a custom name.
- `pattern_clone` reports the index FL really cloned into.
- `flmcp doctor` no longer reports a working bridge as broken on FL 2026.
  There, FL never calls the script's `OnIdle`, so the heartbeat only refreshes
  on MIDI wakes. Doctor now pings through a wake, and it treats a missing
  loopMIDI port as a real problem.
- Transport tools now act on the song while a plugin window has focus. FL
  sends `transport.start/stop/record` to a focused plugin that has its own
  transport, such as Edison, so `transport_stop` could leave the song playing.
  The bridge first moves focus to the Playlist and reports `refocused_from`.
  The automation recorder does the same.
- Automation recording works on FL 2026. Arming Record opens FL's "What would
  you like to record?" prompt. The recorder used to start playback in the same
  callback, which closed the prompt and cancelled the arm. Its points then
  failed with "Operation unsafe at current time", and the end of the run could
  leave Record armed. The bridge now runs the recording as a state machine over
  ticks. It arms, waits for the prompt to be answered, starts playback, and
  counts point times from there. It retries a point that hits "unsafe", then
  stops and disarms without ever arming Record again. On Windows the server
  answers the prompt with *Notes and automation*, and the result says so.
  Verified on FL 26.1.7: a mixer-volume ramp recorded into the pattern and
  played back. The heartbeat reports the recorder's state, and the client
  keeps waking FL until the run ends.
- Plugin tools work on FL 2026. `plugins.getParamValueString` takes at most 4
  arguments there, not the 5 in the API stubs, so `plugin_get_param` and
  `plugin_set_param` failed with a `TypeError`. `plugin_params` swallowed the
  same error and returned an empty list. The bridge now handles both forms, and
  `plugin_params` reports a failing parameter instead of dropping it. On a
  sampler or an empty slot the tools return `no plugin at …` with a hint.
  `plugin_set_param` returns the value it set, because FL reports a mixer
  effect's old value until the next callback. Verified on FLEX and on
  Emphasizer.
- `playlist_list_markers` lists marker names through
  `arrangement.getMarkerName`. It used to return nothing. FL exposes no marker
  positions.
- "Operation unsafe at current time" errors now name the FL dialog that is in
  the way (Windows). `transport_record` reports when the record prompt opened,
  and `ui_focused_window` returns `focused_form_caption`.
- `flmcp doctor` reports when more than one FL Studio instance is running.
  They share the bridge folder, so they race for commands and a single call
  can run in both.
- `flmcp install` now really assigns the controller. It also writes the MIDI
  input's `Type="-3"`, which marks a script controller. Without it FL ignored
  `ScriptFolder`, and users had to pick *fLMCP Bridge* in MIDI Settings by
  hand. `flmcp doctor` warns when an input names the bridge with another Type.
  Verified end to end on FL 26.1.7: with FL closed, the registry was reset to a
  fresh state, then install ran and FL started. The bridge answered without
  any clicks.

## [0.3.0] — 2026-06-17

### Added — polyphonic transcription (Spotify Basic Pitch)

- **`polyphonic=True` flag** on `voice_record_and_transcribe`,
  `voice_transcribe_file`, `voice_to_piano_roll`, `audio_analyze`,
  `audio_melody_to_piano_roll` and `song_to_dnb_flip`. When set, transcription
  uses Spotify Basic Pitch (ML, polyphonic) instead of the default monophonic
  pyin engine — so chords, guitar strums, piano and full-mix melodic content
  come through with overlapping notes preserved. Default stays monophonic
  (lightweight, no extra deps). This finally makes `song_to_dnb_flip`'s melody
  extraction faithful to chordal sources.
- New engine functions `transcribe_polyphonic()` and the pure, unit-tested
  converter `_basic_pitch_to_notes()` in `voice_to_midi.py`; `analyze_audio()`
  gained a `polyphonic` parameter. Verified end-to-end against the real Basic
  Pitch library (a C-major triad transcribes to 3 simultaneous notes).
- New `[polyphonic]` extra with the Basic Pitch runtime deps, and a
  `-Polyphonic` switch on the Windows installer.
  - **Note:** `pip install basic-pitch` is broken on Python 3.12 (it pins
    `tensorflow<2.15.1`, which has no 3.12 build). fLMCP installs Basic Pitch
    with `--no-deps` and runs inference on the **ONNX** runtime instead (no
    TensorFlow). The installer's `-Polyphonic` switch does this automatically;
    manual users run `pip install "fl-studio-mcp[polyphonic]"` (now `flmcp-studio[polyphonic]`) then
    `pip install basic-pitch --no-deps`.
- Tools now report which `engine` produced the notes.

## [0.2.0] — 2026-06-17

A correctness, robustness and testability pass. Every change below was verified
against the official [FL Studio API stubs](https://pypi.org/project/fl-studio-api-stubs/)
where it touches the FL API, and the offline test suite grew from 15 to 63 tests.

### Fixed — correctness bugs

- **Colors were red/blue swapped.** FL Studio stores colors as `0xRRGGBB`
  (verified via `utils.RGBToColor(255,0,0) == 0xFF0000`), but the bridge encoded
  and decoded them as `0xBBGGRR`. Every color set through fLMCP showed up with
  red and blue swapped in FL. `_color_to_int` / `_int_to_color_hex` now use the
  correct byte order, accept `[r,g,b]` lists, and mask the high byte on read.
  Covered by `tests/test_bridge_helpers.py`.
- **`channel_set_pitch` set the wrong thing.** It used `setChannelPitch` mode 0,
  which is a *factor of the pitch-bend range* (`-1..1`), not semitones — so a
  request for "12 semitones" clamped to max bend. It now uses mode 1 (cents,
  `semitones × 100`), the only non-broken semitone path in FL's API, and reports
  `pitch_semitones` + `pitch_cents`.
- **`channel_solo` / `mixer_arm` ignored the requested state.** Both FL functions
  are toggle-only, so passing `solo=true` / `armed=false` did nothing meaningful.
  They now read the current state and toggle only when it differs.
- **`playlist_mute_track` / `playlist_solo_track` ignored the requested state.**
  Now use FL's value argument (`-1` toggle, `0/1` set) to honor `muted` / `solo`.
- **`channel_*_step_sequence(pattern=…)` ignored the pattern.** FL's grid-bit API
  only reaches the selected pattern; the bridge now jumps to the requested
  pattern and restores the previous selection afterwards.
- **`ui_focused_window` returned garbage.** It called `ui.getFocused(-1)`, but
  that function reports whether a *specific* widget is focused. It now scans the
  known windows and returns the focused window name + `focused_form_id`.
- **`channel_mute` used inconsistent index space.** Reads used the global channel
  index while the write used the local index; both now use the global index, and
  the write uses FL's direct value argument.
- **`song_to_dnb_flip` sub-bass octave** comment/code/hint disagreed; aligned to
  MIDI 24–35 (C1–B1).

  The next group were all the same class of error — FL functions have a
  `mode` / `pickupMode` argument *before* `useGlobalIndex`, and the bridge was
  passing `True` (intending "global index") into that earlier slot:

  - **`channel_info.volume` was wrong.** `getChannelVolume(i, True)` set
    `mode=True`, returning the value in **decibels** from the local index, not
    the normalized 0..1 global value. Now `getChannelVolume(i, False, True)`,
    with `volume_db` reported separately.
  - **`channel_set_volume` / `channel_set_pan` set `pickupMode=1`** instead of
    using the global index. Now pass `(…, 0, True)` (pickup off, global index).
    Same fix in the channel-volume / channel-pan automation paths.
  - **`plugin_set_param` and the value-string read set `pickupMode`** instead of
    `useGlobalIndex` — channel-plugin parameters were read/written against the
    wrong index space. Now pass the explicit `pickupMode=0` slot.
  - **`channel_*_grid_bit` / step-sequencer ops used the local index**; now use
    the global index to match the rest of the channel API.
  - **`channel_quick_quantize` called `quickQuantize()` with no arguments**, but
    `index` is required — it would have raised `TypeError` in FL. Now passes the
    channel index explicitly.
- **`plugin_set_preset` / `playlist_refresh` called non-existent FL functions**
  (`plugins.setPreset`, `playlist.refresh`) — they would have raised
  `AttributeError`. Both now degrade gracefully with a clear note.
- **`ui_show_window("plugin")` used a bogus window id.** `midi.widPlugin` does
  not exist; FL has `widPluginEffect` (6) and `widPluginGenerator` (7). The
  window map now uses the real constants and adds `plugin_generator` /
  `plugin_effect` names.

  Every FL API call the bridge makes (224 references; 105 distinct real calls)
  was cross-checked against the official API stubs as part of this pass.

### Fixed — robustness

- **The server no longer needs the audio extras to start.** `numpy` / `librosa` /
  `sounddevice` / `soundfile` were imported at module load, so a base install
  (without the — previously non-existent — `[audio]` extra) failed to boot the
  *entire* server, killing transport/mixer/everything. These are now imported
  lazily, only when a voice/audio tool actually runs. Guarded by
  `tests/test_lazy_imports.py`.
- **Missing `[audio]` extra.** The README told users to `pip install
  "fl-studio-mcp[audio]"`, but `pyproject.toml` defined no such group. Added
  `audio`, `gui` and `dev` optional-dependency groups; the Windows installer now
  installs `[audio,gui]` by default (`-SkipAudio` to opt out).
- **Friendly errors when audio deps are missing.** Voice/audio tools return a
  structured `{ok: false, error: "...pip install fl-studio-mcp[audio]..."}`
  instead of an `ImportError` traceback.
- **Automation no longer freezes FL.** `automation_record_*` previously slept
  between points *inside `OnIdle`*, blocking FL's main thread and freezing the UI
  for the whole clip. Rewritten as a non-blocking scheduler that applies points
  by monotonic deadline across idle ticks; tools return immediately with
  `{"mode": "async"}`.
- **The FL bridge is now importable offline.** Its FL-only imports are guarded,
  so the pure helpers (color, position mapping, the handler table) can be unit
  tested without FL Studio.

### Added — features

- **Generators honor `channel` / `pattern`.** `gen_emit_chord_progression`,
  `gen_emit_melody`, `gen_emit_bassline` and `gen_emit_arpeggio` accepted a
  `channel` argument that was silently ignored. When the TCP bridge is online,
  the target channel's piano roll is now opened automatically before the notes
  are written.
- **Piano-roll tools accept optional `channel` / `pattern`** for the same
  auto-routing, matching the documented signatures.
- **`voice_notes_to_piano_roll` gained `quantize_grid_sec`** and validates the
  scale name.

### Removed

- **`fl_bridge/piano_roll/fLMCP_bridge.pyscript`** — dead, never installed, and a
  footgun: it tried to bind a second TCP server on the same port (`9876`) as the
  device script. Nothing referenced it.

### Tests / tooling

- New: `test_voice_to_midi.py`, `test_audio_analysis.py`, `test_bridge_helpers.py`,
  `test_audio_dnb.py`, `test_file_bridge.py`, `test_lazy_imports.py`; expanded
  `test_generators.py` and `test_server_build.py`. 15 → 63 tests, all offline.
- `pyproject.toml`: project URLs, classifiers, keywords, `[tool.pytest.ini_options]`,
  version bumped to `0.2.0`. Added a top-level `LICENSE` file (MIT).

## [0.1.0] — 2026-04-22

- Initial release: 159 MCP tools + 7 resources covering transport, patterns,
  channels, mixer, plugins, piano roll, playlist, arrangement, automation,
  project, UI, high-level generators, voice-to-MIDI and audio-file analysis.
- Drum-channel readability root cause (2026-12-28, build `1.0.0+batch13.4`): the live session's step-sequenced
  drums stored zero-length Piano Roll notes, which every read correctly rejected — presented as an opaque
  timeout. Reads now diagnose the score when validation fails, naming the zero-length count/first bar and the
  repair tool; the quarters_per_bar receipt ceiling covers FL's widest selectable meter (396) instead of 128;
  the offline builders refuse zero-length and >2^31-tick note extents; voice/GUI transcription emitters emit
  bars fields (correct placement on non-4/4 projects); emitter spacing fields reject non-positive values at
  the schema; transcription notes floor at a 16th; the loopback session console falls back to a live ping and
  resolves argv-launched projects via the launch-args witness before reporting offline/Untitled.
