---
name: mixing-balance
description: Balances and routes an FL Studio mix through this server's Mixer tools — bus organization, dB gain staging, high-pass policy, complementary EQ, sends and kick-locked sidechain — and proves the result with executable acceptance checks. Use when asked to mix, balance, gain-stage, clean up mud, organize mixer buses or inserts, build sends, sidechain bass from kick, or prepare a mix for mastering.
metadata:
  sources: FL Studio Mixer manual (Image-Line), reviewed 2026-12; tool registry src/fl_studio_mcp/tools/ verified 2026-12 on branch batch-04-qualification
---

# Mixing and balance

Balance levels, carve frequency space, organize buses, and keep headroom so the
Master fader peaks in a safe window. Every edit goes through this server's
verified Mixer tools; every claim below is checked by a tool readback, not by
hope.

## Call convention

Calls below use the default compact toolsets: `<router>` plus `action` and a
JSON `args` object, e.g. `fl_mixer(action="set_volume_db",
args={"track": 3, "db": -2.0})`. On flat toolsets the same call is the dotted
tool name, e.g. `mixer_set_volume_db(track=3, db=-2.0)`. Action names are
verified against `src/fl_studio_mcp/tools/` (2026-12). `action="help"` lists
schemas. Run `fl_ping` first; every Mixer action needs the live FL bridge.

## Source facts (FL Studio Mixer manual, Image-Line)

- FL provides 500 Mixer inserts plus Current and Master. Channels link to
  inserts with Ctrl+L (Ctrl+Shift+L links sequentially); any insert can route
  to any other insert, which is how buses and groups are built.
- Sends are post-fader by default; pre-fader tapping requires Fruity Send.
- A send level of 0% is not silence — it is a sidechain-only path: the signal
  feeds the destination's sidechain input without adding audio.
- Each insert carries 25 FX slots (10 on older FL builds) and a built-in
  3-band EQ.
- Insert tracks essentially cannot clip — FL enforces headroom at the Master
  and on ASIO-routed tracks. Protect the Master, not every insert.

## Server facts

- `set_volume_db` verifies readback within 0.05 dB and returns `volume_db`,
  `clamped`, `verified`. Faders span -inf to about +5.6 dB; 0.0 dB = unity.
- `diagnose` checks Master headroom, hot inserts, unrouted channels, stray
  solos, bypassed slots, overlapping EQ boosts, missing low cuts, FX order,
  and ungrouped drums/vocals. Each finding carries `evidence`, `fix`,
  `tool`, `args`.
- `listen` captures live loopback audio and returns full BS.1770 metrics
  (integrated LUFS, true peak, tonal bands, stereo correlation) without
  closing FL. `audio_loudness_report` (router `fl_audio`, action
  `loudness_report`) measures a rendered file with the same ITU BS.1770
  gating; it is cross-validated against ffmpeg ebur128 (bound <= 0.1 LU,
  qualified max delta 0.046 LU).
- Live `peaks`/`peak_watch` meters are NOT absolute level transfer — treat
  them as relative balance evidence only. Absolute peaks come from
  `project_render` + `loudness_report`.
- `load_effect` loads effects by Plugin-database name or `.fst` preset. An
  unvetted `.fst` naming a missing plugin opens a modal FL error dialog that
  blocks the bridge until a human answers — load unvetted presets only with
  the operator present. Presets on another drive are copied to FL's drive and
  retried automatically.

## Workflow

Work top to bottom. Do not polish EQ before levels and routing are right.

### 0. Preflight and rollback point

1. `fl_ping`. If FL is closed, ask the operator or stop — live mixing needs
   the bridge.
2. `fl_mixer` action `checkpoint_save`, `args={"name": "pre-balance-v1"}`.
   Full-mixer snapshot; restore with `checkpoint_restore` (preview first with
   `dry_run: true`).
3. `fl_mixer` action `diagnose` with `listen_seconds: 0` for a read-only
   problem inventory before touching anything.

### 1. Organize the template

Community default (tune freely): a drum / bass / music / vocal / fx bus
template. `fl_mixer` action `organize` with
`args={"create_buses": true, "dry_run": false}` assigns Master-feeding
channels to named inserts, colors roles, and builds role buses for groups of
two or more inserts. It preserves existing sends, saves a `pre-organize`
checkpoint, and verifies the layout. Preview with `dry_run: true` first; it
returns `plan`, `channel_assignments`, `buses`, `notes`.
Inspect `channel_assignments` and rerun `diagnose` after applying.

