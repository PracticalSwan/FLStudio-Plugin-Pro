---
name: melody-and-motif
title: Melody and Motif
description: >-
  Designs, writes, and verifies melodies and motifs in FL Studio through the
  fl_compose, fl_piano_roll, fl_patterns, and fl_project tools, proving range,
  leaps, rests, and motif recurrence with a score readback. Use when the user
  asks for a melody, hook, motif, lead line, topline, counter-melody, phrase
  development, motif variation, or a scale-locked melody over existing chords.
metadata:
  genre: any
  bpm-window: 70-140 (community default, tune freely)
---

# Melody and motif

Write a singable motif, develop it, and prove the result with a score
readback. For the chords underneath, use the harmony-and-progression skill.

## Declare before you write

State these before any tool call:

1. Key and mode the melody must stay inside, for example "A natural minor".
2. Motif length and its contour: the ordered list of interval directions,
   for example "up, down, down".
3. Phrase length: how many bars the melody spans.
4. Chord-tone rule: which chord tone each strong beat lands on. Read the
   chord pattern with `fl_piano_roll` action `read` or `fl_compose` action
   `analyze_musical_context` first.

Record the declaration:

```
fl_project action="memory_update" musical_context={key: "A", scale: "minor", bpm: 96, time_signature: "4/4"}
```

## Parameters

All defaults here are community defaults (tune freely).

| Parameter | Default | Range | Why |
|---|---|---|---|
| Motif length | 1 bar | 0.5-2 bars | short enough to recognize on repetition |
| Leap budget | at most 25% of intervals wider than P4 (5 semitones); every interval wider than P5 (7 semitones) answered by a step, preferably in the opposite direction (post-skip reversal) | 0-40% | wide leaps unsettle a tune unless resolved |
| Rest density | 10-30% of the phrase span | 5-40% | notes without rests never breathe |
| Range | at most an octave plus P5 (19 semitones) | up to 2 octaves | singers and listeners lose wide-ranging tunes |
| Same-pitch repeats | at most 3 consecutive (in-house default, no external anchor) | 1-4 | more turns into a metronome |

If the user overrides any parameter, follow the user.

## Build the motif

`add_notes` defaults to `clear_first: false` (append) - pass
`clear_first: true` only for the first statement or a deliberate rewrite.

1. Write the motif explicitly with `fl_piano_roll` action `add_notes`, giving
   every note `midi`, `time_bars` (0-based bars), `duration_bars`, and
   `velocity` (0..1). This is the only way to place rests: `fl_compose`
   action `emit_melody` writes a note on every step of its grid, so its
   output can never pass the rest-density check. Treat `emit_melody` as a
   sketch seed only, and only with an integer `seed` when you need to
   reproduce it.
2. Pass `channel` (0-based) and `pattern` (1-based) on every call so the
   write lands on the target instrument.
3. Land each strong beat on a chord tone of the bar's chord from the harmony
   pattern; passing tones on weak beats may be declared.
4. Keep pitches inside the declared key set. A chromatic passing tone is
   allowed only when declared.

## Develop the motif

Recurrences keep the motif's head contour and rhythm recognizable. Verified
techniques:

- Exact repeat: `fl_piano_roll` action `duplicate` with `source_time_bars`,
  `length_bars`, `dest_time_bars`.
- Octave displacement: repeat the motif shifted +12 or -12 semitones; pitch
  classes stay in key.
- Diatonic sequence: shift every motif note by the same number of scale
  degrees, not by fixed semitones. Fixed semitone shifts leave the key; this
  is the usual cause of range-shifted, off-key melodies.
- Tail variation: keep the head, change the last one or two notes to land
  the cadence on a chord tone.
- Inversion: mirror the contour around a pivot note, then re-run the
  diatonic gate.
- Augmentation / diminution: duplicate the motif to a new window, then
  scale every duration (x2 to augment, /2 to diminish) with
  `fl_piano_roll` `edit_notes` `duration_bars` values computed per note
  from the readback (window-filtered) - the classic rhythmic development
  move (Bach Invention 1 builds whole sections this way).
- Fragmentation: duplicate the window, then delete everything after the
  head cell (`fl_piano_roll` `delete_notes`) and develop just the opening
  2-3 notes; fragments answer the full statement.
- Rhythmic displacement: shift the whole motif by half a bar or an offbeat
  via `edit_notes` `time_delta_bars` on the motif window - syncopation
  against four-on-floor is a primary EDM hook device.
- Single climax: declare one highest note per phrase and let it appear
  exactly once (add an acceptance check: the max-`midi` note occurs once).
  Pairs with the arrangement guide's single-peaked energy curve.

