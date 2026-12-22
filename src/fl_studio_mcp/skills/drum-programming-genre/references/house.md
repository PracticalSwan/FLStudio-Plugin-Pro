# House pack

Community defaults (tune freely). Conventions follow the style of Attack
Magazine's Beat Dissected series (https://www.attackmagazine.com/technique/beat-dissected/),
paraphrased, never quoted.

## Parameters

| parameter | default | range | why |
|---|---|---|---|
| BPM | 124 | 118-126 | club house core tempo |
| swing | 0.00 | 0.00-0.04 | house is straight; keep the kick straight |
| bars | 2 | 1-4 | one variation point per loop |

## Grid (16 steps per bar; bar 2 repeats unless varied)

| voice | steps | velocity (0..127) |
|---|---|---|
| kick | 0, 4, 8, 12 | 104; bar downbeats (step 0) 112 |
| clap or snare | 4, 12 | 108 on beat 2 (step 4), 100 on beat 4 (step 12) |
| open hat | 2, 6, 10, 14 (offbeat 8ths) | 66 |
| closed hat | every 16th EXCEPT open-hat steps | 84 on steps 0, 8; 62 elsewhere |

Optional shaker/percussion layer: 16ths at 40-55, muted steps 0 and 8.
Ghost snares: not used in house.

## Variations

- Bar-2 open hat drop (skip steps 18, 26) for breath before a phrase turn.
- Swap clap for rimshot on deep/dubby house; keep the velocity map.
- Ride instead of closed hats for looser classic house; velocities 70/50.

## Pack checks (beyond SKILL.md acceptance checks)

1. Kick onset set is exactly {0,4,8,12} per bar - any extra kick step is a
   fail (this is what keeps the genre four-on-floor).
2. Open hat present at every offbeat 8th {2,6,10,14} - a missing offbeat
   open hat reads as techno or pop, not house.
3. Swing == 0.00 unless the user asked otherwise.

## Traps

- Do not put the open hat on 16th offbeats (odd steps 1,3,5...); that is
  garage, not house.
- Do not accent closed hats above 100; they must sit under the open hat.
