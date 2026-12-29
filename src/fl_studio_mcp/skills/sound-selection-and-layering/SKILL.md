---
name: sound-selection-and-layering
description: "Selects and layers sounds for FL Studio projects from three verified pools - the indexed local sample library, Patch Mine harvested .fst/.flp patch states, and operator-approved licensed downloads - enforcing role tags on every loaded sound, key/BPM matching with recorded transpositions, layer budgets, and provenance sidecars before anything enters the project. Use when asked to find, pick, choose, search, validate, import, download, layer, stack, or tune samples, kicks, 808s, loops, one-shots, presets, or patches, or to make a sample fit a key or tempo."
metadata:
  genre: any
  bpm_window: 60-200 BPM
  sources_date: 2026-12
---

# Sound Selection and Layering

Pick sounds from verified pools, prove they are what they claim to be, record
how each one was bent to fit, and build them into the project offline. Every
action name below is verified against `src/fl_studio_mcp/tools/`.

Which stock plugin makes which instrument (guitar, keys, drums, bass...) and the
add-any-sound decision tree (Patch Mine preset search -> sample search -> offline
generator channel -> synth): see [references/instruments-and-plugins.md](references/instruments-and-plugins.md).

## Hard boundaries (verified 2026-12, see docs/LIMITATIONS.md)

1. FL's live API cannot load instruments or set a sample path. The qualified
   attach path is `fl_samples(action="import")` or `fl_project(action="flp_build")`
   channels with `sample_path` - copy-on-write on a saved `.flp`, round-trip
   verified - then reopen in FL Studio. Live browser selection cannot attach
   samples (`ui.browserSelect` is navigation only).
2. Patch grafts ride `fl_project(action="flp_build")`: channels accept
   `patch_path`/`patch_graft` (real `.fst`/`.flp` binary state from Patch
   Mine), `mixer_chains` accepts a chain graft. Reopening a project that
   references a missing plugin shows FL's modal error dialog - graft only
   patches whose plugins the user has, and say so.
3. `fl_samples(action="fade")` and `fl_samples(action="stretch")` are offline
   DSP on plain WAV copies (Ogg/FLAC/MP3 are refused - convert first). The
   source file is never modified; `output_path` is required.
4. The sample rate is not stored in the FLP format the builder handles, so a
   built project cannot pin a render rate; check `sample_validate`'s
   `sample_rate` per file instead.
5. CLI renders refuse while FL Studio is open and mp3 CLI export failed on
   the tested install. Render wav/flac with FL closed.
6. A bare plugin name on a generator channel can reopen as an empty Sampler
   and render silence. Prefer sample-backed channels or Patch Mine grafts,
   and prove audibility by measurement.

## 1. Tag a role for every loaded sound

Fixed role vocabulary (overlaps both the sample index categories and the
Patch Mine role tags, without matching either exactly):
`kick, 808/sub, snare, clap, hat, perc, bass, lead, pad, pluck, keys, vox,
loop, fx`.

- Encode the role in the channel name at build time, e.g.
  `"Kick - punchy (L1)"`, `"Sub F - tuned +1st"`; lane/track names get roles
  too (`"Drums"`, `"Bass"`, `"Melody"`, `"FX"`).
- Persist the mapping with
  `fl_project(action="memory_update", args={"flp_path": ..., "channel_roles": {"0": "kick", "2": "bass"}})`
  so future sessions know what each channel is.
- For Patch Mine, search by role:
  `fl_plugins(action="patch_mine_search", args={"query": "reese", "role": "bass"})`.

Default: every sound gets exactly one primary role; a layered second kick is
still role `kick` with an `(L2)` suffix. If the user names roles differently,
follow the user.

## 2. Match key and tempo; record every transposition

One-shots (kick, snare, 808) match the project key. Loops additionally match
the project tempo.

Deterministic limits (community defaults, tune freely):

| parameter | default | range | why |
|---|---|---|---|
| pitch shift per sample | <= +/-3 semitones | 0-3 st | beyond ~3 st artifacts dominate |
| loop tempo delta before stretch | <= +/-4% | 0-4% | keeps stretch artifacts inaudible |
| stretch ratio bounds | 0.25-4.0 | tool limit | `sample_stretch` hard bound |
| layers per drum hit | <= 3 total | 1-3 | phase smearing beyond |
| extra layers per drum hit | <= 2 | 0-2 | main + tail + body is enough |
| layer detune | <= +/-10 cents | 0-10 cents | wider detune reads as a miss |

If the user overrides a limit, follow the user, and record the override in
the plan.

Workflow:

1. Read the candidate's truth from the index:
   `fl_audio(action="search_samples", args={...})` returns per file
   `root_note`, `key_scale`, `bpm`, `duration_sec`, `centroid_hz`,
   `crest_db`, `sub_ratio`, `rms_dbfs`, `score`. Never guess a key or BPM.
