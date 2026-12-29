---
name: arrangement-architecture
description: "Structures FL Studio songs into marker-and-clip sections with a single-peaked energy curve, a subtractive element rule, and an offline flp_build/flp_arrange plan that round-trip verifies before anything touches disk. Use when asked to arrange or structure a song, build a layout (intro, verse, pre, chorus, build, drop, break, bridge, outro), set song length, place pattern clips or timeline markers, or export/arrange renders - live Playlist clip editing is impossible by script, so all clip work happens offline on saved .flp files."
metadata:
  genre: pop, EDM, club
  bpm_window: 60-200 BPM
  sources_date: 2026-12
---

# Arrangement Architecture

Turn a section plan into a verified `.flp` arrangement through the offline
tools. Work offline, reopen or render at the end. Every action name below is
verified against `src/fl_studio_mcp/tools/`.

## Hard boundaries (verified 2026-12, see docs/LIMITATIONS.md)

1. FL's live scripting API cannot place, delete, or list Playlist clips
   (re-verified against the official 2026 scripting reference, API 46: the
   playlist module's only "clip" surface is performance-mode
   `triggerLiveClip`, which fires already laid-out live blocks).
   `fl_playlist` `place_pattern`, `delete_clip`, `list_clips`, and
   `delete_marker` sit in the UNSUPPORTED set - hidden from the default
   compact surface, so calling them raises unknown-action (only the
   `unsupported` preset exposes them, and they return structured limitation
   notices). Never use them for arrangement work; read clips offline via
   `inspect_flp`.
2. The qualified path for clip work is offline: `fl_project(action="flp_build")`
   or `fl_project(action="flp_arrange")` - copy-on-write, round-trip verified -
   then reopen the generated `.flp` in FL Studio or render it with
   `fl_project(action="render")`.
