---
name: mastering-and-delivery
description: Masters a saved FL Studio project to a declared loudness and true-peak target through a closed render-measure-trim loop, and prepares delivery files per target platform. Covers BS.1770/EBU R 128 targets, mastering chain order, iteration caps, and delivery acceptance checks. Use when asked to master, hit -14 LUFS or another LUFS target, set true-peak ceilings, prepare streaming or broadcast deliveries, or bounce final WAVs.
metadata:
  sources: ITU-R BS.1770-5 (2023); EBU R 128; Spotify loudness-normalization article; iZotope codec-overshoot study; tool registry src/fl_studio_mcp/tools/ verified 2026-12 on branch batch-04-qualification
---

# Mastering and delivery

Take a finished mix to a declared integrated-loudness and true-peak target,
prove it with an offline BS.1770 measurement, and export the delivery file.
Never master an unfinished mix — run the mixing-balance acceptance checks
first.

## Call convention

Calls use the default compact toolsets: `<router>` plus `action` and a JSON
`args` object, e.g. `fl_project(action="render",
args={"flp_path": "C:/songs/demo.flp", "format": "wav"})`. On flat toolsets
the same call is `project_render(...)`. Action names are verified against
`src/fl_studio_mcp/tools/` (2026-12). `action="help"` lists schemas.

## Source facts

- The loudness algorithm behind every target below is ITU-R BS.1770-5
  (2023), the current revision: gated integrated loudness, LRA, true peak.
- Streaming (Spotify loudness-normalization article): tracks are normalized
  to -14 LUFS integrated; true peak up to -1 dBTP passes, and tracks pushed
  louder than -14 should keep a -2 dBTP ceiling. Listener presets: Loud
  -11, Normal -14, Quiet -19 LUFS.
- Broadcast (EBU R 128): -23 LUFS +/-0.5 LU (live +/-1 LU), true peak at
  most -1 dBTP.
- YouTube publishes no LUFS target — deliver to the streaming row and label
  it secondary (see targets table).
- Apple: no number is stated here — verify Apple Digital Masters
  requirements before mastering for Apple.
- iZotope codec-overshoot study: integrated loudness predicts lossy-codec
  overshoot better than true peak; 0.5-1.0 dB of true-peak headroom is cheap
  insurance; quiet masters get boost-capped (about 1 dB of headroom).
- FL Studio Mixer manual: inserts cannot clip; the Master is where headroom
  runs out. 25 FX slots per insert.

The full delivery-target table, with the source named per row, lives in
[references/delivery-targets.md](references/delivery-targets.md).

## Server facts

- `loudness_report` (router `fl_audio`) measures a file offline with ITU
  BS.1770 gating: `integrated_lufs`, `lra_lu`, `true_peak_dbtp`,
  `sample_peak_dbfs`, `crest_db`, `correlation`, `low_end_correlation`,
  6-band `bands`, and `flags`. Cross-validated against ffmpeg ebur128
  (bound <= 0.1 LU, qualified max delta 0.046 LU).
- `render` (router `fl_project`) bounces a saved `.flp` through FL's CLI and
  refuses while any FL instance runs. It exports the default arrangement
  only; mp3 CLI export fails on the tested install — render `wav` (or
  `flac`). It detects a running FL process and reports it.
- The mastering closed loop therefore runs in windows: apply and save with
  FL open (bridge edits), then close FL for render + measure, then reopen to
  apply the next trim. Work on SAVED projects only.
- `fit_eq2_master` (router `fl_mixer`; Producer Ears 2.0) plans — and with
  `apply: true` writes — 7-band Fruity Parametric EQ 2 moves plus a Fruity
  Limiter true-peak ceiling on the master track, checkpointed as
  `pre-eq2-master-...` with per-parameter `verified` rows. It refuses to
  write when the EQ sits after the limiter.
- `analyze` (router `fl_audio`) BPM is a guide only (a 120 BPM click reads
  117.5); verify against the project tempo before section math.
- Live `peaks`/`peak_watch` meters are not absolute level transfer — never
  certify a delivery from them. Certify only from `loudness_report` on the
  rendered file.