2. Compute the transposition: `semitones = target_key - root_note`. If
   `abs(semitones) > 3`, pick another sample; do not bend past the limit.
3. For loops, compute `delta = abs(loop_bpm - target_bpm) / target_bpm`. If
   `delta > 0.04`, either pick another loop or stretch offline. Rate is
   SPEED: above 1 is faster/shorter, so `rate = target_bpm / loop_bpm` —
   `fl_samples(action="stretch", args={"path": ..., "rate": target_bpm/loop_bpm, "output_path": ...})`
   (a 100 BPM loop onto a 96 BPM track uses rate 0.96). Sanity-check the
   receipt: the stretched `duration_sec` should scale by
   `loop_bpm / target_bpm`. Repitching instead costs ~5.95% speed per
   semitone with zero artifacts; small tempo deltas stretch cleanly, so
   stretch is the default fit method. Search with `bpm` + `bpm_tolerance`
   to pre-filter (half/double time matches included).
4. Record every bend in the plan table: sample, `root_note` -> target key,
   semitones, stretch rate. A transposition that is not recorded did not
   happen - the readback is the evidence.
5. Note-level pitch moves belong to the Piano Roll
   (`fl_piano_roll` `transpose`), channel-wide knob offsets to
   `fl_channels(action="set_pitch")` after reopen (it reports
   `pitch_semitones` + `pitch_cents` and clamps to the channel's pitch
   range; the bridge sets cents, so fractional semitones work).

## 3. Layer within budget

- One hit = main layer plus at most 2 extras (community default): e.g. punchy
  main kick + low-tail sub kick. Total <= 3 layers per hit role.
- Tune extras within +/-10 cents of the main layer; declare the cents in the
  plan (`(L2, +5c)`), apply after reopen with
  `fl_channels(action="set_pitch", args={"index": n, "semitones": 0.05})`.
- Complement spectra, not waveforms: pick the extra by measured contrast from
  the index (`sub_ratio` for depth, `crest_db` for punch, `centroid_hz` for
  brightness) or by acoustic similarity:
  `fl_audio(action="search_samples", args={"similar_to": "<main layer path>"})`.
- Meld stacked one-shots offline before building: trim tails with
  `fl_samples(action="fade", args={"path": ..., "fade_out": 0.08, "output_path": ...})`.
- Check layer coherence before stacking: two one-shots whose attack
  transients start in opposite polarity (or a millisecond apart) cancel low
  end instead of adding. Give each extra layer a tiny 1-5 ms `fade_in`
  via `fl_samples(action="fade", ...)` (short fades blend transients), and
  after the render use `loudness_report`'s `low_end_correlation` /
  `correlation` as the mono-coherence proxy. An explicit polarity flip per
  layer is a manual FL step (channel settings) - declare it in the plan
  when used.
- Give each layer one frequency slot - sub (below ~100-120 Hz), body
  (~100-250 Hz), attack (2-5 kHz) - and let the measured fields, not ear
  fatigue, decide which layer owns the sub. For sub roles, apply the
  bass-and-groove-lock mono rule after reopen:
  `fl_mixer(action="set_stereo_separation", args={"track": n, "separation": 1.0})`.

## 4. Provenance before anything loads

- `fl_samples(action="validate", args={"path": ...})` first: magic-byte
  container checks, never extensions; archives/executables/HTML-as-audio are
  refused with evidence. Returns `format`, `sample_rate`, `channels`,
  `duration_seconds`, `size_bytes`, `sha256`.
- `fl_samples(action="import", args={"path": ...})` copies (never moves) into
  the managed per-user samples folder and writes a `.prov.json` provenance
  sidecar (`source_path`, sha256, retrieval/import time). Identical re-import
  is idempotent; different content at the same name is refused with both
  hashes. Build only from the receipt's `destination_path`.
- Downloads fail closed: no sources are approved by default.
  `fl_samples(action="source_add", args={"url_prefix": "https://host/pack", "license": "CC-BY-4.0"})`
  approves one HTTPS prefix with a mandatory license; then
  `fl_samples(action="download", args={"url": ...})` records source, license,
  sha256 and time in the sidecar. Every redirect hop must match the prefix.
  Never invent or assume a license string.

## 5. Choose the pool

| pool | reach for it when | entry point |
|---|---|---|
| local sample library | ordinary one-shots and loops | `fl_audio(action="index_samples")` once, then `fl_audio(action="search_samples")` |
| Patch Mine | synth presets, FX chains, genre patch ideas | `fl_plugins(action="patch_mine_index")` once, then `fl_plugins(action="patch_mine_search")`; graft via `flp_build` |
| approved downloads | a pack the user names or licenses | `source_add` then `download`, never before approval |

