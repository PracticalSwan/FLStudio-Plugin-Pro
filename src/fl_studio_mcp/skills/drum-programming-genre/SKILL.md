---
name: drum-programming-genre
description: Programs genre-correct drum grooves into FL Studio through this server's fl_* tools. Picks tempo, pattern length, per-channel step grids, and 0-127 velocity maps for house, techno, trap, boom-bap, drum-and-bass, and lo-fi from its reference packs, writes them into existing Channel Rack sampler channels or a piano-roll drum kit, then verifies grids, velocity bands, ghost-note counts, and swing scope by readback. Use when the user asks for genre drums, a beat, a groove, four-on-floor, half-time, swung hats, hat rolls, ghost notes, or a DnB breakbeat, or when fl_compose genre output needs genre-correct tuning and verification.
metadata:
  genres: house, techno, trap, boom-bap, drum-and-bass, lo-fi
  bpm-window: 70-150 (DnB 172-176)
  sources-date: 2026-12
---

# Genre drum programming

Write a genre-correct drum groove into the project, then prove it landed with
readbacks. Six packs in `references/` declare each genre's tempo, grid,
velocities, swing, and traps. This file covers what all packs share.

## Hard limits (facts, verified against `src/fl_studio_mcp/tools/`)

- One 4/4 bar = 16 step-sequencer steps (4 steps per beat). Step indices are
  0-based; pattern indices are 1-based; Channel Rack indices are 0-based.
- `fl_patterns` `set_length` takes exactly one of `bars`, `beats`, or `steps`
  (`steps` 1..512 — FL caps the loop length at 32 bars in 4/4). It is FL Studio 2026+; older builds return `ok=False`.
  The bridge reads the native timebase (`getRecPPQ`/`getRecPPB`) before
  converting bars or beats to steps.
- Step-sequencer velocity is a 0..127 integer per step (`set_step_param`,
  param `velocity`). Piano-roll note velocity is a 0..1 float; FL's native
  default is ~0.78. Convert the maps below: 0-127 value / 127.
- Swing (`fl_channels` `set_swing`) is ONE rack-wide knob, 0.0..1.0, FL 2026+.
  It delays the second 16th of each pair - 0-based steps 1, 3, 5, ... (FL's
  manual counts from 1 and calls these the "even" steps) - on every channel
  that has step data in the pattern. Swing units are FL-knob values;
  MPC/Ableton swing percentages do not map 1:1, so audition any pack amount
  before trusting it (deep-house variants often swing even though straight
  house does not). No per-channel swing action exists on this surface.
- `changedFlag` misses script-side edits. Never gate acceptance on
  `fl_project` `changed_flag`; verify with the read actions below.
- A script cannot create channels or load samples (the event-196 path is a
  reference only). Drum writes target channels that already exist. To add
  channels or change `channel_count`, ride `flp_builder`: offline build, then
  reopen the project.

## Workflow

1. Resolve channels. `fl_channels` `all` maps names ("808 Kick", "Clap",
   "CHat", "OHat") to 0-based indices. Require one channel per drum voice the
   pack needs. If channels are missing, stop and tell the user: either they
   add channels in FL, or the project is rebuilt offline via `flp_builder`.
   A piano-roll kit (single channel, GM map: 36 kick, 38 snare, 42 closed
   hat, 46 open hat) is the fallback for one-channel setups.
2. Set tempo. `fl_transport` `set_tempo` with the pack's default BPM (or the
   user's value). Confirm with `fl_transport` `status` (field `bpm`).
3. Create the pattern. `fl_patterns` `create` (returns `{"index", "name"}`),
   then `fl_patterns` `set_length` with `steps` = 16 x bars. Do this BEFORE
   writing grids: step writes are rejected beyond the pattern length.
4. Write grids. One `fl_channels` `set_step_sequence` per drum channel with
   the pack's 0/1 list (16 values per bar, 1..512 total) and `pattern` set
   explicitly. The bridge re-reads the grid and rejects on mismatch.
5. Accent velocities. One `fl_channels` `set_step_param`
   (`param: "velocity"`, `value` 0..127) per hit step, per the pack map.
   SELECTION PRECONDITION: `set_step_param` and `get_step_params` have no
   `pattern` argument - they act on the currently selected pattern.
   `patterns.create` selects the new pattern; for any other target run
   `fl_patterns` `select` first and confirm with `fl_patterns` `current`.
   Trap hat rolls: `param: "repeat"`, FL repeat code 0..14. Code 0 is one
   hit; higher codes subdivide the step into a roll - ramp velocity upward
   across the roll's steps rather than firing one level (the rising shape
   is what reads as a roll). Read back with
   `get_step_params` and audition once (`fl_channels` `trigger_note`)
   before trusting a specific code's subdivision.
