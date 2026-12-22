# Boom-bap pack

Community defaults (tune freely). Conventions follow the style of Attack
Magazine's Beat Dissected series (https://www.attackmagazine.com/technique/beat-dissected/),
paraphrased, never quoted.

## Parameters

| parameter | default | range | why |
|---|---|---|---|
| BPM | 90 | 85-95 | classic sample-era window |
| swing | 0.55 (52-58%) -> amount 0.52-0.58 | 0.52-0.58 | the genre's signature lilt |
| bars | 2 | 1-4 | one kick variation per loop |

## Grid (16 steps per bar)

| voice | steps | velocity (0..127) |
|---|---|---|
| kick | 0, 7, 10 (bar A); 0, 7, 10, 13 (bar B) | 112 downbeat, 104 pickups |
| snare | 4, 12 | 105 |
| closed hat | 0, 2, 4, 6, 8, 10, 12, 14 (8ths) | 84 on 0, 8; 66 elsewhere |
| ghost snare | 7 or 15, 0-2 per bar | 30-45 |
| open hat | none by default | - |

Steps 7 and 13 are odd 16ths: rack swing (0.52-0.58) delays them, and that
delay IS the boom-bap feel. Keep the swing inside the window; verify with
`fl_channels` `get_swing`.

## Variations

- Bar-B kick {0, 7, 10, 13} vs {0, 10} - choose by how much the loop needs
  to breathe under a vocal.
- Ghost placement 7 (answered by kick) vs 15 (pick-up into bar 1) - choose
  by the sample's phrase.
- Swap closed 8ths for 16ths at lower velocity in dusty jazz-influenced
  loops.

## Pack checks (beyond SKILL.md acceptance checks)

1. Swing amount inside 0.52..0.58 (`get_swing`); swing 0.00 makes the loop
   quantized-sterile (anti-pattern).
2. Ghost count 1-2 per bar in velocity 25..50 on the snare channel
   (`get_step_params`); zero ghosts fails.
3. Kick onsets include an odd 16th (7 and/or 13) - a boom-bap kick that
   never plays off the 8th grid loses the genre.

## Traps

- Do not add swing per-channel thinking; the knob is rack-wide. Melodic
  channels sharing this pattern's step grid get swung too - keep them on the
  piano roll (piano-roll notes ignore rack swing) or accept the shift.
- Do not fix the odd-step kicks by hand after setting swing; that double
  counts the lilt and sounds stiff.
