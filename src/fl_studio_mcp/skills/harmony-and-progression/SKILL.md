---
name: harmony-and-progression
title: Harmony and Progression
description: >-
  Plans, writes, and verifies chord progressions and cadences in FL Studio
  through the fl_compose, fl_piano_roll, fl_patterns, fl_transport, and
  fl_project tools, then proves every write with a score readback. Use when
  the user asks for chord progressions, harmony, chord stabs, pads, cadences,
  modal mixture, ii-V-I, I-V-vi-IV, doo-wop, Andalusian, blues changes, a
  bass-and-chords pair, or names a key and wants chords written into a
  pattern.
metadata:
  genre: any
  bpm-window: 70-140 (community default, tune freely)
---

# Harmony and progression

Write chord progressions into FL Studio patterns, then prove them with a score
readback. For melodies over these chords, use the melody-and-motif skill.

## Declare before you write

Decide and state these four things before any tool call. Writing chords without
them produces chord-soup (random chords) or diatonic mush (correct notes, no
plan).

1. Key root and mode, for example "C major" or "A minor".
2. Progression family by Roman numerals, for example ii-V-I.
3. Cadence target: which chord the phrase ends on and why.
4. Harmonic rhythm: how often the chord changes.

Record the declaration in project memory so later sessions inherit it:

```
fl_project action="memory_update" musical_context={key: "C", scale: "major", bpm: 96, time_signature: "4/4"}
```

## Progression families

Families and cadence taxonomy follow standard functional harmony as documented
by Open Music Theory; the paraphrased guide with attribution is this skill's
reference file (see Reference at the end). Read it when the user names a style
or you need to pick a family.

`fl_compose` action `list_progressions` returns the built-in Roman-numeral
templates. Verified keys:

| Template | Function arc | Typical use |
|---|---|---|
| I-V-vi-IV | tonic, dominant, substitute tonic, pre-dominant | pop loop, any mood |
| vi-IV-I-V | same chords, minor-leaning start | pop loop, softer entry |
| I-vi-IV-V | tonic, substitute tonic, pre-dominant, dominant | doo-wop ballad loop |
| ii-V-I | pre-dominant, dominant, tonic | jazz and RnB cadence |
| I-IV-V | tonic, pre-dominant, dominant | rock and blues base |
| i-VI-III-VII | minor tonic around the circle | minor pop and trap loops |
| i-iv-v | minor tonic, pre-dominant, minor dominant | dark minor loop |
| i-VII-VI-V | Andalusian descent to the dominant | flamenco and minor anthems |
| 12-bar-blues | I7 x4, IV7 x2, I7 x2, V7-IV7-I7-V7 | blues and jump-hop |

Every template emits root-position triads or sevenths in closed position
around the `root` you pass. For inversions or custom voicings, compute pitches
with `fl_compose` action `chord_notes` (`root`, `quality`, `inversion`) and
write them yourself with `fl_piano_roll` action `add_notes`.

## Parameters

| Parameter | Default | Range | Why |
|---|---|---|---|
| Harmonic rhythm | 1 chord per bar (community default, tune freely) | 0.5-2 bars per chord | one chord per bar keeps function readable at loop length |
| Borrowed chords | at most 2 per 8 bars (community default, tune freely) | 0-4 per 8 bars | mixture beyond this dissolves the declared key |
| Chord register | within 2 octaves of the declared root | keep top note under C6 | low chords turn muddy, high chords fight the melody |
| Pattern length | 16 steps per bar in 4/4 | up to 512 steps (32 bars in 4/4) on FL 2026+ | the tool rejects `steps` above 512 (FL itself would clamp silently); tile with `repeats` or use multiple patterns |

If the user overrides any parameter here, follow the user.

## Write workflow

1. Confirm the score script is installed: `fl_piano_roll` action `status`
   must report `installed: true`. Piano-Roll writes need the matching
   ComposeWithLLM score script speaking score mutation protocol 2
   (docs/LIMITATIONS.md).
2. Create the pattern: `fl_patterns` action `create` with a `name`. FL
   allocates the next empty slot and returns its 1-based `index` (fact,
   docs/LIMITATIONS.md). Use that returned index in every later call.
