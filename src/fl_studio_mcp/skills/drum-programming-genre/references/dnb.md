# Drum and bass pack

Community defaults (tune freely). Conventions follow the style of Attack
Magazine's Beat Dissected series (https://www.attackmagazine.com/technique/beat-dissected/),
paraphrased, never quoted.

## Parameters

| parameter | default | range | why |
|---|---|---|---|
| BPM | 174 | 172-176 | modern 2-step window |
| swing | 0.00 | 0.00 | DnB groove comes from placement, not swing |
| bars | 2 | 2-4 | the break phrase is 2 bars |

## Grid (16 steps per bar; write 32 steps)

| voice | steps (bar A / bar B) | velocity (0..127) |
|---|---|---|
| kick | 0, 10 / 0, 7, 10 | 110; 100 on the bar-B pickup at 7 |
| snare | 4, 12 / 4, 12 | 105; ghost at 15 bar B, 35 |
| closed hat | all 16ths / all 16ths | 85 on 8ths, 58 on odd 16ths |
| open hat | 14 bar A / 14 bar B | 60 |
| ride | none, or all 8ths at 45 for liquid variants | - |

The 2-step signature is kick NOT on beat 3: it hits the downbeat and the
"and" of beat 3 (step 10) while the snare keeps 4 and 12.

## Fast path for one-channel kits

`fl_compose` `emit_dnb_groove` writes a 2-bar, 32-step break as GM notes
(36 kick, 38 snare, 42 closed hat, 46 open hat, 51 ride) into a piano roll.
Styles: `amen`, `think`, `modern` (default), `halftime`. Its built-in
patterns are not the grid above; still run the checks below against the
style you chose.

## Variations

- Bar-B ghost density 1 vs 2 (`amen` style tolerates more) - choose by how
  busy the bassline is.
- Snare swap 12 -> 11 on the second bar of a 4-bar loop (roll illusion) -
  use sparingly, at most once per 4 bars.

## Pack checks (beyond SKILL.md acceptance checks)

1. Kick onset sets per bar: A = {0,10}, B = {0,7,10} (or the declared
   variant). A kick at 8 (beat 3 downbeat) is a fail - that is the 2-step
   rule.
2. Snare onsets {4,12} in both bars; ghost only in the declared band 25..50.
3. Swing == 0.00.

## Traps

- Four-on-floor reflex at 174 BPM is half the tempo feel of DnB - the
  genre is felt at ~87 BPM half-time over a 174 BPM grid.
- Do not swing DnB hats to fake shuffle; use ghost snares and velocity
  instead.
