# Instruments and plugins — your FL Studio install

Which stock generator makes which instrument, and the flow for adding ANY
sound this server can reach. The generator list below is read from one
real install's plugin database (the stock FL set; example patch counts in
parentheses come from that install's Patch Mine index — your counts will
differ). Rebuild YOUR index with
`fl_plugins(action="patch_mine_index")` (runs without FL Studio), then
search it with `fl_plugins(action="patch_mine_search", ...)`. The stock
generators listed here ship with every FL Studio Producer install unless
noted.

## Generator → instrument family (your install)

| Instrument wanted | Use this plugin (your install has it) | Notes |
|---|---|---|
| Electric / acoustic guitar | **FL Slayer** (64 patches indexed) | FL's string-modeling guitar; presets in the plugin database and Patch Mine. FLEX also carries guitar packs; Plucked! is a karplus-strong pluck (nylon-ish) |
| Piano / keys | **FL Keys** (with FKY Grand/Nice/Rhodes variants), Autogun for pads over keys | SoundFont Player loads any .sf2 piano bank |
| Strings (bowed/pluck) | **Sakura** (string modeling), Plucked!, Sytrus/Harmor string patches | Patch Mine `role: pad` or `plugin: Sakura` |
| Bass (synth) | **BooBass** (electric bass simulation), Transistor Bass (303-class), Sytrus/Harmor/Morphine bass patches, 3x Osc for sub | Patch Mine `role: bass`; our `gen_emit_bassline` writes notes; `plugin_shape_sound` has a `reese_bass`/`tight_808` intent |
| Bass (808/sub) | **DirectWave** or Sampler with an 808 sample; FLEX 808 packs | see sound-selection layering for the mono-sub rule |
| Drums (acoustic/electronic kit) | **FPC** (pad kit), **Drumaxx** (physical modeling), Fruity DrumSynth Live, BassDrum / Fruit Kick (synth kick), Fruity DX10 | our `gen_emit_drum_pattern_step_seq` writes genre grids into any of these |
| Chopped beats / loops | **Slicex**, Fruity Slicer 2, Edison | slice a loop sample into a playable kit |
| Full synthesizer (any lead/pluck/supersaw) | **Sytrus**, **Harmor**, Harmless, Sawer, Toxic Biohazard, Ogun, PoiZone, GMS, MiniSynth, SimSynth, Kepler/Kepler Exo | Patch Mine searches these by name + role (`supersaw`, `reese`, `pluck`...) |
| Sample playback (any sound you have a file for) | **DirectWave**, Sampler, Fruity Granulizer | offline `flp_build`/`build_flp` channels take `sample_path` (ev 196) |
| Multi-sample libraries / content packs | **FLEX** (59 patch states indexed) | FLEX presets load via the picker (operator-present) or an offline-grafted state |
| SoundFont banks | SoundFont Player | any .sf2 |
| Vocals (pitch/time) | **Newtone** (pitch edit), Newtime (time), Pitcher (realtime) | effect-side; content still needs a vocal sample |
| Effects / mangling | Gross Beat, Hardcore (guitar FX!), Distructor, Vocodex, Fruity Love Philter, Patcher (host + route) | Hardcore is the guitar-rack: pair it with Slayer |

Effect-side (loaded on mixer tracks, `mixer_load_effect`): the full Fruity
FX line, Maximus, LuxeVerb, Vintage chorus/phaser, Transient Processor,
distructor, plus any VST via the Wrapper (your database lists `Fruity
Wrapper`).

## The add-a-sound decision tree

When the user asks for a sound ("add an electric guitar"), walk this order
and say which branch you took:

1. **Patch first (fastest, real instrument)** — search the harvested states:
   `fl_plugins(action="patch_mine_search", args={"query": "guitar", "limit": 20})`
   (or `role` / `plugin` filters; "guitar slayer" finds factory FL Slayer
   guitars). Prefer keyword + plugin filters: `role` tags are inferred from
   names and slot text at harvest time, so states reaped from projects with
   default names ("Channel 1") carry sparse roles. Every hit carries its `plugin` and `source_path`. Graft it
   onto a new channel offline: convert the hit with
   `patch_mine.extract_channel_graft(source_path)` (for mixer chains:
   `extract_mixer_chain_graft`), pass the returned object as the channel's
   `patch_graft` in `project_flp_build` (or `project_tx_queue`
   `graft_channel`) along with `plugin` and `mixer_track`, then reopen.
   Proven live 2026-12-29: search "guitar slayer" -> factory .fst ->
   graft -> verified Guitar channel in the built file. A raw path goes to
   `patch_path` instead of `patch_graft`.
2. **Sample second** — `fl_audio(action="search_samples", args={"query": "guitar"})`
   over your indexed sample library (index first with `index_samples`).
   Guitars/keys/strings arrive as samples or loops; apply the layering
   rules above.
3. **Stock generator third** — load the instrument that owns the sound
   family (table above) via an offline `flp_build` channel
   (`{"name": "Guitar", "kind": "generator", "plugin": "FL Slayer",
   "mixer_track": N}`), then tune it live with `plugin_find_param` /
   `plugin_set_param_value` (display-string search) and
   `plugin_shape_sound` intents.
4. **Synthesize last** — `fl_audio(action="synthesize_oneshot")` builds
   usable one-shots from scratch (kinds: 808, kick, snare, hihat, open_hat,
   riser, impact; the tuned 808 covers sub-bass duties). It cannot fake a
   guitar or keys — say so and fall back to branch 1-3 for tonal
   instruments.

Boundaries that decide the branch: a script cannot create channels or load
samples into a LIVE project (`sample_import`/`flp_build` are offline +
reopen; `ui.showPicker` needs the operator); grafts need the plugin
installed (verify the user's plugin database first); `plugin_describe_params` display strings are the
only unit oracle. Say "here is the plan, which branch" when two branches
are plausible — the user usually knows whether they want a real guitar
(sample/Slayer) or a synth stand-in.