## Chain order

Community default (tune freely), left to right on the Master insert:
gain -> corrective EQ -> light compression (1-2 dB gain reduction) ->
tonal EQ -> stereo work -> limiter/clipper -> true-peak limiting LAST.
True-peak limiting must be the final stage so nothing after it regenerates
peaks. `fit_eq2_master` enforces the ordering that matters most: EQ 2 before
Fruity Limiter, refusing the write otherwise.

Build the chain with `fl_mixer` action `load_effect` on track 0
(`plugin: "Fruity Parametric EQ 2"`, `plugin: "Fruity Limiter"`), tune with
`fl_plugins` actions `find_param` + `set_param_value`
(`location: "mixer"`), and read back with `plugin_get_param`. Load only
presets you trust — an unvetted `.fst` can open a modal missing-plugin
dialog that blocks the bridge (operator-present action).

## Closed loop (render -> measure -> trim -> re-render)

Community default: iteration cap 3. If iteration 3 misses the target,
report the gap instead of looping again.

1. **Gate.** Mixing-balance acceptance checks pass. If not, stop.
2. **Save.** `fl_project(action="save")` -> `{"ok": true, "status":
   "saved", "path": ..., "sha256": ..., "verified": true}`. An untitled
   project cannot save this way — use FL's Save As first.
3. **Close FL.** Every FL instance must exit; `render` detects a running
   process and refuses.
4. **Render.** `fl_project(action="render", args={"flp_path": P,
   "format": "wav", "output_path": Q})` -> `{"ok": true, "output_path": Q,
   "bytes": ..., "format": "wav"}`.
5. **Measure.** `fl_audio(action="loudness_report", args={"path": Q,
   "target_lufs": T})` -> metrics above.
6. **Decide.** `offset = T - integrated_lufs`. Done when
   `abs(offset) <= 0.5` and `true_peak_dbtp <= ceiling`. Otherwise apply ONE
   trim per iteration:
   - Loudness short: raise Master into the chain
     (`fl_mixer` action `set_volume_db`, `args={"track": 0, "db": round(offset, 1)}`,
     range -inf..+5.6 dB) or lower the limiter ceiling via
     `fit_eq2_master` (`ceiling_dbtp`), accepting the loudness the gain
     reduction buys. **A shortfall larger than about 5 dB exhausts the
     fader's +5.6 dB cap - route it through the limiter for ceiling
     compliance instead: raise input gain into the limiter and set the
     ceiling to the target with `fit_eq2_master`, letting the gain reduction
     create the loudness. Verified live 2026-12-23: at the +5.59 dB cap the
     fader DID reach the loudness window on a 6.7 LU-short quiet fixture
     (-14.3478 LUFS, offset 0.35), but true peak read -13.05 dBTP untouched
     - the factory preset had no effective limiter, and ceiling compliance
     holds only when the limiter actually limits.**
   - Loudness hot: pull Master down by `-offset` dB.
   - True peak over ceiling: lower the limiter ceiling to the target
     ceiling or reduce input gain by the overshoot amount.
   - Tone off: `fit_eq2_master` with `target` (genre profile such as
     `streaming_pop`, a reference WAV, or `{"bands_relative_db": ...}`) and
     `apply: true`; pass the previous plan response's EQ band list as
     `current_bands` and its limiter ceiling value as
     `current_limiter_ceiling_db` so step limits
     and `converged` work.
7. **Re-close and re-render.** Save (`save`), close FL, render to a NEW
   output path (existing destinations are never overwritten), measure.
8. **Record** the accepted iteration's numbers in project notes
   (`fl_project` action `memory_update`).

## Defaults

| Parameter | Default | Range | Why |
|---|---|---|---|
| Integrated target | -14 LUFS (streaming row) | per delivery table | Spotify normalizes there anyway |
| True-peak ceiling (streaming push) | -1.0 dBTP | <= -1 (<= -2 if louder than -14) | Spotify published limit |
| Lossless delivery ceiling | -1.5 dBTP | -2.0..-1.0 dBTP | codec overshoot insurance (iZotope) |
| Chain compression | 1-2 dB GR | <= 3 dB | glue without pumping |
| Loop iterations | 3 | 1-3 | each render costs minutes; gaps are reported, not looped |
| Loudness pass window (community default, tune freely) | +/-0.5 LU | <= +/-1.0 LU | within meter-to-platform tolerance |