6. Apply swing only when the pack declares it. `fl_channels` `set_swing`
   with `amount` = percent / 100.
7. Verify. Run every acceptance check below. Judge from readback values,
   never from write receipts alone.

For one-channel piano-roll kits, write the same grids as notes with
`fl_piano_roll` `add_notes` (velocity = 0-127 map / 127), or use
`fl_audio` `emit_dnb_groove` for 2-bar DnB breaks (styles `amen`,
`think`, `modern`, `halftime`; writes GM drum notes). `fl_compose`
`emit_drum_pattern_step_seq` is the fast path for multi-channel racks when a
built-in style matches, but its built-in patterns are NOT the pack grids;
still run the pack's acceptance checks.

## Defaults

If the user overrides any default here or in a pack, follow the user.

| parameter | default | range | why |
|---|---|---|---|
| target | existing step-sequencer sampler channels | 1 channel per voice | script cannot create channels or load samples |
| pattern length | 2 bars (32 steps) | 1..512 steps (32 bars in 4/4) | 2 bars give a variation point; `set_length` needs FL 2026+ |
| velocity scale | 0..127 step-param integers (piano roll: /127) | 0..127 | the map below is stated once, on one scale |
| swing | per pack (0.00 for straight genres) | 0.00..0.65 | rack-wide knob; straight genres must stay at 0 |
| kit fallback | piano-roll channel, GM 36/38/42/46/51 | - | works without per-voice channels |

## Velocity map (community default, tune freely; scale 0..127)

| voice | band | notes |
|---|---|---|
| kick | 100-120 | highest on bar downbeats |
| snare / clap | 95-115 | backbeat anchor |
| downbeat hats | 80-100 | half-bar downbeats: steps 0 and 8 within each bar (matches the worked example and the generator contour) |
| offbeat hats | 50-75 | 8th offbeats and 16th fills |
| ghost snares | 25-50 | at most 0-2 per bar, never adjacent to the backbeat |

## Genre packs

All windows and grids are community defaults (tune freely). Pick by the
user's genre word; if two could apply, pick by tempo they gave.

| pack | BPM | swing | signature | file |
|---|---|---|---|---|
| house | 118-126 | 0.00 | four-on-floor kick + offbeat open hats | references/house.md |
| techno | 130-140 | 0.00-0.08 | four-on-floor, straight kick, sparse hats | references/techno.md |
| trap | 130-150 | 0.00 | half-time snare + hat rolls | references/trap.md |
| boom-bap | 85-95 | 0.52-0.58 | swung kick offbeats + ghost snares | references/boombap.md |
| drum-and-bass | 172-176 | 0.00 | 2-step kick/snare at 16ths | references/dnb.md |
| lo-fi | 70-90 | 0.55-0.65 | swung, ghost-heavy, humanized | references/lofi.md |

## Acceptance checks (all executable)

Run after every write. Compare against the chosen pack's declared values.

| check | action | pass rule |
|---|---|---|
| grid matches template | `fl_channels` `get_step_sequence` `{index, pattern}` per drum channel; readback `{"steps": [0/1...], "length": N, "pattern": P}` | `steps` equals the pack grid exactly (onset set per voice) |
| velocities in bands | `fl_channels` `get_step_params` `{index, step}` per hit; readback `{"index", "step", "params": {"velocity": 0..127, ...}}` | every hit inside its voice's band above |
| ghost-note count | same readback as velocity; count snare hits in 25..50 | 0-2 per bar (per pack) |
| piano-roll kit equivalent | `fl_piano_roll` `read` `{channel, pattern}`; notes carry `midi` and `velocity` (0..1) | group by `midi` (GM map), velocity x 127 in band |
| swing amount and scope | `fl_channels` `get_swing` -> `{"ok": true, "swing": v}`; then `get_step_sequence` on EVERY rack channel in the pattern | `v` equals pack amount; channels outside the pack are all-zero (rack-wide swing then touches only pack channels) |
| pattern length | `fl_patterns` `list` | reported length matches 16 x declared bars |
| tempo | `fl_transport` `status` | `bpm` inside the pack window (or user value) |

## Anti-patterns (each detected by a check above)

- Machine-gun drums: every hit at one velocity, no ghosts. Detected by the
  velocity-band check (all hits identical = fail) and ghost count 0.
- Swung techno kick: any swing on a straight four-on-floor genre. Detected by
  `get_swing` > 0.08 in the techno pack, plus the grid check confirming the
  kick sits only on steps 0, 4, 8, 12.
- Quantized-sterile boom-bap: swing 0.52-0.58 missing or ghost count 0.
  Detected by the swing check and the ghost-count check.