For one manual link use `fl_channels` action `route_to_mixer`, or from the
Mixer side `fl_mixer` action `link_to_channel`.

### 2. Gain stage into the Master window

Community default (tune freely): Master peak -6..-3 dBFS pre-master;
`gain_stage`'s tool default of -6 dBFS sits at the window floor.

1. `fl_mixer` action `peak_watch` with `args={"seconds": 8}` over the loudest
   section to rank inserts by held peak.
2. `fl_mixer` action `gain_stage` with
   `args={"listen_seconds": 8, "dry_run": true}` (defaults: inserts -12 dBFS,
   Master -6 dBFS). Review `adjustments`, then rerun with `dry_run: false`.
   Applying saves a `pre-gain-stage` checkpoint, stages inserts first, then
   Master, and returns `verified_peaks_dbfs` plus `master_verified`.
3. If the user overrides the target dBFS values, follow the user.

If `master_verified` is false after applying, pull the loudest insert down
with `set_volume_db` instead of pushing Master up.

### 3. High-pass policy

Community default (tune freely): high-pass every non-bass, non-kick channel
at 40-120 Hz. Choose the corner from the arrangement: 40 Hz sparse mix,
60 Hz typical, 80-120 Hz dense or dark mixes.

- Quick approximation: `fl_mixer` action `set_eq_band` with
  `args={"track": N, "band": 0, "gain_db": -3.0, "freq_hz": 90}` (low-shelf
  cut). The built-in EQ is a shelf, not a true high-pass.
- Proper filter: `fl_mixer` action `load_effect` with
  `args={"track": N, "plugin": "Fruity Parametric EQ 2"}`, then find the
  band controls with `fl_plugins` action `find_param`
  (`args={"index": N, "slot": S, "location": "mixer", "name_contains": "freq"}`)
  and set type/frequency with `plugin_set_param_value` (real units, verified
  within 1%).
- The built-in 3-band EQ takes normalized `bandwidth`, not Q. For Q-numbered
  moves use Fruity Parametric EQ 2.

### 4. Complementary EQ

Community default (tune freely): cuts of 1.5-4 dB with Q 1-4; boost only
after cuts fail. Find clashes with `fl_mixer` action `compare_masking`
(`args={"track_a": A, "track_b": B, "seconds": 3, "start_bar": X,
"end_bar": Y}`) — it solo-captures both tracks over the same phrase and
reports overlapping energy. Fix with cuts on the less important track, then
re-run to confirm the overlap dropped. `fl_mixer` action `apply_intent`
(e.g. `intent: "de_mud"`, discover via `list_intents`) applies calibrated
moves with a dry run and checkpoint.

### 5. Buses and sends

- Route a bus: `fl_mixer` action `route` with
  `args={"src_track": 1, "dst_track": 5, "enabled": true}`, then
  `set_send_level` (`level: 0.8` = 0 dB unity send). Disconnecting a track
  from Master without another route silences it — `diagnose` flags that.
- Parallel reverb or delay return: `fl_mixer` action `setup_send` with
  `args={"source_tracks": [2, 3], "dry_run": false}` allocates a return
  insert, wires every source at `send_level` (default 0.25), loads the
  100%-wet effect, and checkpoints. Sends are post-fader by default (FL
  manual); pre-fader taps need Fruity Send.

### 6. Sidechain

Community default (tune freely): duck 2-6 dB, bass-from-kick only, never the
full mix. `fl_mixer` action `setup_sidechain` with
`args={"source_track": 1, "target_track": 2, "style": "duck",
"dry_run": false}` routes the 0% sidechain send (see source facts), reuses
or auto-loads Fruity Limiter, sets threshold/ratio from a measured source
peak when `measure_seconds` is given, and saves a scoped checkpoint.
Styles: `gentle` (2.5:1 transparent), `duck` (4.5:1, default), `pump`
(8:1 EDM). It reports `sidechain_input_bound` honestly when the plugin needs
a one-click sidechain selector assignment in FL's UI — tell the operator.
Never target Master (0) as the duck destination.

### 7. Verify