If the user overrides any of these, follow the user.

## Acceptance checks (all executable)

| Check | How to run | Pass |
|---|---|---|
| Loudness at target | `loudness_report` on the FINAL rendered file | `abs(integrated_lufs - target) <= 0.5` |
| True peak at ceiling | same report | `true_peak_dbtp <= ceiling` and `sample_peak_dbfs <= ceiling` |
| Mix finished before mastering | mixing-balance acceptance table, plus `diagnose` findings empty of headroom/routing issues | all mixing checks pass first |
| Chain order | `fl_mixer` action `fx_slots` (`args={"track": 0}`) -> slot list; `fit_eq2_master` also refuses EQ-after-limiter | limiter last, EQ before it |
| Rollback point | `checkpoint_save` before first apply; `checkpoint_list`/`checkpoint_diff` to review | checkpoint exists; diff reviewed |
| Mono fold-down | declared human listen (required); proxy: `loudness_report` -> `correlation` and `low_end_correlation` on the final file | listener confirms no vanished content; proxies not near/below 0 |
| Iteration log | `memory_update` with per-iteration `integrated_lufs`/`true_peak_dbtp` | cap 3 respected |

## Anti-patterns (each paired with the check that catches it)

- **Loudness chasing.** Mastering to -7 "because loud" — Spotify attenuates
  above -14, so the loudness is thrown away and dynamics went with it.
  Catch: `loudness_report` `integrated_lufs` far below the target row ->
  pull back into the delivery window.
- **True-peak complacency, both directions.** Overs (0 dBFS "it will be
  fine") get clipped by codecs; 3+ dB of headroom wastes the boost ceiling
  on quiet masters. Catch: the `true_peak_dbtp` check; iZotope guidance is
  0.5-1.0 dB of insurance, not 3.
- **Mastering an unfinished mix.** A limiter cannot fix mud or a 0 dBFS
  kick-bass collision. Catch: run the mixing-balance acceptance table
  first; any failure blocks mastering.
- **Full-mix pumping on the master.** Heavy compression on the whole mix
  breathes with the kick. Catch: `crest_db` under 6 is flagged by
  `loudness_report`; keep chain GR at 1-2 dB.
- **Certifying from live meters.** `peak_watch` numbers are not absolute
  level transfer. Catch: acceptance table only accepts `loudness_report`
  on the rendered file.
- **Re-rendering into the same filename.** `render` refuses to overwrite;
  new output path per iteration, or the loop stalls.

## Variation axes

- **Delivery target:** streaming vs broadcast vs lossless.
  Choose by where the file goes; declare the row before the loop starts.
- **Ceiling insurance:** -1.0 dBTP for an exact streaming push; -1.5 dBTP
  for lossless deliveries that will be transcoded later.
- **Tonal reference:** genre profile (`fit_eq2_master` `target`), a
  user-supplied reference WAV, or hand-set EQ. Profile for speed, reference
  for artist matching, hand-set for unusual material.
- **Iteration budget:** 1 for a re-master of a known-good mix, 3 for new
  material. The cap is a budget, not a quota.

## Worked example — master to -14 LUFS / -1.0 dBTP

Saved project `C:/songs/nightdrive.flp`; mixing checks passed; delivery row:
streaming. FL is open.

1. `fl_project(action="save")` -> `{"ok": true, "status": "saved",
   "path": "C:/songs/nightdrive.flp", "sha256": "9f2c...", "verified": true}`.
2. `fl_mixer(action="checkpoint_save", args={"name": "before-mastering",
   "tracks": [0]})` -> `{"name": "before-mastering", "created": "...",
   "track_count": 1, "notes": ""}`.
3. `fl_mixer(action="load_effect", args={"track": 0, "plugin": "Fruity Parametric EQ 2"})`
   -> `{"ok": true, "track": 0, "loaded": [{"slot": 0, "name": "Fruity Parametric EQ 2"}]}`;
   then `args={"track": 0, "plugin": "Fruity Limiter"}` ->
   `{"ok": true, "track": 0, "loaded": [{"slot": 1, "name": "Fruity Limiter"}]}`.
4. First tonal plan (offline, no FL edits):
   `fl_mixer(action="fit_eq2_master", args={"audio_path": "C:/songs/nightdrive_rough.wav", "target": "streaming_pop", "ceiling_dbtp": -1.0})`
   -> `{"eq": {"edits": [{"band": 2, "freq_hz": 250, "gain_db": -1.8}, ...],
   "bands": [...]}, "limiter": {"ceiling_db": -1.0}, "converged": false}`.
   Review the plan's EQ edit list (the `edits` array under the plan's `eq`
   section); gains are capped at `max_step_db` (default 2.5) per run.