Default order: local library first (provenance already recorded), Patch Mine
for synthesized voices, downloads only when the user supplies or approves the
source. If the user names a specific pack or file, follow the user.

## 6. Build into the project, reopen, tune, verify

1. One `fl_project(action="flp_build")` call carries the selected sounds:
   `channels[].sample_path` = managed copy paths (or `patch_path` for
   grafts), `mixer_track` routing, role-tagged names. Preview `dry_run=true`,
   publish `dry_run=false`.
2. Reopen the generated `.flp` in FL Studio; sample-backed channels load
   directly. A missing-plugin dialog means a graft's plugin is absent - close
   the dialog, remove or replace that channel, rebuild.
3. Apply declared fine tuning live: `fl_channels(action="set_pitch")` (cents
   mode; readback `pitch_semitones`/`pitch_cents`), or transpose notes via
   `fl_piano_roll`.
4. Verify audibility by measurement, not by receipt: render (FL closed,
   wav) and run `fl_audio(action="loudness_report", args={"path": ..., "target_lufs": -14.0})`;
   a finite integrated LUFS proves the channel chain made sound. Silence or
   a name-only generator channel means rebuild with a real sample or graft.
   Timbre and layer balance stay a human listen.

Acceptance checks - run all, every time:

| check | how | pass condition |
|---|---|---|
| role tag on every loaded sound | `fl_project` `inspect_flp` channel names (or `memory_get` roles) | every channel name carries a role token from the vocabulary |
| key match recorded | plan transposition table vs search receipts `root_note` | every one-shot has a recorded bend, abs <= 3 st |
| tempo match recorded | loop `bpm` vs target, or stretch receipt `rate` | delta <= 4% or a recorded stretch 0.25-4.0 |
| layer budget | count channels per hit role in the build inputs | <= 3 per hit, extras <= 2, detune <= 10 cents |
| provenance | import/download receipts: `sidecar_path` per sample | zero un-sidecar'd `sample_path` values in the build |
| container truth | `validate` receipt precedes every import | no import without a validate receipt |
| audibility | render + `loudness_report` | integrated LUFS finite (not silence) |

## Anti-patterns and the checks that catch them

| anti-pattern | check that fails |
|---|---|
| chipmunk transposes (beyond 3 st) | key-match limit |
| off-key one-shots (no recorded bend) | transposition table completeness |
| off-tempo loops forced in (>4% without stretch) | tempo-match check |
| untagged layer stacks (mystery channels) | role-tag check |
| unbounded stacks (4+ layers per hit) | layer budget count |
| samples with no provenance (direct OS paths in the build) | sidecar presence check |
| trusting file extensions | `validate` magic-byte receipt |
| downloading before approval | `sample_download` fails closed by design; never route around it |
| assuming a render is audible | render + `loudness_report` finite LUFS |

## Variation axes

1. Pool: local library / Patch Mine graft / approved download - pick by
   availability and provenance need (default order above).
2. Layer strategy: single tight sample (default for pop) vs stacked hit
   within budget (EDM/club weight). Declare the layer count per hit role.
3. Character target: `character` boosts in search (`punchy`, `subby`,
   `dark`, `bright`, `short`, `long`, `tonal`) - pick from the genre ask,
   verify against measured `centroid_hz`/`crest_db`/`sub_ratio`.
4. Fit method: pitch bend (<= 3 st, default for one-shots) vs stretch (<= 4%
   delta, default for loops) vs picking a better sample (when limits bind).
Record the combination as a variation seed:
`fl_project(action="memory_update", args={"decision": {"kind": "composition", "summary": "seed=<n> pool=<p> layers=<l> fit=<f>"}})`.

## Worked example: kick + sub pair, F minor at 96 BPM

Target: project key F minor, tempo 96. Layer plan: kick main only (L1),
808 sub (L1, tuned), plus one declared kick tail layer (L2, +5 cents).

```json
fl_audio(action="index_samples", args={})
fl_audio(action="search_samples", args={"category": "kick", "key": "F", "character": "punchy", "limit": 5})
fl_audio(action="search_samples", args={"category": "808", "key": "F", "character": "subby", "limit": 5})
```

Expected `search_samples` readback shape:

```json
{"ok": true, "db_path": "...", "total_matches": 12, "returned": 5,
 "results": [{"path": "C:/Packs/.../kick_grim_90.wav", "filename": "kick_grim_90.wav",
   "folder": "...", "category": "kick", "duration_sec": 0.31,
   "root_note": "F", "key_scale": null, "bpm": 90,
   "centroid_hz": 1200.5, "crest_db": 14.2, "sub_ratio": 0.41,
   "rms_dbfs": -8.9, "score": 2.9}]}
```

Pick the kick whose `root_note` is F (zero transposition) and the 808 whose
`root_note` is closest to F. Say the winner 808 reads `root_note: "E"` -
transposition +1 st, inside the 3 st limit, recorded in the plan:

