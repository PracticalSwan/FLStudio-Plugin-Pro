# Techno pack

Community defaults (tune freely). Conventions follow the style of Attack
Magazine's Beat Dissected series (https://www.attackmagazine.com/technique/beat-dissected/),
paraphrased, never quoted.

## Parameters

| parameter | default | range | why |
|---|---|---|---|
| BPM | 134 | 130-140 | peak-time window |
| swing | 0.00 | 0.00-0.08 | light swing on hats only; kick stays straight |
| bars | 2 | 1-8 | loops are long and hypno |

## Grid (16 steps per bar)

| voice | steps | velocity (0..127) |
|---|---|---|
| kick | 0, 4, 8, 12 | 108 flat; 112 allowed on bar downbeats |
| clap/snare | none in minimal; 4, 12 for warehouse variants | 100 |
| closed hat | all 16ths | 88 on 8ths (even steps), 56 on odd 16ths |
| open hat | 2, 10 (sparse) or none | 60 |
| metallic perc / rim | 7 and/or 15, one hit per bar | 45-60 |

The kick is a metronome: never move it, never swing it.

## Variations

- Hat gap loop: mute one 16th per bar (step 7 or 15) for a ticking feel.
- Rumble lives on a separate bass channel (see the
  bass-and-groove-lock skill), not on the kick channel.
- Intensity by velocity contour, not by new voices: raise closed-hat 8ths
  from 88 toward 100 across 4-bar phrases.

## Pack checks (beyond SKILL.md acceptance checks)

1. Kick onset set exactly {0,4,8,12}; kick velocity 100..120 with variance
   <= 8 (near-flat is the genre's sound).
2. Swing <= 0.08. The rack-wide knob delays odd 16ths on the kick too if it
   had odd-step hits - it does not in this grid, so the kick stays straight;
   verify the kick grid anyway.
3. Closed-hat velocities alternate inside 50..100 with even steps >= odd
   steps by at least 20 (the ticking accent).

## Traps

- Swung techno kick is the classic tell of a broken techno loop; if the user
  wants swing, move hats to the piano roll and humanize there instead.
- Do not stack clap + open hat + perc on step 2; maximalism kills the
  sparse techno read.
