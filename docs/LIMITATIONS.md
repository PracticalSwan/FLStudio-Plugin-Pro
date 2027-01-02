# fLMCP — Known limitations

The limits below include FL Studio's public Python API ([FL Studio API Stubs
reference](https://il-group.github.io/FL-Studio-API-Stubs/)) and implementation-specific behavior. A tool receipt is not proof of a successful audible or persistent change; verify actual state and output.

## Tool verification status

Tools are validated against the public API stubs. These labels describe API/stub coverage, not universal live execution. The [Batch 04 qualification](BATCH04.md) and [installed inventory](BATCH04_API_INVENTORY.md) record actual tested cases, pending operations and restrictions. Legend:

- ✅ **verified** — function exists in the public stubs, signature matches,
  the bridge calls it correctly.
- ⚠️ **limited** — works, but only partially (e.g. toggle-only, no read-back).
- ❌ **not exposed** — the FL Python API does not provide this; the bridge
  returns a structured error explaining the workaround.

Legacy placeholders for unavailable operations can be enabled with `FLMCP_TOOLSETS=all,unsupported`.

## Batch 04 corrective compatibility

The corrected host accepts controller native validation revisions 1–3 for affected step, routing and selection operations, requires revision 2 or 3 for pattern-length writes and revision 3 for recording-options writes, and the matching score script with score mutation protocol 2 for Piano Roll writes. Legacy installed scripts are not silently treated as corrected. Native score identity is not independently authenticated by the score API; selection/generation guards remain necessary. Exact tick matching is the default; wider tolerance and permission for multiple matches must be explicit. Native Quick Quantize is restricted; use the qualified score path after matching-script qualification. Global Undo is operator-controlled, not automatic recovery. A failed or ambiguous rollback must not be reported as restored. Matching corrected scripts passed representative live requalification at 96 PPQ and 4/4. A correlated explicit first-action pre-edit rejection with zero completed/applied actions is rejected, not uncertain; setter failures and partial execution retain recovery requirements. Native 192 PPQ / 3/4 and distinct multiple-channel selections were exercised; repeated event-editor calls can toggle the window closed, and the Windows host restores visibility before staging. Actual channel reorder and both controlled partial-insertion rollback paths passed on a three-channel disposable fixture. Targeted Windows reads use PID-bound deferred publication with fresh ready-state identity and selection checks; repeated reads and representative two-process local read concurrency passed. Immediately before publication and after callback, target checks bracket selected-channel/pattern readback with ready-state PID and controller identity; a newly queued request is not overwritten. Intermittent callback causes, arbitrary concurrent GUI changes and independent score identity remain conditional. API 45 missed project-load callbacks, so equal generation values are not proof of project identity. Project-bound remote access (the `read`/`tempo` opt-in profiles) stays restricted behind the fail-closed binding gate; since 2026-12-26 the default `full` profile serves the complete local surface without the binding ceremony by operator decision (see "Full remote access" below). Pattern-length requests require strict positive inputs and exactly one unit. Bar lengths depend on the actual project meter, not a fixed 32-bar host limit. Revision 2 requires a readable native timebase, a converted 1–512 step length and a positive `safeToEdit()` result before dispatch; a setter exception or mismatched native receipt remains unresolved. The limit follows the Channel Rack manual, not a qualification of every possible length. Matching revision 2 passed actual 192 PPQ / 3/4, 7/2 and 7/8 native pattern-length conversions and 1/512 step boundaries. The positive time-signature setter was subsequently qualified 2026-12-19 through the safe recovery workflow with independent score-script numerator/denominator pair readback (Batch 04 closing session); loaded alternate denominators alone still do not prove setter behavior.

## Per-area limits

### Stray FL tool dialogs (observed live 2026-12-27)

FL raises "Operation unsafe at current time" from every edit while any tool/form dialog is up — including
VCL forms the message-box scan used to miss. A Piano Roll Tools-menu trigger whose posted navigation keys
merge or drop can land Enter on a neighbouring row (observed live: "Piano roll - limiter / transposer"),
which opens such a dialog and no script at all. The trigger now refuses while a non-workspace FL form is
visible, closes only windows created by its own activation (workspace windows — plugin editors, the
browser, graph/MIDI editors — are exempt; a stray popup cascading from the same wrong activation is still
dismissed, and every closed window is logged at INFO with its class), scans up to ~1 s for late-appearing
dialogs, and reports the miss; a tool-form miss is definitive, so the staged write finalizes as
non-blocking `rejected` while a generic message dialog alone stays honestly `unknown`. The device rejects
Piano Roll and picker/browser actions pre-dispatch while a popup menu or "Piano roll - " dialog is
focused, and malformed picker/browser arguments reject instead of stranding a receipt; a window-navigation
action (`ui.openPianoRoll`/`ui.showWindow`/`ui.scrollToChannel`/`ui.showPicker`/`ui.browserNavigate`/`ui.browserSelect`)
that FL answers with a definitive error finalizes its receipt as non-blocking `failed` — but a stuck
write-class receipt still blocks every later write by design until it is reconciled
(`fl_reconnect(acknowledge_request_id=…)` automatically for tempo/Piano Roll receipts; `flmcp recover`
locally for everything else; an unreadable receipt file has no id — inspect and remove
`mcp_operation.json` locally as `fl_ping`'s hint directs). Keyboard navigation of FL's custom menus
remains inherently merge-prone; the callback receipt — never the posted Enter — remains the only proof a
script ran. Two environment residuals: the workspace-class set and the `"Piano roll - "` caption prefix
are live measurements on FL 26.2.1 — a future FL build that renames classes or captions can misclassify
(fail-closed: refusals, never silent edits); and an elevated FL Studio cannot be queried by the
non-elevated controller's CIM command-line read, so an argv-launched project then falls back to the
recent list and may refuse saves until FL runs at matching elevation.

### Patterns
- ✅ create (`setPatternName` on new index), rename, select, list, color,
  clone, find-by-name, next/prev
- ❌ `pattern_delete` — FL has no `deletePattern()`. Bridge soft-deletes by
  emptying the name; pattern remains in the pool.
- ✅ `pattern_set_length` (bars, beats or steps) and `pattern_clear` — **FL Studio 2026
  (26.1 / 26.1.3) or newer**, via `patterns.setPatternLength` /
  `patterns.clearPattern`. Older FL returns `ok: false` with a hint; there,
  length still follows the notes / step grid.
- ⚠️ `pattern_clear` cleared notes and steps at once on FL 26.1.7. An earlier
  check saw FL show a **Confirm dialog** first. FL (and the bridge) then wait
  until the user answers it, and the tool reports `pending_confirmation`.
- ✅ `pattern_clone` into a chosen pattern (`dest_index`) — FL 2026.1.1+.

### Channels

- Per-step graph edits and fills address the selected pattern and a global channel. Repeat accepts 0–14. Timed auditions send a note-off after up to 5000 ms on the server. MIDI and bridge latency affect the audible duration.
- ✅ name / volume / pan / color / mute / solo / route-to-mixer / step grid.
- ⚠️ `channel_set_pitch` — FL's `setChannelPitch` mode 2 ("semitones") is
  **broken** in the public API, and mode 0 is a factor of the bend range, not
  semitones. fLMCP therefore sets pitch in **cents** (mode 1, `semitones × 100`)
  and reports back `pitch_semitones` + `pitch_cents`. The result is clamped to
  the channel's configured pitch range, so large offsets may not fully apply.
- ⚠️ `channel_solo` — FL's `soloChannel` has no value argument (toggle only);
  fLMCP honours an explicit `solo=true/false` by toggling only when the current
  state differs.
- ⚠️ Step-sequencer get/set/clear for a **non-current** pattern — FL's grid-bit
  API only reaches the selected pattern, so fLMCP briefly jumps to the requested
  `pattern` and restores the previous selection afterwards.

### Playlist
- ✅ track vol/pan/mute/solo/name/color
- ❌ `playlist_place_pattern`, `playlist_delete_clip`, `playlist_list_clips`
  — FL's public API has no clip-level accessors (re-verified against the
  official 2026 scripting reference, API 46: the playlist module's only
  "clip" surface is performance-mode `triggerLiveClip`, which fires already
  laid-out live blocks — it cannot place a pattern clip on the timeline).
  The qualified alternative is the offline copy-on-write
  `project_flp_arrange`: placements take `{pattern, track, start_bar,
  length_bars}` with no pattern-loop cap (the 512-step pattern length cap
  does not bound clip lengths), writing an `_arranged.flp` for a fresh FL
  reopen. CRITICAL (live-proven 2026-12-29 by render measurement): a clip
  longer than its pattern's loop plays only the loop length - a 48-bar clip
  of a 512-step pattern rendered silent past bar 32. To arrange material that extends beyond the pattern's loop length (512
  steps — 32 bars in 4/4; the bar figure varies with the project meter),
  SPLIT the notes into a second pattern first (Pattern 1 kept byte-preserved, the bar-33+ notes moved
  into a new pattern via the builder's enrich path - enrich refuses
  existing indices, which is what preserves the original), then place both
  as clips (e.g. P1@1x32 + P2@33x16). The offline split + arrange + render
  + Song-mode rehearsal is the qualified 48-bar flow (b21 evidence).