- Roll spam: hat rolls on more steps than the pack declares. Detected by
  `get_step_params` `repeat` > 0 on undeclared steps.

## Variation axes

Declare the values before writing and record them in your working notes as
the variation seed, so "same vibe, different" is reproducible.

1. Hat subdivision: 8ths (sparse, older styles) vs 16ths (driving) vs 16ths
   plus rolls (trap, modern). Choose by era and energy; default from the pack.
2. Ghost density: 0 (house, techno) to 2 per bar (boom-bap, lo-fi). Choose by
   how human the user wants the loop; ghosts never sit next to the backbeat.
3. Velocity contour: flat (techno), downbeat accents (house), rising arc over
   4 bars (builds, trap). Choose by arrangement role of the loop.
4. Fill placement: end of bar 2, 4, or 8, using the pack's fill vocabulary.
   Choose by loop length in the arrangement.

## Worked example: 126 BPM house, 2 bars

User: "126 house groove, 2 bars" with channels Kick=0, Clap=1, CHat=2,
OHat=3 already in the rack.

```
fl_transport(action="set_tempo", args={"bpm": 126})
  -> {"bpm": 126.0, "previous_bpm": 120.0}
fl_patterns(action="create", args={"name": "House Drums A"})
  -> {"index": 5, "name": "House Drums A"}          # P = 5
fl_patterns(action="set_length", args={"index": 5, "steps": 32})
  -> {"ok": true, "index": 5, "requested_steps": 32, "length_steps": 32,
      "length_beats": 8.0, "length_bars": 2.0, "steps_per_bar": 16.0}
```

Grids (32 steps, written per channel):

```
Kick: 1 on steps 0,4,8,12,16,20,24,28
Clap: 1 on steps 4,12,20,28
CHat: 1 on all 16ths EXCEPT 2,6,10,14,18,22,26,30 (open-hat steps)
OHat: 1 on steps 2,6,10,14,18,22,26,30
```

```
fl_channels(action="set_step_sequence", args={"index": 0, "pattern": 5,
  "steps": [1,0,0,0, 1,0,0,0, 1,0,0,0, 1,0,0,0,
            1,0,0,0, 1,0,0,0, 1,0,0,0, 1,0,0,0]})
fl_channels(action="set_step_sequence", args={"index": 1, "pattern": 5,
  "steps": [0,0,0,0, 1,0,0,0, 0,0,0,0, 1,0,0,0,
            0,0,0,0, 1,0,0,0, 0,0,0,0, 1,0,0,0]})
# CHat: 1 at 0,1,3,4,5,7,8,9,11,12,13,15,16,17,19,20,21,23,24,25,27,28,29,31
# OHat: 1 at 2,6,10,14,18,22,26,30  (same call shape)
```

Velocity pass (one call per hit step; full table):

| channel | steps | velocity |
|---|---|---|
| Kick (0) | 0, 16 | 112 |
| Kick (0) | 4, 8, 12, 20, 24, 28 | 104 |
| Clap (1) | 4, 20 | 108 |
| Clap (1) | 12, 28 | 100 |
| CHat (2) | 0, 8, 16, 24 | 84 |
| CHat (2) | 1,3,4,5,7,9,11,12,13,15,17,19,20,21,23,25,27,28,29,31 | 62 |
| OHat (3) | 2, 6, 10, 14, 18, 22, 26, 30 | 66 |

```
fl_channels(action="set_step_param", args={"index": 0, "step": 0,
                                           "param": "velocity", "value": 112})
# ...repeat per table row and step; house swing stays 0.00, no set_swing call
```

Verify:

```
fl_channels(action="get_step_sequence", args={"index": 0, "pattern": 5})
  -> {"steps": [1,0,0,0,1,0,0,0,...32 values...], "length": 32, "pattern": 5}
fl_channels(action="get_step_params", args={"index": 0, "step": 0})
  -> {"index": 0, "step": 0, "params": {"velocity": 112, "pitch": 64, ...}}
fl_channels(action="get_swing", args={})
  -> {"ok": true, "swing": 0.0}
```

Pass rule: kick onset set == {0,4,8,12,16,20,24,28}; all kick velocities in
100..120; clap in 95..115; hats 62..84 inside their bands; swing 0.0; every
non-drum channel in pattern 5 reads all-zero (swing scope vacuously clean).

## FL boundaries to respect

- CLI renders refuse while FL runs; live audition (`trigger_note`) or an
  operator listen covers "does it groove". Perceptual claims need evidence.
- `fl_patterns` `clear` opens a modal Confirm dialog in FL Studio and blocks
  the bridge until a human answers; prefer targeted
  `fl_channels` `clear_step_sequence` per channel.
- Preset stepping wraps and applies after the callback; do not build velocity
  or roll logic on preset state.