3. CLI renders export the DEFAULT arrangement only. FL projects can hold
   multiple arrangements (clone, merge, rename in FL's UI); read them all with
   `fl_project(action="inspect_flp")` and patch any by index with
   `flp_arrange(arrangement_index=...)`, but select the arrangement you want
   rendered offline, before rendering.
4. CLI renders refuse to run while interactive FL Studio is open, and mp3 CLI
   export failed on the tested install - render wav or flac.
5. Markers accept bar positions, but positions are stored as 24-bit ticks.
   Huge bar counts overflow the tick math; the builder raises
   `marker position_ticks out of range`. Keep positions sane: a 3-5 minute
   song at 96 PPQ 4/4 sits far below the cap (about 43,692 bars).
6. Playlist tracks are multi-purpose lanes that hold Pattern, Audio, and
   Automation clips. They are NOT bound to mixer tracks. Name them by role,
   not by mixer destination.
7. The sample rate is not stored in the FLP format the builder handles; a
   render's rate cannot be pinned from the file alone.

## 1. Write the section plan before any tool call

A section plan is data: name, start bar, bar count, element set, energy,
transition events. One marker per section. One clip plan per lane.

Deterministic defaults (community defaults, tune freely):

| parameter | default | range | why |
|---|---|---|---|
| pop template | intro 8 / verse 16 / pre 8 / chorus 16 / bridge 8 / outro 8 bars | 4-32 bars per section | radio form fits the length window (chorus 16 is the long edge - 8 is the common default) |
| EDM template | intro 8-16 / build 8-16 / drop 16-32 / break 8-16 / second drop 16-32 / outro 8-16 bars | as listed | streaming-facing shape; breakdowns commonly 16-32 bars for club material |
| club template | intro 16-32 / main / outro 16-32 bars | 16-32 bars | gives DJs usable mix points - pick this template when the deliverable is DJ-facing |
| total length, pop | 2:30-3:45 | window | streaming convention |
| total length, EDM | 3:00-4:30 | window | streaming convention |
| energy scale | 0-10 | 0-10 | one shared axis for every section |
| pattern tile | 4 bars | 1-8 bars | matches FL's default clip tiling |

If the user overrides a template, a length window, or the energy scale, follow
the user.

Energy curve rules:

- Declare one energy integer 0-10 per section in the plan table.
- Default shape: single-peaked. One maximum level; only choruses or drops sit
  at it. Energy rises into the peak and falls after it.
- If the song intentionally returns to the peak after a breakdown (EDM second
  drop), declare the curve as `double-drop` in the plan. Never leave it
  undeclared.

Subtractive rule (deterministic): adjacent sections must differ by at least
one element added or removed. An element is a role-level sound family (drums
full, drums light, bass, keys, lead, vox, riser, pad). If two adjacent
sections carry the same element set, the arrangement is a wall of sound -
fix the plan before building.

Transition events (declared, not implied): at every build-to-drop boundary
write the events that land the drop - which element enters on the downbeat,
which clip or automation ends on the last pre-bar, and any fill. Offline
realization: riser or noise clips tiled to end exactly on the drop bar; a
full-kit pattern whose first placement starts on the drop bar; a volume or
filter sweep as an `automation_clip` channel with `points` in `flp_build`.
Anything not expressible offline (effect fills inside one clip) stays a
declared TODO for the human, never a silent assumption.

## 2. Express the plan as one offline build

All section work is one `fl_project(action="flp_build")` plan: placements +
markers + track names. Prefer the `sections` shorthand - it expands to stacked
clips plus a marker at each section start bar (1-based, exclusive end).
TRAP: a plain-int section entry tiles at up to 4 bars per clip - a pattern
whose notes span longer (an 8-bar developed melody) restarts from its first
bar at every tile and bars 5-8 never play. Pin the clip length explicitly
with the dict form `{"pattern": n, "track": n, "length_bars": full_span}`.

- `sections[i] = {"name": str, "bars": float, "patterns": [int | dict]}`;
  each list entry stacks one lane higher (first entry = lane 1). A dict form
  `{"pattern": n, "track": n, "length_bars": x}` pins the lane or length.
- Add `track_names` mapping lane index strings to role labels, e.g.
  `{"1": "Drums", "2": "Bass", "3": "Melody", "4": "FX"}`.
- For partial rework of an existing saved project use
  `fl_project(action="flp_arrange")` with explicit `placements`
  (`pattern`, `track` 1-based, `start_bar` 1-based, `length_bars`, optional
  `repeat` + `step_bars`), `markers` (`name`, `bar` 1-based), `track_names`,
  and `replace_clips` when overwriting the existing clip set.

Always preview first: `dry_run` defaults to True and round-trip verifies the
rebuilt binary in memory without writing. Publish with `dry_run=False`
(writes atomically; refuses to overwrite `source_path`).

## 3. Verify the built file

Parse the written file with `fl_project(action="inspect_flp", args={"path": ...})`.
The readback carries `arrangements[0].markers` (name + `position_ticks`),
`arrangements[0].clips` (`track`, `position_ticks`, `length_ticks`, `kind`,
`pattern` or `channel`), `patterns[].index`, `channels[]`, `tempo`, `ppq`.

Acceptance checks - run all five, every time:

| check | how | pass condition |
|---|---|---|
| every section has a marker | `fl_project` `inspect_flp`: markers vs the plan's section names | marker names and count match the plan exactly |
| adjacent element diff >= 1 | group clips by each marker range into pattern-id sets; diff adjacent sets | every adjacent pair differs by >= 1 member |
| total bars in window | last clip end bar = max(`position_ticks`+`length_ticks`) / (ppq*beats_per_bar); compare to the template window | within window (pop 60-90 bars at 96 BPM for 2:30-3:45) |
| no orphan clips | every clip's `pattern` id exists in `patterns[].index` | zero orphans |
| grid alignment (loops) | `position_ticks % (ppq*beats_per_bar) == 0` per clip | zero off-grid placements |

`flp_build`/`flp_arrange` already fail loudly on out-of-range markers and
round-trip warnings; a published receipt (`ok: true`, `dry_run: false`,
empty `warnings`) plus the parse above is the evidence. Record the section
plan for future sessions: `fl_project(action="memory_update", args={"flp_path": ..., "musical_context": {"key": ..., "bpm": ..., "sections": [...]}, "decision": {"kind": "composition", "summary": ...}})`.

## 4. Render and export notes

- Close interactive FL Studio first; the render tool detects a running FL
  process and refuses.
- `fl_project(action="render", args={"flp_path": ..., "format": "wav"})`.
  Remember: default arrangement only, no pattern-only forcing, no mixer stems
  via CLI (those are offline per-channel `flp_build` derivations).
- Measure the bounce: `fl_audio(action="loudness_report", args={"path": ..., "target_lufs": -14.0})`
  (BS.1770 gated LUFS; -14 is the streaming default. Club/EDM masters
  conventionally land -8 to -6 LUFS; treat -9 as a middle target when one
  file must serve both contexts - community default). A finite integrated LUFS also proves
  the render is not silent - successful renders with name-only generator
  channels have rendered silence before. Timbre judgement is a human listen.

## Anti-patterns and the checks that catch them

| anti-pattern | check that fails |
|---|---|
| wall of sound (same elements everywhere) | adjacent element diff >= 1 |
| marker-less sections | marker name/count match |
| orphan clips (clip points at no pattern) | clip pattern-id membership |
| off-grid loops dropped at fractional bars | grid alignment modulo check |
| total length outside the template window | total-bars window check |
| rendering a non-default arrangement | boundary 3 - select offline, render default; verify form via inspect_flp on the rendered file's source |
| huge marker bars (tick overflow) | builder raises `position_ticks out of range`; keep plan bars sane |
| assuming live clip edits | boundaries 1-2; only offline tools are qualified |

## Variation axes

1. Section template (pop / EDM / club): pick by genre ask; fall back to pop.
2. Energy curve shape (single-peaked default / declared double-drop): pick
   double-drop only for EDM builds with an explicit breakdown.
3. Transition density (hard cut / riser + full-kit entry / riser + fill +
   sweep): one bar of pre gets denser as energy gap grows.
4. Pattern tile length (1/2/4/8 bars): 4 unless the genre cells are shorter
   (trap 2) or longer (ambient 8).
Record the chosen combination as a variation seed in
`fl_project(action="memory_update", args={"decision": {"kind": "composition", "summary": "seed=<n> template=<t> curve=<c>"}})`
so "same vibe, different" is reproducible.

## Worked example: 3:20 pop form at 96 BPM

80 bars at 96 BPM 4/4 = exactly 3:20 (inside 2:30-3:45). Elements: drums
full, drums light, bass, keys, riser. Energy: Intro 2, V1 4, Pre 6, C1 8,
V2 5, C2 8, Outro 3 - single peak at the choruses.

| # | section | bars (1-based) | length | patterns (lanes) | elements | energy |
|---|---|---|---|---|---|---|
| 1 | Intro | 1-8 | 8 | 4 | keys | 2 |
| 2 | Verse 1 | 9-24 | 16 | 2,3,4 | drums light, bass, keys | 4 |
| 3 | Pre | 25-32 | 8 | 2,3,4,5 | + riser | 6 |
| 4 | Chorus 1 | 33-48 | 16 | 1,3,4 | drums light->full swap, bass, keys | 8 |
| 5 | Verse 2 | 49-56 | 8 | 2,3,4 | drums full removed | 5 |
| 6 | Chorus 2 | 57-72 | 16 | 1,3,4 | + drums full | 8 |
| 7 | Outro | 73-80 | 8 | 2,4 | - bass | 3 |

Transition events (Pre -> Chorus 1 at bar 33): riser tiles run bars 25-32 and
end on the drop bar; full-kit pattern 1 first placement starts bar 33; no
fill declared (hard-cut default). Adjacent diffs: every pair >= 1 element.

Patterns (each spans 4 bars of notes - FL tiles clips at 4 bars, and a clip
whose pattern has fewer notes plays silence over the remainder; cover every
bar the tile covers):

1. "Drums Full" - kick (ch 0, midi 36) at 0,1,2,3; clap (ch 1, midi 38) at
   0.25,0.75,1.25,1.75,2.25,2.75,3.25,3.75
2. "Drums Light" - clap only, same 8 offsets
3. "Bass" - sub (ch 2, midi 29 F1), 0,1,2,3, length 0.95
4. "Keys" - pad chords (ch 3, midi 53), 0,1,2,3, length 1.0
5. "Riser" - one note (ch 4, midi 60), 0, length 4.0

```json
fl_project(action="flp_build", args={
  "output_path": "C:/Users/me/songs/pop_f_96.flp",
  "tempo": 96.0, "title": "Pop F 96", "genre": "Pop",
  "channels": [
    {"name": "Kick", "kind": "sampler", "sample_path": "C:/Users/me/fLMCP/imported_samples/kick_F_punchy.wav", "mixer_track": 1},
    {"name": "Clap", "kind": "sampler", "sample_path": "C:/Users/me/fLMCP/imported_samples/clap_tight.wav", "mixer_track": 2},
    {"name": "Sub Bass F", "kind": "sampler", "sample_path": "C:/Users/me/fLMCP/imported_samples/808_F.wav", "mixer_track": 3},
    {"name": "Keys", "kind": "generator", "plugin": "FLEX", "mixer_track": 4},
    {"name": "Riser", "kind": "sampler", "sample_path": "C:/Users/me/fLMCP/imported_samples/riser_4bar.wav", "mixer_track": 5}
  ],
  "patterns": [
    {"index": 1, "name": "Drums Full", "notes": [
      {"channel": 0, "midi": 36, "start_bar": 0, "length_bars": 0.25, "velocity": 0.95},
      {"channel": 0, "midi": 36, "start_bar": 1, "length_bars": 0.25},
      {"channel": 0, "midi": 36, "start_bar": 2, "length_bars": 0.25},
      {"channel": 0, "midi": 36, "start_bar": 3, "length_bars": 0.25},
      {"channel": 1, "midi": 38, "start_bar": 0.25, "length_bars": 0.25},
      {"channel": 1, "midi": 38, "start_bar": 0.75, "length_bars": 0.25},
      {"channel": 1, "midi": 38, "start_bar": 1.25, "length_bars": 0.25},
      {"channel": 1, "midi": 38, "start_bar": 1.75, "length_bars": 0.25},
      {"channel": 1, "midi": 38, "start_bar": 2.25, "length_bars": 0.25},
      {"channel": 1, "midi": 38, "start_bar": 2.75, "length_bars": 0.25},
      {"channel": 1, "midi": 38, "start_bar": 3.25, "length_bars": 0.25},
      {"channel": 1, "midi": 38, "start_bar": 3.75, "length_bars": 0.25}]},
    {"index": 2, "name": "Drums Light", "notes": [
      {"channel": 1, "midi": 38, "start_bar": 0.25, "length_bars": 0.25},
      {"channel": 1, "midi": 38, "start_bar": 0.75, "length_bars": 0.25},
      {"channel": 1, "midi": 38, "start_bar": 1.25, "length_bars": 0.25},
      {"channel": 1, "midi": 38, "start_bar": 1.75, "length_bars": 0.25},
      {"channel": 1, "midi": 38, "start_bar": 2.25, "length_bars": 0.25},
      {"channel": 1, "midi": 38, "start_bar": 2.75, "length_bars": 0.25},
      {"channel": 1, "midi": 38, "start_bar": 3.25, "length_bars": 0.25},
      {"channel": 1, "midi": 38, "start_bar": 3.75, "length_bars": 0.25}]},
    {"index": 3, "name": "Bass", "notes": [
      {"channel": 2, "midi": 29, "start_bar": 0, "length_bars": 0.95},
      {"channel": 2, "midi": 29, "start_bar": 1, "length_bars": 0.95},
      {"channel": 2, "midi": 29, "start_bar": 2, "length_bars": 0.95},
      {"channel": 2, "midi": 29, "start_bar": 3, "length_bars": 0.95}]},
    {"index": 4, "name": "Keys", "notes": [
      {"channel": 3, "midi": 53, "start_bar": 0, "length_bars": 1.0},
      {"channel": 3, "midi": 53, "start_bar": 1, "length_bars": 1.0},
      {"channel": 3, "midi": 53, "start_bar": 2, "length_bars": 1.0},
      {"channel": 3, "midi": 53, "start_bar": 3, "length_bars": 1.0}]},
    {"index": 5, "name": "Riser", "notes": [
      {"channel": 4, "midi": 60, "start_bar": 0, "length_bars": 4.0}]}
  ],
  "sections": [
    {"name": "Intro", "bars": 8, "patterns": [4]},
    {"name": "Verse 1", "bars": 16, "patterns": [2, 3, 4]},
    {"name": "Pre", "bars": 8, "patterns": [2, 3, 4, 5]},
    {"name": "Chorus 1", "bars": 16, "patterns": [1, 3, 4]},
    {"name": "Verse 2", "bars": 8, "patterns": [2, 3, 4]},
    {"name": "Chorus 2", "bars": 16, "patterns": [1, 3, 4]},
    {"name": "Outro", "bars": 8, "patterns": [{"pattern": 2, "track": 1}, {"pattern": 4, "track": 3}]}
  ],
  "track_names": {"1": "Drums", "2": "Bass", "3": "Melody", "4": "FX"},
  "beats_per_bar": 4.0,
  "dry_run": true
})
```

Expected preview readback shape (assert the load-bearing fields):

```json
{"ok": true, "dry_run": true, "mode": "compile_new",
 "output_path": "C:/Users/me/songs/pop_f_96.flp",
 "verified": {"ppq": 96, "tempo": 96.0, "channel_count": 5,
              "pattern_count": 5, "note_count": 29,
              "clip_count": 56, "marker_count": 7, "warnings": []},
 "hint": "Preview verified via round-trip parse. ..."}
```

clip_count 56 = 8 bars of sections tiled at 4 bars x stacked lanes
(Intro 2, V1 12, Pre 8, C1 12, V2 6, C2 12, Outro 4); marker_count 7 = one
per section. Re-run the identical call with `"dry_run": false` to write the
file, then:

```json
fl_project(action="inspect_flp", args={"path": "C:/Users/me/songs/pop_f_96.flp"})
```

Assert: 7 markers named Intro/Verse 1/Pre/Chorus 1/Verse 2/Chorus 2/Outro
(bar 33 marker = the declared drop); every clip `pattern` in 1..5; every
`position_ticks % (ppq x beats_per_bar) == 0` (384 at the verified 96-PPQ 4/4 base); last clip end = 80 bars. Then render (FL
closed) and measure:

```json
fl_project(action="render", args={"flp_path": "C:/Users/me/songs/pop_f_96.flp", "format": "wav"})
fl_audio(action="loudness_report", args={"path": "C:/Users/me/songs/pop_f_96.wav", "target_lufs": -14.0})
```

Familiarize yourself with `fl_project(action="flp_arrange")` readback for
rework runs: it returns `clips_added`, `clips_after`, `markers_added`,
`markers_after`, `tracks_renamed`, and empty `warnings` on success.

## Summary defaults

| parameter | default | escape |
|---|---|---|
| workflow | plan -> `flp_build` dry_run -> publish -> inspect_flp checks -> render + loudness | user override wins |
| preview | `dry_run=true` always first | publish only after checks pass |
| render format | wav | user asks mp3 -> explain the verified CLI mp3 failure, render flac/wav |