- ❌ `playlist_delete_marker` — not exposed.
- ⚠️ `playlist_add_marker` — works via `arrangement.addAutoTimeMarker`.
- ⚠️ `playlist_list_markers` — names only (FL exposes no marker positions);
  use `arrangement_jump_marker(+1/-1)` to step through them.
- ⚠️ `playlist_refresh` — no general "repaint the playlist" function is exposed
  (FL repaints automatically); the tool is effectively a no-op that nudges
  performance-mode live clips where available.

### Arrangement
- ⚠️ `arrangement_jump_marker(direction)` — works (single function: `jumpToMarker`).
- ❌ `arrangement_select`, `arrangement_list`, `arrangement_current` —
  multi-arrangement switching is **not** exposed in the current stubs.

### Project

- **Name-only generators and silent exports:** On FL 26.2.1 build 5875, a fresh FLP built with a bare generator/plugin name (3x Osc) reopened as an empty Sampler and rendered silence. The name alone does not load full plugin state. Use a real local sampler source or qualified patch/state graft. Structural round-trip verification and successful render exit/file creation do not certify non-silent audio; measure the waveform and verify the loaded instrument. A sample-backed native edit/save/reopen/render workflow passed Batch 01.
- `project_inspect_flp` reads a saved file offline (including binary pattern notes, clips and marker positions in ticks, sample and plugin paths, and track names). Copy-on-write offline `.flp` patching and full song compilation are available via `project_flp_arrange` and `project_flp_build` (round-trip verified before writing); live in-place editing of an open project still goes through FL's controller/piano-roll bridge.
- The offline builder encodes note durations and Playlist clip lengths, not explicit pattern loop lengths. Pattern-level `length`, `length_bars`, `length_beats`, `length_steps` and `length_ticks` are rejected rather than silently ignored. After loading the verified project, use the supported live `pattern_set_length` operation if an explicit loop length is needed; note-level and clip-level lengths are unchanged.
- `project_new` and `project_open` require FL's UI. Legacy placeholders are
  available with `FLMCP_TOOLSETS=all,unsupported`.