3. Set the loop length: `fl_patterns` action `set_length` with `index` and
   exactly one of `bars`, `beats`, or `steps` (`steps` up to 512 on FL 2026+).
   The receipt reports the resulting length in steps, beats, and bars.
4. Emit the chords: `fl_compose` action `emit_chord_progression` with
   `channel` (0-based Channel Rack index), `progression`, `root`, `scale`,
   `chord_length_bars` equal to the declared harmonic rhythm, `repeats`
   (1..8 - tiles the template: chords x chord_length_bars x repeats bars
   total, keep it equal to the declared pattern length), `pattern`, and
   `clear_first=true`.
5. Pair a bass: `fl_compose` action `emit_bassline` with the same
   `progression`, `root` two octaves down, `scale`, and matching
   `bar_length`; pick `pattern_style` from `root`, `octaves`, `walking`,
   `eighths`.
6. Beyond templates (mixture, inversions, substitutions): build each chord
   with `chord_notes` and write the bar with `add_notes`.
7. Verify with the acceptance checks. Every write invalidates earlier
   readbacks, so run the checks after the last mutation.

Never prove a write with `fl_project` action `changed_flag`: `changedFlag`
misses script-side edits (docs/LIMITATIONS.md), so only a
content readback is evidence.

## Modal mixture

A borrowed chord is a chord whose pitch classes leave the declared key's
diatonic set - bVI and bVII (and bIII, iv) in a major key borrowed from the
parallel minor, or the major V in a minor key (raised leading tone: textbook
sources treat that one as native to minor rather than true mixture, but it
still leaves the natural-minor set, so declare it for the diatonic gate).
Declare every borrowed chord in the plan. The diatonic gate below treats undeclared out-of-key notes as
failures, not as style.

## Acceptance checks

Readback shape from `fl_piano_roll` action `read`:
`{"ok": true, "state": {"notes": [{"midi", "time_bars", "duration_bars",
"velocity", ...}], "noteCount": N, "ppq": 96, "quarters_per_bar": 4.0,
"time_signature": [4, 4]}}`. Compute checks from the `notes` array in the
readback state.

| Check | Run | Pass condition |
|---|---|---|
| Diatonic gate | `fl_piano_roll` action `read`; reduce each bar's pitches to pitch classes (midi % 12) | every bar's classes sit in the declared key's set, unless the bar is declared borrowed |
| Family match | `fl_compose` action `analyze_musical_context` with `channel` and `pattern`; read `chords` and `progression_summary` | bar-by-bar roots match the declared template exactly or match a declared substitution |
| Key agreement | the chord content itself (readback), with `analyze_musical_context`'s `key` as advisory only | every bar's pitch classes sit in the DECLARED key's set; the analyzer's key guess may legitimately differ on short loops (a bare ii-V-I in C also fits G major — verified live 2026-12-23, analyzer read G at 0.905 confidence while the progression was exactly Dm7-G7-Cmaj7). The declared key is ground truth, never the guess |
| Harmonic rhythm | `fl_piano_roll` action `read`; count bars containing a new chord onset | equals the declared harmonic rhythm |
| Cadence lands | `fl_piano_roll` action `read`; inspect the final bar's pitch classes | final chord equals the declared cadence target |
| Mixture budget | `fl_piano_roll` action `read`; count declared borrowed bars per 8 | at most 2 per 8 bars at the default |
| Loop length | `fl_patterns` action `list` | reported steps equal 16 times the declared bars (4/4) |
| Tempo | `fl_transport` action `status` or `fl_project` action `metadata` | reported bpm equals the declared tempo |

`analyze_musical_context` works offline too: pass the read notes as its
`notes` argument when you want to re-check without touching FL.

## Anti-patterns

Each failure maps to a check above, so fix and re-run.

- Chord-soup: chords with no declared family. Family match fails.
- Diatonic mush: all notes in key but no function plan and no target. Cadence
  lands fails or the plan has no dominant heading to a resolution.
- Undeclared borrowing: out-of-key pitch classes not in the plan. Diatonic
  gate fails.
- Harmonic-rhythm drift: chords change at uneven bars with no declaration.
  Harmonic rhythm fails.
- Scale contradiction: emitting with a `scale` that differs from the declared
  key, for example a major template over a minor track. Key agreement fails.