Run every acceptance check below. Then `fl_mixer` action `checkpoint_diff`
with `args={"name": "pre-balance-v1"}` to review every changed track before
calling the mix done.

## Defaults

| Parameter | Default | Range | Why |
|---|---|---|---|
| Master peak (pre-master) | -6 dBFS | -6..-3 dBFS | headroom for mastering; FL clips at Master |
| Insert peak target | -12 dBFS | -18..-9 dBFS | leaves summing room on the bus |
| HPF corner | 60 Hz | 40-120 Hz | removes inaudible rumble that eats headroom |
| Complementary EQ cut | 2.5 dB | 1.5-4 dB | audible but reversible; boosts come later |
| Cut Q | 2 | 1-4 | narrow enough to dodge resonances, wide enough to stay musical |
| Reverb/delay send level | 0.25 normalized (below unity; 0.8 = 0 dB) | 0.1-0.5 | wet tail stays behind the dry signal |
| Sidechain duck depth | 4 dB | 2-6 dB | locks low end without audible pumping |
| Sidechain style | `duck` (4.5:1) | gentle/duck/pump | tight but transparent by default |

If the user overrides any of these, follow the user.

## Acceptance checks (all executable)

| Check | How to run | Pass |
|---|---|---|
| Master peak in window | `gain_stage` applied run (`dry_run: false`) -> `verified_peaks_dbfs["0"]` and `master_verified`; or `project_render` + `loudness_report` -> `sample_peak_dbfs` | peak within -6..-3 dBFS window (live meters are relative evidence only) |
| Duck depth 2-6 dB | `peak_watch` over 8 s with the duck slot on (`fx_slots` + `set_slot`), then `enabled: false`, same bars; delta of the target insert's `peak_db` | delta within 2-6 dB |
| Every channel on a declared bus | `fl_channels` action `info` -> `fx_track` per channel; `organize` (`dry_run: true`) -> `channel_assignments`; `diagnose` bus findings for routing issues (`all_tracks` lists faders/names only — it has no `layout` argument) | no channel lands on Master unless declared; `diagnose` reports none "routed straight to Master" |
| HPF per policy | `get_eq` -> `bands[0].gain_db`/`freq_hz` (shelf) or `plugin_get_param` on the loaded EQ 2 after `find_param` | every non-bass/non-kick insert shows the policy corner |
| Rough-mix loudness | `listen` (`seconds: 8`) or `project_render` + `loudness_report` -> `integrated_lufs`, `crest_db` | reported; crest >= 6 dB or investigate over-compression (`loudness_report` flags it) |
| Hygiene | `diagnose` | no stray solos, no bypassed active slots, no unrouted channels |

## Anti-patterns (each paired with the check that catches it)

- **EQ boosts as first resort.** Stacked boosts eat Master headroom.
  Catch: `diagnose` "overlapping EQ boosts" finding; `get_eq` showing
  multiple positive `gain_db` bands. Fix with cuts per the policy.
- **Full-mix pumping.** Sidechaining Master or the music bus to the kick
  breathes the whole song. Catch: `track_info` on the ducked track — reject
  if the target is Master or a multi-role bus; keep bass-from-kick only.
- **Stereo wideners on bass.** Phase cancellation kills club systems.
  Catch: `loudness_report` -> `low_end_correlation` near or below 0; keep
  sub content mono (`set_stereo_separation` with `separation: 1.0` on
  bass/kick inserts).
- **Mixing without a rollback point.** Catch: `checkpoint_list` empty before
  edits — save first.
- **Trusting live meters as absolute level.** Catch: acceptance table above
  routes absolute peak decisions through `project_render` +
  `loudness_report`, never `peaks`.

## Variation axes

- **Bus topology:** flat (no buses) for small mixes; drum/bass/music/vocal/fx
  for songs; per-section stems for cues. Choose by channel count — under
  about 10 channels, stay flat.
- **HPF corner policy:** 40 Hz open mixes, 60 Hz default, 80-120 Hz dense.
  Choose by arrangement density, then verify with `low_end_correlation`.
- **Duck character:** `gentle` for organic genres, `duck` default, `pump`
  for EDM drops. Choose by genre, confirm depth 2-6 dB with the A/B check.