- `project_render` exports a saved FLP through the FL executable. Close the
  interactive instance first. On Windows 26.1.7, another invocation exited
  successfully without producing a file. FL documents output name, folder and
  format switches. The default export follows the saved project context. A
  pattern-mode test project with an empty playlist produced audible pattern
  audio. Use the export dialog to force a mode or split mixer tracks.
  Batch 09 render-matrix boundaries (2026-12-23, FL 26.2.1 build 5875):
  CLI mp3 export failed on all 5 tested fixtures; tails are captured past the
  last event end; CLI renders export the default arrangement only, and
  per-channel stems require offline per-channel `project_flp_build`
  derivations; the sample rate is not stored in the FLP format the builder
  handles, so a render's rate cannot be pinned from the file alone.
  [Image-Line command-line export reference](https://www.image-line.com/fl-studio-learning-content/fl-studio-online-manual/html/fformats_save_export.htm#commandline_export).
- `project_save` verifies an unambiguous existing project, changed-file hash and cleared dirty flag. A byte-identical dispatch remains unresolved without automatic mutation or re-save. Use File > Save as in FL Studio to select a new destination. The MIDI `FPT_SaveNew` command creates a new version beside the project, so the bridge rejects Save As before dispatch. Projects opened from FL's command line (double-click included) never enter FL's recent-files list (observed live 2026-12-27), so resolution additionally reads FL's process command line and requires the launch-argument file to exist — and, for titles that do not name the file, to content-match the live fingerprint — before saving in place. [Batch 02 status](BATCH02.md) · [FL Studio File menu](https://www.image-line.com/fl-studio-learning/fl-studio-online-manual/html/menu_file.htm)
- Playback-verification windows (`mixer_peak_watch`, `mixer_diagnose`, level-aware
  `mixer_apply_intent`) start playback, hold peak meters for the requested seconds, and stop
  playback again when the window ends — an operator watching FL sees the transport stop even
  though nothing reacted to their input (live-checked 2026-12-27: minimize/restore, window
  clicks and wheel scrolling while playing do NOT stop transport on FL 26.2.1 with
  `1FL Studio ASIO`; the action journal showed the only stops were the windows' own). Keep FL
  untouched during a window for a full-phrase reading; if playback is stopped externally
  mid-window, the result now reports `transport_interrupted` and covers only the played
  portion — re-run for complete evidence.
- ✅ `project_undo` / `project_redo` via `general.undoUp/Down`.
- ⚠️ `project_undo_history` — returns `count / position / last / hint`
  (per-index entry names are not exposed by FL).
- ✅ `project_metadata`, `project_version` — version returned as both int and
  `major.minor.patch` string.

### Mix checkpoints and audition
- Checkpoints store values exposed by FL. A restore verifies the resulting values
  and reports remaining differences. An added FX can be bypassed. Removing or
  replacing a plugin, or restoring its private internal state, requires FL.
  Project titles can be empty. Restore into the same project.
- Section bars are 1-based, with an exclusive end, measured in the project's
  base time signature. With older FL versions peak watching seeks to the start.
  Gain staging and reports describe the audio heard during the measurement.
- Loudness analysis handles mono and stereo. A full 400 ms block is needed for
  integrated or momentary loudness and 3 s for short-term loudness or LRA.
  Silence and unavailable measurements return JSON null.
- Peak meters read through the bridge are re-read once when a value lands
  above 0 dBFS (FL's meter storage is written by the audio thread while the
  script thread reads it, so transient inconsistent values occur — observed
  live 2026-12-28 as a one-off master "4.2184"). Transients are replaced by
  the re-read; a value still above 1.0 after 30 ms is reported flagged
  `suspect` (the review snapshot carries the same flag as `peak_suspect`).
  Per FL's manual inserts cannot clip — only the Master track
  (or an ASIO-routed track) can — so insert readings above 0 dBFS report
  `over_0dbfs`, not `clipping`. The re-read sleeps 30 ms inside the FL
  script callback, which briefly widens the watch poll interval while any
  track is hot.
- Live capture backends are not all level-faithful (measured live
  2026-12-28 on an FL Studio ASIO setup: the Windows process-loopback tap
  sat ~9.5 dB below FL's native Master meter with dynamics preserved, while
  the desktop-loopback tap carried ~+4 dB of endpoint device processing
  that also compressed dynamics). `mixer_listen` calibrates every capture
  against the native Master meter over the same window and reports the
  offset; only captures within ±1 dB are `capture_trusted`, and
  `corrected_*` values elsewhere are advisory — never certification-grade.
  Captures carry `endpoint_volume`/`endpoint_mute` preflight metadata.
  `loudness_report` marks files under 30 s `measurement_scope:
  partial_window` and suppresses the target-gap flag there: integrated
  loudness is a whole-programme metric, and a quiet intro legitimately
  reads far below the track. Absolute certification-grade numbers need the
  offline render (`project_render`); the recorded "master meter ~4.5 dB hot
  vs render" boundary still deserves a render-anchored re-measurement.
  Reading per-app Windows session volumes through raw ctypes crashes
  (access violation inside AudioSes `GetSession`) — session volume reads
  must go through a proper COM wrapper (pycaw/comtypes). Since batch14 the
  `[audio]` extra includes `pycaw` (Windows-only) and `mixer_listen`'s
  preflight reports FL's session volume/mute plus the communications-ducking
  preference; a muted or attenuated FL session hard-fails the calibration
  with `fl_session_warning` instead of returning silently wrong numbers.
  Live-proven 2027-01-02: FL's session sat muted at 0.0 and endpoint
  loopback captured foreign apps; the bounded-offset explained-trust tier
  covers the stable FL-only process-tap attenuation.

### Mixer EQ
- ✅ `mixer_get_eq`, `mixer_set_eq_band` — use the real API (`getEqGain`,
  `setEqGain`, `getEqFrequency`, `setEqFrequency`, `getEqBandwidth`, `setEqBandwidth`). Hz and dB reads were checked on FL 26.1.7. Normalized inputs retain their existing handling.
- ✅ `mixer_route`, `mixer_set_send_level` — use `setRouteTo`,
  `setRouteToLevel`, `getRouteToLevel`, `afterRoutingChanged`.
- ✅ `mixer_select` — `setActiveTrack` (exclusive selection).

### Plugins

- `plugin_fpc_pads` enumerates the loaded FPC channel’s pads. Other generators return a structured response when they expose no pads.
- ✅ `plugin_is_valid / name / params / get_param / set_param / show_editor` —
  all map to the public API on already-loaded plugins. `setParamValue` takes
  `pickupMode` before `useGlobalIndex`. `getParamValueString` takes 5 arguments
  in the stubs but at most 4 on FL 26.1.7, and the bridge handles both. On a
  sampler or an empty slot the tools return `no plugin at …` with a hint.
- ✅ Preset navigation: `plugin_preset_count / next_preset / prev_preset`.
  Stepping wraps around, and FL applies preset changes after the stepping
  callback returns — `plugin_load_preset` therefore anchors at the init preset
  and verifies with a fresh parameter fingerprint after the step
  (live-proven 2026-12-21 on Fruity Delay 3).
- ❌ `plugin_set_preset` (jump to a numeric preset) — `plugins.setPreset` is not
  exposed by FL's public Python API. The tool returns a structured error
  pointing at `plugin_next_preset` / `plugin_prev_preset`.
- ✅ **Loading effects into a mixer slot** — `mixer_load_effect` finds the
  plugin in FL's Plugin database (`plugin_search` lists it) and loads its .fst
  preset with `ui.launchAudioEditor`, which puts it in the track's next free
  slot. The Plugin Manager must have scanned third-party plugins first. Verified
  on FL 26.1.7. Loading an unvetted `.fst` is an operator-present action: a
  missing-plugin preset opens the modal error dialog described above.
  `mixer_set_slot` turns a slot on or off and sets its mix.
- ❌ **Loading instruments (generators) into the channel rack** — no API. On
  FL Studio 2026, `ui_show_picker("plugin")` opens the plugin picker so the
  user can choose one in a click; after that fLMCP fully automates the
  parameters.

### Piano roll
- Step-sequencer channels export zero-length notes: FL's native step grid
  (`channels.setStepSequence` / `setGridBit` / fill / reroll and the
  step-seq emitter) stores grid steps as 0-length Piano Roll notes, and the
  receipt gate correctly rejects any export containing one (a 0-tick note is
  indistinguishable from export corruption). Consequence: after programming a
  channel through the step grid, `piano_roll_read`/`export_midi` on that
  channel fails until the notes are lengthened once via
  `piano_roll_edit_notes` (`duration_bars` >= 1/16, e.g. 0.0625) — lengthen
  ALL of them in a single call, since a partial repair leaves the score
  unreadable and a mutating receipt can strand as blocking unknown; failing
  reads name the zero-length count and first bar instead of an opaque
  timeout. Live writes through the Piano Roll itself cannot create 0-length
  notes (the pyscript rejects sub-tick durations, and the offline builders
  refuse them too).
- ✅ add / delete / clear / read / quantize / transpose / humanize /
  duplicate — all via `flpianoroll.score` (verified live on FL 26.1.7).
- ✅ On Windows the server runs `ComposeWithLLM` from the piano roll's *Tools*
  menu with posted window messages: no setup, no focus change, and it doesn't
  touch the mouse or keyboard. A piano roll must be visible; tools given a
  `channel` open it. Windows uses the targeted Tools menu only; it no longer
  sends a global hotkey as a fallback. Duplicate script names are ambiguous.
- ✅ **P1 fixed (2026-12-26): the Tools-menu drift was unpaced key posting.** FL's
  custom two-column Tools menu (native tools left, scripts right) merges
  back-to-back posted key events, so the unpaced Up-press sequence landed fewer
  rows than posted and Piano-roll script tools hit wrong menu rows (unknown
  receipts, occasionally wrong factory scripts). `_post_keys` now paces every
  press (60 ms) and the menu settle is awaited before the mutation trigger;
  measured live: 3/3 lease consumptions at the derived row paced, unpredictable
  misses unpaced. Evidence: `evidence/round3/deadlock_resolution_20261225.jsonl`
  (private). Residual risk: a wrong-row launch can still happen (a factory
  tool dialog may open between drills) — never retry a failed trigger blind;
  close any factory dialog and let the fail-closed refusal gate handle it.
- ⚠ **Tracked-write receipt lag (observed 2026-12-26):** through the MCP-server
  path, the first write after a rapid burst of writes can return an in-result
  `unknown` status with no FL-side log line and no native change (the wake/consume
  window was missed). The write did not apply: inspect native state, then resolve
  with `flmcp recover --acknowledge-inspected REQUEST_ID`. Fail-closed as always;
  do not assume the mutation landed.

- Requests are single-use and expire within 15 seconds. Failed triggers and
  missing or malformed receipts empty the pending queue and return an unknown
  outcome; inspect the original score before retrying. For recovery, the
  automatic first path is `flmcp recover --verify-readback REQUEST_ID` (late
  receipt → reconciled; export matching the captured pre-state digest →
  `not_applied`; ambiguous → stays blocked), with `--acknowledge-inspected` as
  the explicitly reviewed fallback. An already-running script may still
  finish. Unbound legacy staging is disabled.
- The Piano Roll Score API does not expose an authoritative project/channel/
  pattern identifier. For explicit targets in a controller-backed MCP workflow,
  verify controller generation and selected channel/pattern before and after
  dispatch, and check the FL process in the script. A successful receipt reports
  selection verification separately from direct score identity; do not switch
  projects or scores manually while an edit runs.
- macOS uses its existing targeted shortcut helper with Accessibility permission;
  this corrective implementation has not been live-qualified on macOS. A
  failed trigger does not leave an indefinite manual edit queued.
- Note and generator times follow the active score’s base meter. An individual
  note can carry FL’s slide, portamento, color, cutoff, resonance, fine pitch,
  release and mute flags. Per-marker meter changes are outside this conversion.

### Transport constants
The bridge gracefully degrades if specific `midi.FPT_*` / `midi.REC_*`
constants are missing in your FL build. Affected tools return `{ok: false,
error: "...not available"}` rather than raising.

- `transport_tap_tempo` needs `FPT_TapTempo`
- `transport_toggle_metronome` needs `FPT_Metronome`
- `transport_toggle_countdown_before_recording` needs `FPT_CountDown*`
- `transport_jog` needs `FPT_Jog`
- `transport_set_time_signature` uses `general.setNumerator` and `general.setDenominator`, or legacy `REC_MainTimeSigNum/Den` on older versions
- `project_save` needs `FPT_Save` (FL 20+ has this)

### Journal rollback

Automatic journal rollback is limited to a tempo edit with recorded before/after values, matching controller/project generation, idle transport, an exact native precondition and verified restoration. Other inverses, checkpoints and legacy global Undo require manual reconciliation; old opt-in flags do not override this rule. Explicit native Undo and checkpoint restoration remain separate intentional tools. Inspect current state and intervening changes before using either.

### Interrupted version-store migration

A missing or invalid format marker in the legacy `.lock` directory blocks access. Do not remove the directory, adopt it on age alone or replace a legacy file lock. For an independently proven interrupted initialization, stop all version-store writers (including legacy clients), retain a backup, verify the exact store and the regular, empty, non-linked fence directory, and use an authorized local maintenance operation to create only its absent `format` file exclusively. Its exact bytes are `flmcp version store: kernel lock .lock.v2
` (UTF-8, LF). Flush and verify the marker, leave the directory intact, then retry with the matching current build. An unexpected file, partial marker or ambiguous ownership requires separate review; never overwrite it. The empty-fence regression exercises refusal, reviewed marker creation and continued legacy exclusion.

### Automation recording

`automation_record_*` requests are blocked before arming. The FL Studio 2026 API 45 transport reports whether recording is active, and its documented controls provide no readback of the recording filter. The bridge cannot confirm that Automation is enabled with Audio, Notes, and Clips disabled. FL's manual recording workflow and filter settings remain available in FL Studio. Ordinary bridge playback refuses to start when the native recording state is armed. Explicit recording intent (`allow_audio_recording=true`) is required to arm Record or start playback while armed; disarming is allowed without it. This flag is a tool intent declaration, not authentication or proof of audio consent. The bridge does not certify the recording filter, manual recording markers or other independently configured native capture paths. [MIDI scripting reference](https://www.image-line.com/fl-studio-learning/fl-studio-online-manual/html/midi_scripting.htm) · [Recording filter](https://www.image-line.com/fl-studio-learning/fl-studio-online-manual/html/toolbar_panels.htm)

### Colors
- ✅ Set/read on patterns, channels, mixer and playlist tracks. FL stores colors
  as `0xRRGGBB`; fLMCP accepts `#RRGGBB` / `rgb(r,g,b)` / `[r,g,b]` / int and
  always returns `#RRGGBB`. (Versions ≤ 0.1.0 swapped red and blue — fixed.)

### Voice / audio transcription
- ✅ Monophonic (default): `librosa` pyin — light, no model, great for humming /
  single melodic lines.
- ✅ Polyphonic (`polyphonic=True`): Spotify Basic Pitch — chords, strums,
  full-mix content. Optional `polyphonic` extra.
- ⚠️ **Basic Pitch install on Python 3.12:** `pip install basic-pitch` fails —
  it pins `tensorflow<2.15.1`, which has no Python 3.12 build. fLMCP installs it
  with `--no-deps` and runs inference on the **ONNX** runtime (no TensorFlow).
  Use `install_windows.ps1 -Polyphonic`, or install this checkout with its extra
  (`uv pip install -e ".[polyphonic]"`; do NOT `pip install flmcp-studio` — that PyPI
  name belongs to an unrelated upstream package) then `pip install basic-pitch --no-deps`.
  When Basic Pitch is absent, `polyphonic=True` returns a structured install
  hint and the monophonic engine still works.

### File transport
- One command at a time. Calls from every MCP client on the machine are
  serialized through `mcp_command.lock`, which keeps FL's main thread
  predictable. Use batched actions (the server does this internally where it
  matters) rather than many tiny calls.
- If the bridge's heartbeat is older than 5 s the server refuses to queue a
  command and returns `bridge unavailable` — nothing is left waiting to fire when
  FL comes back.
- Large payloads (full channel rack / mixer dumps) are fine; commands are capped
  at 16 MiB.

### Latency
With the `fLMCP` loopMIDI wake port, a round-trip is typically a few tens of
milliseconds (FL 2026.1.7: median 42 ms, p95 56 ms). FL 2026 does not call the
script's `OnIdle`, so without the wake port the bridge never sees commands.
Older FL versions that call `OnIdle` answer without it, at FL's idle rate.

### Modal dialogs
Some FL functions open a modal dialog (arming Record asks what to record,
`pattern_clear` has been seen to ask for confirmation, and loading an `.fst`
whose plugin is not installed opens FL's "plugin couldn't be found or opened"
error — live-proven 2026-12-22: the load does not land, the slot stays empty,
and the bridge waits ~10 minutes until a human answers). While a modal is open
FL's UI thread, and with it the bridge, waits.
Calls time out until the user answers it in FL.

### Final-audit transport and persistence boundaries

Loop-mode requests require explicit song or pattern. When native callback readback is delayed, standalone requests use an independent correlated status read before reporting success. An unmatched outcome blocks subsequent mutations; do not retry the toggle. A valid meter dispatch remains unknown until local inspection and reconciliation because both meter values are not authoritatively readable through the qualified API. Use standalone operations for changes requiring separate verification. A named project not found in recent projects reports project_path_unverified. Save never guesses a destination. Save dispatch (including a legacy dispatched receipt) blocks writers until verified disk persistence or explicit local disposition; byte-identical or unverified saves require inspection and explicit local disposition, without automatic tempo changes or redispatch. Save As remains manual.

### Full remote access (default profile `full`)

Since 2026-12-26 the tunnel default (`full` profile) serves the complete local surface to authenticated remote clients: remote mutations — compose, Piano roll, mixer, save, playback/recording control — are possible by design. The fail-closed receipt model applies identically to remote and local callers (pending/unknown/partial states block all mutations until resolved; `flmcp recover --verify-readback` resolves Piano-roll receipts), the transport is always authenticated, and tunnel sessions persist a durable action journal (`FLMCP_JOURNAL_PERSIST=1`) so remote mutations are auditable. The stop-and-recovery cautions in the next section still apply to the restricted opt-in profiles (`read`/`tempo`).

Published OpenAI Secure MCP Tunnel budgets (2026-06 documentation) bound every remote call: a 120-second absolute request deadline (progress notifications do not extend it — long renders and metering watches must stay inside it or run locally), a 10 MiB serialized envelope (tool results returning large state — full piano-roll reads, big batch results — must stay under it), and 600 requests/minute per tunnel identity (multi-client bursts share that allowance). Tool annotations matter on ChatGPT: every tool carries `readOnlyHint`/`destructiveHint`/`idempotentHint` from the registrar, and ChatGPT treats unannotated writes as confirm-required — keep new tools registered through the `read`/`write` decorators.

### Stop and recovery boundary for restricted remote profiles (read/tempo)

The remote profile exposes no playback, stop, Record, capture, Save, Undo, arbitrary RPC or recovery. If an interrupted operation leaves a local project playing or recording, first identify the original FL instance and project. Use the local FL transport Stop control, independently verify playback and recording activity, and disarm Record only after confirming its current armed state. Inspect actual native state and file persistence as applicable. Preserve the unresolved receipt; for Piano-roll receipts the automatic first path is local flmcp recover --verify-readback REQUEST_ID (late receipt → reconciled; export matching the captured pre-state digest → not_applied; ambiguous → stays blocked), with local flmcp recover --acknowledge-inspected REQUEST_ID for the same generation remaining the explicitly reviewed fallback, or the existing explicitly reviewed changed-target abandonment procedure. A disposition is not evidence of successful execution. Never replay the previous toggle or mutation blindly. Remote playback/recording remains unavailable.

See [restricted remote preflight](BATCH03.md). Windows is the initial qualified environment; the dedicated remote entrypoint is not yet qualified on macOS.

Recording-options revision 3 validates the full toggle plan before dispatch and rejects coercive inputs. Positive revision 3 native execution was live-qualified 2026-12-19 (metronome/countdown toggles with independent readback; Batch 04 closing session). Post-dispatch failures remain uncertain. Independently read back actual switches; overdub has no getter. Step Edit can switch the transport to Pattern mode; verify and restore mode when required. Native absolute tick seeking was exercised while stopped, not all seek units or boundaries.