- Trusting `changedFlag`: the flag misses script-side edits. Only a read
  counts.

## Variation axes

Declare which axes you are varying so "same vibe, different" stays
reproducible:

1. Family rotation: keep the key, swap the family per section. Choose by the
   section's job (stability: I-V-vi-IV; lift into a chorus: vi-IV-I-V).
2. Cadence target: end on I (closed) or on V (open, invites the loop). Choose
   by whether the section should feel finished.
3. Harmonic rhythm: 1 chord per bar for clarity, 2 per bar for drive. Choose
   by tempo and density of the other parts.
4. Mixture placement: borrow right before the cadence for maximum lift.
5. Voicing: invert chords with `chord_notes` `inversion` to smooth bass
   motion between adjacent chords.

Log the chosen axes and any seed with `fl_project` action `memory_update`
using `decision={kind: "composition", summary: "...", details: {...}}`. Read
it back with `fl_project` action `memory_get`.

## Worked example: ii-V-I in C major at 96 BPM

Call sequence, with expected readback shapes:

1. `fl_transport` action `set_tempo` args `{bpm: 96}`. Confirm with
   `fl_transport` action `status`; it reports `bpm: 96.0`.
2. `fl_piano_roll` action `status`; expect `{"installed": true, ...}`.
3. `fl_patterns` action `create` args `{name: "ii-V-I C"}`; expect the new
   1-based `index` and `name`. Assume it returned index 3.
4. `fl_patterns` action `set_length` args `{index: 3, steps: 48}` (3 bars x 16
   steps); expect a receipt with `requested_steps: 48`, `length_steps: 48`,
   `length_beats: 12.0`, `length_bars: 3.0`, `steps_per_bar: 16.0`.
5. `fl_compose` action `emit_chord_progression` args
   `{channel: 1, progression: "ii-V-I", root: "C4", scale: "major",
   chord_length_bars: 1.0, pattern: 3, clear_first: true}`. Writes 12 notes:
   Dm7 [62, 65, 69, 72] at bar 0, G7 [67, 71, 74, 77] at bar 1, Cmaj7
   [60, 64, 67, 71] at bar 2, each `duration_bars: 1.0`, `velocity: 0.78`.
6. `fl_compose` action `emit_bassline` args
   `{channel: 2, progression: "ii-V-I", root: "C2", scale: "major",
   bar_length: 1.0, pattern_style: "octaves", pattern: 3, clear_first: true}`.
   Writes 6 notes: D2/D3, G2/G3, C2/C3, half a bar each.
7. Verify: `fl_piano_roll` action `read` args `{channel: 1, pattern: 3}`;
   expect `ok: true` and `state.noteCount: 12` with the bar pitch sets listed
   in step 5.
8. Verify: `fl_compose` action `analyze_musical_context` args
   `{channel: 1, pattern: 3}`; expect one `chords` entry per bar with roots
   D, G, C in that order (Dm7, G7, Cmaj7). The analyzer's `key` is advisory:
   a bare ii-V-I commonly reads as G major because the pitch collection fits
   both keys — the declared key C is ground truth, and
   `pitch_range` reads min 60 / max 77.
9. Accept: every pitch class sits in C major, the V7 to I motion is an
   authentic cadence on the tonic.

## FL boundaries

Facts verified live; details in docs/LIMITATIONS.md.

- Score and Piano-Roll writes need the matching ComposeWithLLM score script
  (score mutation protocol 2). Check `fl_piano_roll` action `status` first.
- `changedFlag` misses script-side edits. Prove writes by content readback.
- `patterns.create` allocates the next empty slot; reuse its returned index.
- Pattern loop lengths run 1..512 steps on FL 2026+ (32 bars in 4/4) — a longer `set_length` request is rejected with the cap message (FL natively clamps above 512 silently, live-verified 2026-12-28, so the bridge refuses pre-dispatch); tile with `repeats` (1..8) or arrange across multiple patterns; older builds return
  `ok: false` from `set_length`.
- `fl_patterns` action `clear` opens a modal Confirm dialog in FL and blocks
  until a human answers it. Prefer `fl_piano_roll` action `clear` on one
  channel in unattended flows.

## Reference

Read references/progression-families.md once before choosing a family; it
holds the progression-family guide, the cadence taxonomy, and source
attribution.