5. Apply (FL open):
   `fl_mixer(action="fit_eq2_master", args={"audio_path": "...", "target": "streaming_pop", "ceiling_dbtp": -1.0, "apply": true, "master_track": 0})`
   -> `{"ok": true, "applied": true, "checkpoint": "pre-eq2-master-001",
   "applied_edits": [{"param": "...", "verified": true}, ...]}`.
6. `fl_project(action="save")` -> verified. Close FL now.
7. `fl_project(action="render", args={"flp_path": "C:/songs/nightdrive.flp", "format": "wav", "output_path": "C:/songs/nightdrive_master_i1.wav"})`
   -> `{"ok": true, "output_path": "C:/songs/nightdrive_master_i1.wav",
   "bytes": ..., "format": "wav"}`.
8. `fl_audio(action="loudness_report", args={"path": "C:/songs/nightdrive_master_i1.wav", "target_lufs": -14})`
   -> `{"integrated_lufs": -12.1, "true_peak_dbtp": -0.9, "lra_lu": 8.2,
   "sample_peak_dbfs": -0.9, "crest_db": 9.4, "correlation": 0.2,
   "low_end_correlation": 0.94, "flags": [...]}`. Offset = -14 - (-12.1) =
   -1.9: the mix is 1.9 LU hot, and true peak -0.9 sits over the -1.0
   ceiling (inter-sample overshoot past the -1.0 dB limiter ceiling). One
   trim fixes both: reopen FL,
   `fl_mixer(action="set_volume_db", args={"track": 0, "db": -1.9})` ->
   `{"verified": true, "volume_db": -1.9}`.
9. Save, close FL, render `nightdrive_master_i2.wav`, measure ->
   `{"integrated_lufs": -14.2, "true_peak_dbtp": -2.8, ...}`.
   `abs(-14.2 - (-14)) = 0.2 <= 0.5`; `-2.8 <= -1.0` — accepted at
   iteration 2 of 3.
10. Mono fold-down: human listens to a mono sum and confirms nothing
    disappears; the i2 report's `correlation` stays above the proxy floor
    and `low_end_correlation` 0.94 keeps bass mono-safe. If bass
    correlation reads near 0, fix it in the mix, not the master.
11. `fl_project(action="memory_update", ...)` records the accepted
    iteration and delivery row. Deliver the lossless WAV; for a
    transcoded-lossless delivery prefer the -1.5 dBTP ceiling variant.
12. Reopen checkpoints only via `checkpoint_diff` review +
    `checkpoint_restore` (`dry_run: true` first).

## Known boundaries

- `render` refuses while any FL instance runs, exports the default
  arrangement only, and cannot write mp3 on the tested install.
- `save` requires a uniquely identified saved project; Save As stays manual.
- Stems are offline per-track derivations, not CLI renders; pattern-only
  bounces need FL's Export dialog.
- The sample rate is not stored in the FLP format the builder handles —
  confirm the render rate at the delivery step if it is contractual.
- Loudness nulls: files shorter than a 400 ms block (or 3 s for LRA)
  measure as JSON null, not 0.