Every mutation invalidates earlier readbacks. Run the acceptance checks after
the last mutation. `fl_piano_roll` action `humanize` with small
`timing_jitter_bars` and `velocity_jitter` is a mutation; humanize before the
final check run.

## Acceptance checks

Readback shape from `fl_piano_roll` action `read`:
`{"ok": true, "state": {"notes": [{"midi", "time_bars", "duration_bars",
"velocity", ...}], "noteCount": N, "ppq": 96, "quarters_per_bar": 4.0,
"time_signature": [4, 4]}}`. Sort the readback `notes` array by `time_bars`
before
computing. Pitch-class set for a key: {root} plus the mode's steps mod 12.

| Check | Run | Pass condition |
|---|---|---|
| Diatonic gate | `fl_piano_roll` action `read`; reduce pitches to pitch classes | every class sits in the declared key set, unless declared borrowed or a declared passing tone |
| Motif recurrence | `fl_piano_roll` action `read`; split the phrase into motif-length windows; compare each window's head interval directions and rhythm to the motif head | at least 3 windows match, counting the first statement |
| Range | `fl_compose` action `analyze_musical_context` with `channel` and `pattern`; read `pitch_range` | `max_midi - min_midi` at most 19 |
| Leap budget | `fl_piano_roll` action `read`; intervals between adjacent notes in time order, skipping the first note after a rest longer than 0.25 bars | wider-than-P4 intervals at most 25% of all intervals; every interval wider than P5 is followed by a step of 2 semitones or less |
| Rest density | `fl_piano_roll` action `read`; 1 minus covered duration over the declared phrase span | between 0.10 and 0.30 at the default |
| Repeat cap | `fl_piano_roll` action `read`; longest run of equal `midi` in time order | at most 3 |
| Key agreement | `analyze_musical_context`; read `key` | the root and scale fields in `key` match the declared key and mode; a mismatch is a stop-and-inspect signal |
| Tempo and length | `fl_transport` action `status` for bpm; `fl_patterns` action `list` for the pattern's step length | bpm matches the declaration; steps equal 16 times the declared bars (4/4) |

## Anti-patterns

Each failure maps to a check above.

- Wall of notes: no rests. Rest density fails. Thin the window by deleting
  exact notes: read with `include_ticks=true`, then `fl_piano_roll` action
  `delete_notes` with `{midi, time_bars}` matches, or `fl_piano_roll` action
  `clear` for a full rewrite of a single-purpose channel.
- Motif never developed: one statement, no recurrence. Motif recurrence
  fails below 3.
- Range-shifted melody: the line drifts upward or downward, usually from
  fixed-semitone sequencing. Range or diatonic gate fails.
- Scale contradiction: a scale-lock or tuning change on the instrument that
  disagrees with the declared key. Re-read after any such change; the
  diatonic gate must still pass.
- Generator output as final melody: `emit_melody` output is an even random
  walk with no rests. Rest density and recurrence both fail; keep it as a
  sketch only.

## Variation axes

Declare the axes so "same vibe, different" stays reproducible:

1. Octave placement: verse statements low, chorus +12. Choose by section
   energy.
2. Development device per recurrence: exact repeat for reinforcement,
   sequence for motion, tail variation for closure. Choose by the section's
   job.
3. Rest placement: after the motif head for a breathy feel, at the bar end
   for drive. Choose by tempo.
4. Rhythmic density: eighth-note motifs for calm, sixteenths for urgency.

Record the chosen axes and any `emit_melody` seed with `fl_project` action
`memory_update` using `decision={kind: "composition", summary: "...",
details: {...}}`; read back with `fl_project` action `memory_get`. The same
`emit_melody` seed regenerates the same sketch.

## Worked example: 2-bar motif developed over 8 bars in A minor

The user asked for a 2-bar motif (an override of the 1-bar default; follow
the user). Tempo 96 BPM, pattern 3, lead channel 4, 128 steps.

1. `fl_transport` action `set_tempo` args `{bpm: 96}`; confirm with
   `fl_transport` action `status` reporting `bpm: 96.0`.
2. `fl_patterns` action `set_length` args `{index: 3, steps: 128}`; expect a
   receipt with `requested_steps: 128`, `length_steps: 128`,
   `length_beats: 32.0`, `length_bars: 8.0`, `steps_per_bar: 16.0`.
3. Statement, bars 0-2, `fl_piano_roll` action `add_notes` args
   `{channel: 4, pattern: 3, clear_first: true, notes: [...]}` with:

