# Product requirements

## Goal
An agent can accept an original music brief, inspect the actual FL Studio environment, execute production changes, evaluate results, refine within bounded iterations and deliver editable projects and verified audio. The client supplies creative reasoning; the MCP supplies execution, discovery, evidence and research-backed skills.

## Functional scope
| ID | Domain | Required practical coverage |
| --- | --- | --- |
| R01 | Project | New/open/save/save-as/templates, project/dependency inspection, recovery and verified reopen |
| R02 | Transport/timeline | Playback, stop/pause, seek, loop, record, tempo, time signatures, markers, song/pattern modes |
| R03 | Channel/step sequencer | Create/clone/remove/reorder/group/rename, configure instruments and samplers, step/velocity/swing editing |
| R04 | Patterns/Piano Roll | Pattern lifecycle, notes, durations, velocities, pan, color, slide/portamento, score markers, quantize/humanize/chords |
| R05 | Playlist | Pattern/audio/automation clips, arrangement, move/trim/split/duplicate/consolidate where possible |
| R06 | Mixer | Levels, pan, mute/solo, stereo, routing/sends, sidechain, effects chains and metering |
| R07 | Plugins | Discovery, identity, available parameters, load/remove/presets, state, units, automation; conditional third-party controls |
| R08 | Automation | Parameter links, envelopes, clips/events, interpolation/modulation and verification |
| R09 | Samples/audio/vocals | Library, preview, import, editing, chop/stretch/pitch/loop/fade, processing, recording/monitoring and vocal tools where supported |
| R10 | Composition | Melody, harmony, bass, drums, voice leading, variation, structure, transitions, genre-adaptable original music |
| R11 | Sound design | Synthesis, envelopes, filters, modulation, layering, sampling and presets |
| R12 | Mix/master | Gain staging, EQ/dynamics, spatial effects, tonal/stereo balance, loudness, true peak, reference comparison |
| R13 | Rendering | Requested supported formats, stems/mixer tracks/MIDI, verified files, settings and project preservation |
| R14 | Analysis | Peak/RMS/LUFS, true peak, spectrum, phase, stereo, silence, beat/key confidence, sections and before/after comparison |
| R15 | UI/MIDI | Targeted FL Studio window/dialog/navigation/settings, MIDI devices and mappings; no general OS shell |
| R16 | MCP | Standard local stdio; official OpenAI Secure MCP Tunnel for private remote ChatGPT; shared behavior and multi-client correctness |
| R17 | Skills | Research-backed composition, production, synthesis, audio, mixing, mastering, critical listening and FL operation skills; actual application/audio evaluations |
| R18 | Desktop | Exact Figma reference adaptation; overview, connections, capabilities, activity, settings, accessible states and diagnostics |
| R19 | Safety | Highest-impact destruction, credentials, privacy, prompt injection; normal authorized edits automatic; correct identity, schema, concurrency, retry/readback |
| R20 | Distribution | Open-source package with qualified installer, selected client setup, upgrades/rollback, license, documentation, no secret publication |

## Coverage contract
Inventory official MIDI scripting modules (transport, mixer, channels, patterns, playlist, plugins, ui, device, general, arrangement, midi, utils and version-specific modules) and Piano Roll API score/note/marker functions. Include applicable callable operations; callbacks/constants can stay internal. Each row needs source/version, function, mapping, support class (native/project/DSP/GUI/conditional/manual/unavailable), restrictions, test IDs and evidence. Distinguish inventoried from implemented from verified. A feature is advertised only at its verified support level. No universal VST or GUI promise.

## Nonfunctional requirements
Correctness before speed; measure latency, CPU/RAM and disk overhead on the actual machine; set evidence-based targets after baseline. Avoid busy polling, repeated large context payloads, unnecessary dependency installs or GPU requirement. Preserve existing projects, unrelated settings and original media. Provide accurate error statuses, bounded operation logs and actionable recovery. No custom LLM/backend or cloud storage. Prefer deterministic local processing.

## Non-goals
General host shell/eval, arbitrary OS maintenance, DAW replacement UI, mandatory account/database/server infrastructure, multiple remote providers, access profiles, enterprise dashboards, automatic public posting, license bypass, arbitrary plugin compatibility guarantees, automatic upload of user audio, unverified AI listening claims.

## Acceptance
All applicable operations inventoried and advertised functionality verified at its stated level; unsupported cases honestly described. Actual ChatGPT tunnel plus stdio client integration; complete original editable project and verified render; no material unresolved defects; tested skills and UI; clean install/upgrade. See VERIFICATION.md and the batch plan.
