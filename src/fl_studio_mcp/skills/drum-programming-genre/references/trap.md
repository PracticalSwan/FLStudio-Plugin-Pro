# Trap pack

Community defaults (tune freely). Conventions follow the style of Attack
Magazine's Beat Dissected series (https://www.attackmagazine.com/technique/beat-dissected/),
paraphrased, never quoted.

## Parameters

| parameter | default | range | why |
|---|---|---|---|
| BPM | 140 | 130-150 | felt half-time at 70-75 |
| swing | 0.00 | 0.00-0.10 | trap is straight; rolls carry the motion |
| bars | 2 | 1-4 | 808 patterns usually span 2 bars |

## Grid (16 steps per bar)

| voice | steps | velocity (0..127) |
|---|---|---|
| kick | 0, 6, 9 (bar A); 0, 6, 10, 12 (bar B) | 110; 100 on the pickup hits |
| snare | 8 only (half-time, once per bar) | 105 |
| closed hat | all 16ths | 90 on 8ths, 64 on odd 16ths |
| open hat | none, or step 15 of bar B at 55 | - |
| rolls | repeat param on hat steps 14, 15 of bar B | same hat velocity |

Roll recipe: `fl_channels` `set_step_param` `param: "repeat"` on the last
1-2 hat steps of bar B. Code 0 is one hit; higher codes subdivide the step
into a roll. Verify the subdivision by readback (`get_step_params`) plus one
audition (`trigger_note`) - and keep rolls on at most 2 steps per 2 bars
until the user asks for more.

Ghost snares: 0-1 per bar at step 11 or 15, velocity 30-45, only in trap
with boom-bap influence (drill often keeps them out).

## Variations

- Snare on 8 vs snare on 7 and 11 (double-time feel) - choose by the user's
  reference energy.
- Kick pickup swap: steps 6/9 vs 6/10/12 - choose by how busy the 808 line
  is (busier 808, fewer kick pickups).

## Pack checks (beyond SKILL.md acceptance checks)

1. Snare fires ONLY on step 8 per bar (half-time anchor); any snare on 4 or
   12 is a fail.
2. Roll steps match the declaration exactly (`get_step_params` `repeat` > 0
   only on declared steps).
3. Closed-hat even-step velocity >= odd-step velocity by at least 20.

## Traps

- Machine-gun hats (flat 90 on every 16th) - detected by the velocity-band
  check; the 8th/16th split is mandatory.
- Placing the snare at 4 and 12 out of habit - that is full-time backbeat,
  the opposite of trap's half-time.
