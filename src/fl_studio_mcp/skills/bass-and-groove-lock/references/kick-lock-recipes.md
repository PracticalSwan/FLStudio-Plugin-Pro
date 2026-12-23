# Kick-lock recipes

Tick offsets assume 4/4 and ppq read from the bass readback. Step-to-tick:
tick = step x (ppq / 4). Ticks below use ppq = 960 for readability; recompute
from the read value. Velocity is the 0..1 float scale.

## Four-on-floor (house 118-126, techno 130-140)

Kick steps {0, 4, 8, 12} -> ticks {0, 960, 1920, 2880} per bar.

| element | declaration |
|---|---|
| mode | 1 (end-gap) or 2 (offbeat 8ths) |
| roots | bar downbeats, tick b x 3840, duration 930 (gap 30) |
| motion | octave stab at +480 ticks, duration 450 |
| velocities | 0.85 roots, 0.72 stabs |
| register anchors | root within E1-A2; stab = root + 12 (keep <= 45) |

Trap: doubling the stab to every 8th turns the line into an eighths pump;
declare it as mode 2 with offsets {480} only if the user asked for sparse.

## Boom-bap (85-95, swing 0.52-0.58)

Kick steps {0, 7, 10} (bar A), {0, 7, 10, 13} (bar B). Rack swing shifts odd
16ths on step-sequenced channels; piano-roll bass is NOT swung by the rack
knob, so write swung placements explicitly: the step-7 kick (straight tick
1680 at ppq 960) lands ~1/3 of a 16th (~80 ticks, swing 0.55) later -
declare 1760 instead of 1680 when locking under the swung kick.

| element | declaration |
|---|---|
| mode | 1 (end-gap) |
| roots | downbeats, duration ends 0-30 ticks before the step-10 kick |
| motion | 5th below/above root on the +7 kick's answer, or rest |
| velocities | 0.85 roots, 0.75 motion |
| register anchors | E1-C2 for dark samples |

Trap: quantized piano-roll bass under a swung drum grid sounds stiff; either
place bass ticks at swung positions (mode 2, declared offsets) or keep the
bass on long roots where placement is coarse.

## Trap half-time (130-150)

Kick steps {0, 6, 9} (bar A), {0, 6, 10, 12} (bar B). Snare on 8.

| element | declaration |
|---|---|
| mode | 3 (808 glide, 0-200 ms declared; default 100 ms) |
| roots | follow the kick onsets (808 = the kick voice usually), slide notes into the next root |
| glide ticks | ms / 1000 x (bpm / 60) x ppq (100 ms, 140 BPM, ppq 960 -> 224 ticks) |
| velocities | 0.9 first root, 0.78 later roots |
| register anchors | F1-G1 (29-31) for dark 808s, up to C2 (36) |

Trap: overlap without `slide: true` is a mode-3 fail (kick-gap check). Also
the 808 often IS the kick channel - if so, skip the bass channel and treat
the kick's piano-roll notes as the bass line, still verifying register.

## DnB 2-step (172-176)

Kick steps {0, 10} (bar A), {0, 7, 10} (bar B); snare {4, 12}.

| element | declaration |
|---|---|
| mode | 2 (offbeat: roots at kick ticks, stabs at +660 ticks = 16th 11) |
| roots | kick-coincident onsets, each ending 30 ticks before the next kick (ppq 960): step-0 root ends 2370 (duration 2370), bar-B step-7 root 1680->2370 (duration 690) |
| motion | octave jumps only; 16th pickup stabs at +240 after bar-B step 7 |
| velocities | 0.85 roots, 0.7 stabs |
| register anchors | F1-D2 (29-38); sub sine layer stays root-only |

Trap: long sustained bass across the step-10 kick reads as a tie-fight;
keep durations inside the kick gaps.