```
{"midi": 69, "time_bars": 0.0,   "duration_bars": 0.25,  "velocity": 0.9}
{"midi": 72, "time_bars": 0.25,  "duration_bars": 0.125, "velocity": 0.8}
{"midi": 71, "time_bars": 0.375, "duration_bars": 0.125, "velocity": 0.75}
{"midi": 69, "time_bars": 0.5,   "duration_bars": 0.25,  "velocity": 0.85}
{"midi": 67, "time_bars": 1.0,   "duration_bars": 0.25,  "velocity": 0.8}
{"midi": 64, "time_bars": 1.25,  "duration_bars": 0.25,  "velocity": 0.75}
{"midi": 65, "time_bars": 1.625, "duration_bars": 0.25,  "velocity": 0.7}
{"midi": 67, "time_bars": 1.875, "duration_bars": 0.125, "velocity": 0.65}
```

   Head contour: up, down, down. Rests at bars 0.75-1.0 and 1.5-1.625.

4. Diatonic sequence up a third, bars 2-4, same call with
   `clear_first: false`:

```
{"midi": 72, "time_bars": 2.0,   "duration_bars": 0.25,  "velocity": 0.9}
{"midi": 76, "time_bars": 2.25,  "duration_bars": 0.125, "velocity": 0.8}
{"midi": 74, "time_bars": 2.375, "duration_bars": 0.125, "velocity": 0.75}
{"midi": 72, "time_bars": 2.5,   "duration_bars": 0.25,  "velocity": 0.85}
{"midi": 71, "time_bars": 3.0,   "duration_bars": 0.25,  "velocity": 0.8}
{"midi": 67, "time_bars": 3.25,  "duration_bars": 0.25,  "velocity": 0.75}
{"midi": 69, "time_bars": 3.625, "duration_bars": 0.25,  "velocity": 0.7}
{"midi": 67, "time_bars": 3.875, "duration_bars": 0.125, "velocity": 0.65}
```

5. Exact repeat, bars 4-6, `fl_piano_roll` action `duplicate` args
   `{source_time_bars: 0.0, length_bars: 2.0, dest_time_bars: 4.0,
   channel: 4, pattern: 3}`.
6. Cadence statement, bars 6-8, head kept, tail lands on the tonic:

```
{"midi": 69, "time_bars": 6.0,  "duration_bars": 0.25, "velocity": 0.9}
{"midi": 72, "time_bars": 6.25, "duration_bars": 0.125, "velocity": 0.8}
{"midi": 71, "time_bars": 6.375, "duration_bars": 0.125, "velocity": 0.75}
{"midi": 69, "time_bars": 6.5,  "duration_bars": 0.25, "velocity": 0.85}
{"midi": 74, "time_bars": 7.0,  "duration_bars": 0.25, "velocity": 0.8}
{"midi": 72, "time_bars": 7.25, "duration_bars": 0.25, "velocity": 0.75}
{"midi": 69, "time_bars": 7.5,  "duration_bars": 0.5,  "velocity": 0.9}
```

7. Optional feel pass: `fl_piano_roll` action `humanize` args
   `{timing_jitter_bars: 0.01, velocity_jitter: 0.08, channel: 4,
   pattern: 3}`. Then re-run every check.

8. Verify: `fl_piano_roll` action `read` args `{channel: 4, pattern: 3}`;
   expect `ok: true`, `state.noteCount: 31`, and the pitches listed above.

9. Verify: `fl_compose` action `analyze_musical_context` args
   `{channel: 4, pattern: 3}`; expect `pitch_range` `min_midi: 64`,
   `max_midi: 76` (12 semitones, inside the 19 limit) and `key` A minor.

10. Accept by computation from the readback: recurrence windows start at
    bars 0, 2, 4, 6 (4 >= 3); widest interval is 5 semitones (0% over the
    leap budget); rest density 1.375 of 8 bars (17%); longest same-pitch run
    1; every pitch class in A natural minor.

## FL boundaries

Facts verified live; details in docs/LIMITATIONS.md.

- Score and Piano-Roll writes need the matching ComposeWithLLM score script
  (score mutation protocol 2). Check `fl_piano_roll` action `status` first.
- `changedFlag` misses script-side edits. Prove writes by content readback,
  never the flag.
- `patterns.create` allocates the next empty slot; reuse its returned index.
- Pattern loop lengths run 1..512 steps on FL 2026+ — FL clamps longer values silently (32 bars in 4/4), so arrange longer songs across multiple patterns; older builds return
  `ok: false` from `set_length`.

## Reference

Read references/melody-fundamentals.md once before shaping the first motif;
it holds the melodic craft guidance, the source link, and the rationale for
each default above.
