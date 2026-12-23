# Lo-fi pack

Community defaults (tune freely). Conventions follow the style of Attack
Magazine's Beat Dissected series (https://www.attackmagazine.com/technique/beat-dissected/),
paraphrased, never quoted.

## Parameters

| parameter | default | range | why |
|---|---|---|---|
| BPM | 80 | 70-90 | head-nod window |
| swing | 0.58 | 0.55-0.65 | heavy lilt is the genre |
| bars | 2 | 1-4 | loops stay short and repeat |

## Grid (16 steps per bar)

| voice | steps | velocity (0..127) |
|---|---|---|
| kick | 0, 7, 10 / 0, 7, 10, 13 | 105; pickups 100 |
| snare | 4, 12 | 95 (softer than pop backbeats) |
| closed hat | 0, 2, 4, 6, 8, 10, 12, 14 (8ths) | 80 on 0, 8; 60 elsewhere |
| ghost snare | 7 or 15, 1-2 per bar | 28-45 |
| open hat | none | - |

## Humanize offset (lo-fi goes higher than other packs)

Rack swing handles step lilt; note-level dust comes from the piano-roll
humanize on melodic channels, and from velocity scatter on drum steps.

- Step-sequencer drums: after the base map, push 1-2 hat or kick hits per
  bar off their band value by 8-12 (e.g. kick 112 -> 100) with
  `fl_channels` `set_step_param`. Keep every hit inside the voice band.
- Piano-roll melodic channels: `fl_piano_roll` `humanize` with
  `timing_jitter_bars` 0.01-0.02 and `velocity_jitter` 0.15-0.25 - higher
  offsets than the subtle 0.005-0.015 other genres use.
- Humanize is random: run it once, read back, and re-run only if a note
  drifted outside the declared band (read `fl_piano_roll` `read` velocities).

## Variations

- Vinyl dip: drop ALL velocities 5-10 points below the map for a dusty
  verse loop; restore for the chorus loop.
- Ghost swap: move the ghost from 7 to 15 every other bar - choose by the
  sample's tail.

## Pack checks (beyond SKILL.md acceptance checks)

1. Swing inside 0.55..0.65 (`get_swing`).
2. Ghost count 1-2 per bar in 25..50 (`get_step_params`).
3. At least 2 deliberate velocity deviations from the base map per bar,
   each still inside the voice band (the "dust" check).

## Traps

- Humanizing step-sequencer timing: rack swing is the only step timing
  control; `fl_piano_roll` `humanize` does not touch step grids. Do not
  stack jitter on top of 0.65 swing - the loop falls apart.
- Quantized-sterile lo-fi (swing below 0.55, zero ghosts, flat velocities)
  is the anti-pattern this pack exists to avoid.