| sound | file | root -> target | bend | layers | cents |
|---|---|---|---|---|---|
| kick main | kick_grim_90.wav | F -> F | 0 st | L1 | 0 |
| kick tail | kick_tail_short.wav | F -> F | 0 st | L2, fade_out 0.08 s | +5 |
| 808 sub | 808_dark_e.wav | E -> F | +1 st | L1 | 0 |

Prove and stage each file:

```json
fl_samples(action="validate", args={"path": "C:/Packs/Drums/kick_grim_90.wav"})
```

Expected shape: `{"path": "...", "format": "wav", "sample_rate": 44100,
"channels": 1, "duration_seconds": 0.31, "size_bytes": <int>, "sha256": "..."}`.

```json
fl_samples(action="import", args={"path": "C:/Packs/Drums/kick_grim_90.wav"})
fl_samples(action="fade", args={"path": "C:/Users/me/fLMCP/imported_samples/kick_tail_short.wav", "fade_out": 0.08, "output_path": "C:/Users/me/fLMCP/imported_samples/kick_tail_short_faded.wav"})
fl_samples(action="import", args={"path": "C:/Users/me/fLMCP/imported_samples/kick_tail_short_faded.wav"})
fl_samples(action="import", args={"path": "C:/Packs/Bass/808_dark_e.wav"})
```

Expected `import` readback shape:

```json
{"ok": true, "source_path": "C:/Packs/Drums/kick_grim_90.wav",
 "destination_path": "C:/Users/me/fLMCP/imported_samples/kick_grim_90.wav",
 "sidecar_path": "C:/Users/me/fLMCP/imported_samples/kick_grim_90.wav.prov.json",
 "idempotent_reuse": false, "format": "wav", "size_bytes": <int>, "sha256": "..."}
```

Build with role-tagged names and managed paths only:

```json
fl_project(action="flp_build", args={
  "output_path": "C:/Users/me/songs/selection_F96.flp",
  "tempo": 96.0, "title": "Selection F 96",
  "channels": [
    {"name": "Kick - punchy (L1)", "kind": "sampler", "sample_path": "C:/Users/me/fLMCP/imported_samples/kick_grim_90.wav", "mixer_track": 1},
    {"name": "Kick - tail (L2, +5c)", "kind": "sampler", "sample_path": "C:/Users/me/fLMCP/imported_samples/kick_tail_short_faded.wav", "mixer_track": 1},
    {"name": "Sub F - tuned +1st", "kind": "sampler", "sample_path": "C:/Users/me/fLMCP/imported_samples/808_dark_e.wav", "mixer_track": 2}
  ],
  "mixer_tracks": {"1": "Kick", "2": "Sub"},
  "dry_run": true
})
```

Expected preview shape: `{"ok": true, "dry_run": true, "mode": "compile_new",
"output_path": "...", "verified": {"ppq": 96, "tempo": 96.0,
"channel_count": 3, "pattern_count": 0, "note_count": 0, "warnings": []}}`.
Re-run with `"dry_run": false`, then persist the roles:

```json
fl_project(action="memory_update", args={"flp_path": "C:/Users/me/songs/selection_F96.flp", "channel_roles": {"0": "kick", "1": "kick", "2": "bass"}, "decision": {"kind": "composition", "summary": "kick+808 selected; 808 E->F +1st; tail +5c"}})
```

Reopen in FL Studio, then apply the declared cents and the recorded 808
transposition live (channel indices from `fl_channels(action="all")`):

```json
fl_channels(action="set_pitch", args={"index": 1, "semitones": 0.05})
fl_channels(action="set_pitch", args={"index": 2, "semitones": 1.0})
```

Expected readback shape: `{"ok": true, ... "pitch_semitones": 1.0,
"pitch_cents": 100 ...}` (the bridge sets cents; values clamp to the
channel's pitch range - the +/-10-cent tail sits far inside it).

Prove it is audible (FL closed, wav):

```json
fl_project(action="render", args={"flp_path": "C:/Users/me/songs/selection_F96.flp", "format": "wav"})
fl_audio(action="loudness_report", args={"path": "C:/Users/me/songs/selection_F96.wav", "target_lufs": -14.0})
```

Assert a finite integrated LUFS (not null, not -inf). Then and only then
call the pair audible; tone judgement is a human listen.

## Summary defaults

| parameter | default | escape |
|---|---|---|
| pool order | local -> Patch Mine -> approved download | user-named source wins |
| fit method | bend one-shots <= 3 st; stretch loops <= 4% | beyond limits, pick another sample |
| preview | `dry_run=true` first for every build | publish after checks pass |
| provenance | validate + import receipt for every sound | never build from un-sidecar'd paths |
