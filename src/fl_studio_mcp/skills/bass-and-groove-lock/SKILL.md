---
name: bass-and-groove-lock
description: Writes and verifies basslines that lock to a kick pattern in FL Studio through this server's fl_* tools. Reads the kick grid first, declares a lock mode (end-gap lock, declared offbeat pattern, or 808-style glide), writes bass into a piano-roll channel in the E1-A2 register, and proves the lock by cross-reading kick and bass positions in ticks, checking downbeat coincidence, kick gaps, register, and mono sub content. Use when the user asks for a bassline, 808 line, sub bass, groove lock, bass under a beat, or reports bass-kick fights, muddy lows, or a bass that feels off the grid.
metadata:
  register: E1-A2 (MIDI 28-45)
  bpm-range: any (worked at 70-176)
  sources-date: 2026-12
---

# Bass and groove lock

Write bass that answers the kick, then prove the lock with tick-level
cross-reads. The kick pattern is the authority; the bass adapts to it.

## Hard limits (facts, verified against `src/fl_studio_mcp/tools/`)

- Piano-roll note velocity is a 0..1 float; FL's native default is ~0.78.
  Scale is stated once here and used everywhere below.
- Pattern lengths: `fl_patterns` `set_length` takes exactly one of `bars`,
  `beats`, `steps` (loop length in steps, up to 512 = 32 bars in 4/4; FL 2026+). The bridge reads the native
  timebase (`getRecPPQ`/`getRecPPB`) before converting.
- Tick positions come from readbacks, never assumptions: `fl_piano_roll`
  `read` with `include_ticks: true` returns the project's native `ppq` in
  `state` and per-note `time_ticks` / `duration_ticks` reconstructed from
  it. In 4/4, one bar = 4 x ppq ticks and one 16th = ppq / 4 ticks.
- `changedFlag` misses script-side edits. Verify by readback.
- A script cannot create channels or load samples. Bass targets an existing
  instrument channel; new instruments ride `flp_builder` (offline build +
  reopen).
- Slide notes (`slide: true` in `fl_piano_roll` `add_notes`) are FL native
  slides; the readback exposes `slide` and `porta` flags per note.

## Workflow

1. Read the kick. If the kick lives in the step sequencer:
   `fl_channels` `get_step_sequence` `{index, pattern}`; convert each step s
   to tick s x (ppq / 4). If it lives in a piano-roll kit, read that channel
   and take MIDI 36 onsets. Get ppq from the first `fl_piano_roll` `read`
   (see step 3) - read it, do not assume 960.
2. Declare the lock mode and the variation seed in your working notes
   (end-gap, offbeat pattern, or glide; plus motion set and octave color
   from the axes below). Every later check runs against this declaration.
3. Write the bass. `fl_piano_roll` `add_notes` with explicit notes
   (`midi`, `time_bars` 0-based, `duration_bars`, `velocity` 0..1,
   `slide` only for declared glides), `clear_first: true`, `channel` and
   `pattern` set. Root-only fast path: `fl_compose` `emit_bassline`
   (`progression`, `root` like "E1", `scale`, `bar_length`,
   `pattern_style` root/octaves/walking/eighths) - it does NOT lock gaps
   itself, so re-verify and adjust durations after. It emits fixed
   velocities: 0.85 (`root`), 0.8/0.8 (`octaves`), 0.78 (`walking`), and
   0.72/0.92 alternating (`eighths`) - declare your velocity band to
   include them, or edit velocities after.
4. Verify with every acceptance check below. Judge from readback numbers.
5. Mono the low end. Route the bass channel to a mixer insert
   (`fl_channels` `route_to_mixer` - `link_to_channel` is its equivalent,
   one routing call is the receipt), then `fl_mixer` `set_stereo_separation` `{track, separation: 1.0}`
   (1.0 = fully merged). Confirm with `fl_mixer` `track_info` (field
   `stereo_separation`).

## Defaults

Community defaults (tune freely). If the user overrides any default here,
follow the user.