- **Staging target:** -12/-6 dBFS default; -18/-9 for conservative classical
  or acoustic workflows. User override wins.

## Worked example — 5-channel template

Project: Kick, Snare, Bass, Pad, Lead Vocal on inserts 1-5 after `organize`
(`create_buses: true` assigned drums=1, bass=2, music=3, vocal=4, fx=5;
buses 6-9 created for drum pairs). All calls in compact form; readbacks
abridged to the fields that matter.

1. `fl_ping` -> `{"ok": true, ...}`.
2. `fl_mixer(action="checkpoint_save", args={"name": "pre-balance-v1"})` ->
   `{"name": "pre-balance-v1", "created": "...", "track_count": 10,
   "notes": ""}`.
3. `fl_mixer(action="peak_watch", args={"seconds": 8, "play": true})` ->
   `{"tracks": [{"track": 2, "name": "Bass", "peak_db": -7.9,
   "clipping": false}, ...]}` — Bass is hottest.
4. `fl_mixer(action="gain_stage", args={"listen_seconds": 8, "dry_run": true})`
   -> `{"adjustments": [{"track": 2, "after_db": -3.5}, ...]}`. Apply:
   rerun with `dry_run: false` -> `{"ok": true, "master_verified": true,
   "verified_peaks_dbfs": {"0": -6.2, "1": -12.1, "2": -12.0}}`.
5. HPF the non-bass/non-kick inserts:
   `fl_mixer(action="load_effect", args={"track": 3, "plugin": "Fruity Parametric EQ 2"})`
   -> `{"ok": true, "track": 3, "track_name": "...", "loaded": [{"slot": 0, "name": "Fruity Parametric EQ 2"}]}`;
   `fl_plugins(action="find_param", args={"index": 3, "slot": 0,
   "location": "mixer", "name_contains": "freq"})` ->
   `{"matches": [{"idx": 1, "name": "band 1 freq", "value": 0.5, ...}]}`;
   set the corner
   with `plugin_set_param_value` targeting "70 Hz" ->
   `{"verified": true, "value_string": "70 Hz"}`.
6. Kick-to-bass sidechain:
   `fl_mixer(action="setup_sidechain", args={"source_track": 1,
   "target_track": 2, "style": "duck", "dry_run": false})` ->
   `{"ok": true, "checkpoint": "pre-sidechain-001",
   "plan": {"sidechain_input_bound": false, ...}}`. If the plan's
   `sidechain_input_bound` is true,
   tell the operator to pick the sidechain input once in FL.
7. Duck depth A/B: `fl_mixer(action="peak_watch", args={"seconds": 8})` with
   slot 0 enabled, then `fl_mixer(action="set_slot", args={"track": 2,
   "slot": 0, "enabled": false})` and repeat. Bass `peak_db` -7.4 vs -3.1 ->
   4.3 dB duck — in range. Re-enable the slot.
8. Reverb return:
   `fl_mixer(action="setup_send", args={"source_tracks": [4], "dry_run": false})`
   -> `{"ok": true, "return_track": 10, "return_name": "Reverb Send",
   "checkpoint": "pre-send-001"}`.
9. `fl_mixer(action="diagnose", args={"listen_seconds": 8})` ->
   `{"findings": [...]}` — expect none about Master headroom or unrouted
   channels.
10. `fl_mixer(action="listen", args={"seconds": 8, "target_lufs": -14})` ->
    `{"loudness": {"integrated_lufs": -13.8, "true_peak_dbtp": -6.0,
    "low_end_correlation": 0.91, ...}}`.
11. `fl_mixer(action="checkpoint_diff", args={"name": "pre-balance-v1"})` ->
    review fader/EQ/routing deltas, then hand off to mastering-and-delivery.

## Known boundaries

- CLI renders refuse while FL runs and export the default arrangement only;
  mp3 CLI export fails on the tested install — use `listen` for live
  verification and leave rendering to the mastering skill's FL-closed loop.
- Loading an unvetted `.fst` can open a modal missing-plugin dialog that
  blocks the bridge until a human answers — operator-present action.
- Live meters are not absolute level transfer; `changedFlag` misses
  script-side edits, so trust checkpoint diffs and render measurements over
  dirty flags.
- FL's fader cannot hit levels below about -60 dB exactly (step quantization
  — `set_volume_db` reports it).