| parameter | default | range | why |
|---|---|---|---|
| register | E1-A2 = MIDI 28..45 (FL's Piano Roll displays these as E2-A3 - it labels middle C C5; these guides use scientific names, C4 = MIDI 60) | 28..45 | chipmunk bass kills the low end; lower is inaudible on small speakers |
| roots | on section-change downbeats | - | harmony resets where the arrangement resets |
| weak-beat motion | 5th, octave, or chord tones only | interval class {0, 5, 7, 12} + declared chord tones | stepwise motion on weak beats fights the kick's momentum |
| note end | 0-30 ticks before the next kick | 0..30 | leaves a release gap so kick and bass never mask each other |
| glide | none; if 808-style, declare 0-200 ms and use slide notes | 0..200 ms | undeclared overlap reads as mud |
| velocity | 0.85 downbeat roots, 0.72 weak-beat motion | 0.5..1.0 float | ~0.78 FL default as midpoint anchor |
| sub | mono below ~100-120 Hz | separation 1.0 on the bass insert | club translation; wide sub collapses on mono systems (the `low_end_correlation` check band is broader: 20-200 Hz) |

## Lock modes

1. End-gap lock (default). Every bass note ends 0-30 ticks before the next
   kick at or after its start. Use for house, techno, DnB, boom-bap.
2. Declared offbeat pattern. Bass onsets sit at declared offsets between
   kicks (e.g. the 8th offbeats, ppq / 2 ticks after each kick — 48 ticks
   at the common ppq 96, one bar = 4 x ppq ticks). Declare the offset list
   computed from the READ ppq, never an assumed one; the check compares
   onset sets exactly.
3. 808 glide (trap, drill). Notes may overlap the next kick ONLY when
   `slide: true` is declared and the overlap is inside the declared glide
   window: glide_ms / 1000 x (bpm / 60) x ppq ticks (100 ms at 140 BPM is
   about 22 ticks at ppq 96 and 224 at ppq 960; compute from the read ppq
   and bpm).

Ready-made kick-to-bass declarations for the common genre grids live in
references/kick-lock-recipes.md; adapt them to the read ppq, then run the
checks.

## Acceptance checks (all executable)

Run after writing. Declared = your lock-mode declaration from step 2.

| check | action | pass rule |
|---|---|---|
| bass readback | `fl_piano_roll` `read` `{channel, pattern, include_ticks: true}` -> the response's state map carries the note count and ppq fields, and `notes[]` exposes `midi`, `time_ticks`, `duration_ticks`, `velocity`, `slide` | reported note count matches what you wrote |
| kick readback | `fl_channels` `get_step_sequence` `{index, pattern}` -> `steps[]`; tick(s) = s x ppq/4 - or piano-roll kit kick via `fl_piano_roll` `read` | kick tick set matches the declared kick template |
| downbeat coincidence | compare bar-start bass onsets (tick = b x 4 x ppq) against kick ticks | each section-change downbeat onset coincides with a kick tick; all other onsets match the declared offbeat list |
| kick gap (mode 1) | for each note: next kick tick k >= start; g = k - (time_ticks + duration_ticks) | g in 0..30 for every non-slide note |
| offbeat lock (mode 2) | onset tick set == declared offset set per bar | exact set equality |
| glide lock (mode 3) | every note overlapping a kick has `slide: true` and overlap <= declared glide ticks | no undeclared overlap survives |
| register | min/max of `midi` | 28 <= midi <= 45 |
| motion vocabulary | non-downbeat `midi` values minus root | all differences in {0, 5, 7, 12} or the declared chord-tone set |
| velocity band | `velocity` fields (0..1 float) | inside the declared band (default anchors 0.85 / 0.72) |
| mono sub | `fl_mixer` `track_info` `{track}` -> `stereo_separation` | equals 1.0; optional offline proof: `fl_audio` `loudness_report` `{path}` -> `low_end_correlation` (bass below 200 Hz) >= 0.9 (community threshold, tune freely) |

## Anti-patterns (each detected by a check above)

- Bass fighting the kick: note tails overlap kicks without a declared
  glide. Detected by the kick-gap check failing with g < 0.
- Chipmunk bass: any `midi` > 45. Detected by the register check.
- Inaudible mud: sustained notes below E1 masked by the kick. Detected by
  the register check (midi < 28).
- Stereo sub: separation != 1.0 on the bass insert or
  `low_end_correlation` < 0.9 on the bounce.
- Machine-gun 8ths: motion notes outside the declared vocabulary.
  Detected by the motion-vocabulary check.

## Variation axes

Declare before writing; record values in your working notes as the seed.

1. Lock mode: end-gap vs offbeat vs glide. Choose by genre (mode 3 only for
   808 genres) and by how syncopated the user wants the line.
2. Motion vocabulary: octaves only (driving) vs 5ths (static harmony) vs
   chord tones (melodic). Choose by harmonic density of the track.
3. Rhythmic density: 1 note per bar (dub) vs 2-4 (house pump) vs 8ths
   (DnB weight). Choose by kick density - busier kick, sparser bass.
4. Octave color: root-only E1 vs root + short E2 stabs on weak beats.
   Choose by speaker target (stabs read on small speakers).

## Worked example: 8-bar locked bassline under a 4-on-floor kick, 126 BPM

Given: kick channel index 0, four-on-floor steps {0,4,8,12} per bar; bass
channel index 7; pattern 5; key E minor; user asked for a house pump.

```
fl_channels(action="get_step_sequence", args={"index": 0, "pattern": 5})
  -> {"steps": [1,0,0,0,1,0,0,0,...], "length": 32, "pattern": 5}
fl_piano_roll(action="read", args={"channel": 7, "pattern": 5})
  -> state.ppq = 960        # read, never assume
```

Lock declaration (mode 1): kick ticks per bar {0, 960, 1920, 2880}
(step x 240). Roots on every bar downbeat; one octave stab on the 8th
offbeat (+480 ticks); end-gap 30 ticks; motion set {root, +12}; velocities
0.85 / 0.72. 16 notes over 8 bars, roots E1=28 (bars 1-4), A1=33 (bars 5-6),
G1=31 (bars 7-8); stabs one octave up. Durations in bars at ppq 960:
root 930 ticks = 0.2421875 bars; stab 450 ticks = 0.1171875 bars.

```
fl_piano_roll(action="add_notes", args={"channel": 7, "pattern": 5,
  "clear_first": true, "notes": [
    {"midi": 28, "time_bars": 0.0, "duration_bars": 0.2421875, "velocity": 0.85},
    {"midi": 40, "time_bars": 0.125, "duration_bars": 0.1171875, "velocity": 0.72},
    {"midi": 28, "time_bars": 1.0, "duration_bars": 0.2421875, "velocity": 0.85},
    {"midi": 40, "time_bars": 1.125, "duration_bars": 0.1171875, "velocity": 0.72},
    {"midi": 28, "time_bars": 2.0, "duration_bars": 0.2421875, "velocity": 0.85},
    {"midi": 40, "time_bars": 2.125, "duration_bars": 0.1171875, "velocity": 0.72},
    {"midi": 28, "time_bars": 3.0, "duration_bars": 0.2421875, "velocity": 0.85},
    {"midi": 40, "time_bars": 3.125, "duration_bars": 0.1171875, "velocity": 0.72},
    {"midi": 33, "time_bars": 4.0, "duration_bars": 0.2421875, "velocity": 0.85},
    {"midi": 45, "time_bars": 4.125, "duration_bars": 0.1171875, "velocity": 0.72},
    {"midi": 33, "time_bars": 5.0, "duration_bars": 0.2421875, "velocity": 0.85},
    {"midi": 45, "time_bars": 5.125, "duration_bars": 0.1171875, "velocity": 0.72},
    {"midi": 31, "time_bars": 6.0, "duration_bars": 0.2421875, "velocity": 0.85},
    {"midi": 43, "time_bars": 6.125, "duration_bars": 0.1171875, "velocity": 0.72},
    {"midi": 31, "time_bars": 7.0, "duration_bars": 0.2421875, "velocity": 0.85},
    {"midi": 43, "time_bars": 7.125, "duration_bars": 0.1171875, "velocity": 0.72}
  ]})
```

Verify (abbreviated to bar 1; repeat the arithmetic for all 16):

```
fl_piano_roll(action="read",
              args={"channel": 7, "pattern": 5, "include_ticks": true})
  -> {"ok": true, "state": {"ppq": 960, "noteCount": 16, "notes": [
       {"midi": 28, "time_bars": 0.0, "time_ticks": 0,
        "duration_ticks": 930, "velocity": 0.85, "slide": false, ...},
       {"midi": 40, "time_bars": 0.125, "time_ticks": 480,
        "duration_ticks": 450, "velocity": 0.72, "slide": false, ...}, ...]}}
fl_mixer(action="link_to_channel", args={"channel": 7, "track": 3})   # bass ch 7 -> insert 3
fl_mixer(action="set_stereo_separation", args={"track": 3, "separation": 1.0})
fl_mixer(action="track_info", args={"track": 3})
  -> {..., "stereo_separation": 1.0, ...}
```

Pass arithmetic: root at tick 0 ends at 930, next kick 960, gap 30 (in
0..30). Stab at 480 ends at 930, gap 30. Bar downbeats 0, 3840, 7680 ...
coincide with kick ticks. midi values 28..45 all inside E1-A2. Non-root
notes are root+12 (in the motion set). Velocities 0.72/0.85 match the
declaration. Separation 1.0 - sub is mono. Optional bounce check:
`fl_audio` `loudness_report` -> `low_end_correlation` >= 0.9.

## FL boundaries to respect

- Glides are note flags; they do not change synth behavior on every
  instrument. Slide reads back as a flag - whether the sound actually
  glides depends on the instrument; audition once (`fl_channels`
  `trigger_note` on a neighbor key, or operator listen) before claiming an
  audible 808 glide.
- CLI renders refuse while FL runs; the mono-sub bounce check needs an
  offline render (see docs/LIMITATIONS.md).
- Perceptual claims ("it grooves") need evidence: readbacks prove the grid,
  a human listens to the feel.
