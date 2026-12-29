# Baseline capability inventory

Source: upstream 1.0.0 `088ba4bc4806913b0ffe06336ffc6e112af697f8`; registry refreshed against the live Python registry (`scripts/gen_tools_doc.py`, Batch 10 state, 2026-12-23). The generated [TOOLS.md](TOOLS.md) is the CI-gated live reference and enumerates **267 flat actions**, **15 default compact tools** (4 discovery + 11 domain routers), **9 resources** (8 `fl://` views including the `fl://skills` index, plus the `ui://flmcp/session-console` MCP App) with a `fl://skills/{name}` resource template, and **8 prompts**. These counts describe implementation, not independently verified live coverage.

| Registry group | Flat actions | Requirement mapping | Execution/support class |
| --- | ---: | --- | --- |
| meta | 14 | R16, R19 | Native bridge, discovery, offline journal, conditional recovery |
| transport | 17 | R02 | Native; version/driver dependent |
| patterns | 16 | R04 | Native; FL 2026 additions conditional |
| channels | 26 | R03, R07 | Native; plugin and version conditional |
| mixer | 46 | R06, R12, R14 | Native, DSP, conditional workflows |
| plugins | 26 | R07, R11 | Native, project/preset inspection and descriptor sweeps; conditional |
| playlist | 11 | R05 | Native properties and markers; full clip editing not native |
| arrangement | 7 | R02, R05 | Native; version conditional |
| automation | 5 | R08 | Native recording; offline compiler in project |
| project | 28 | R01, R05, R08, R13, R15, R19 | Native, FLP, GUI, CLI render |
| ui | 11 | R15 | Native/GUI, OS conditional |
| piano_roll | 17 | R04, R13 | Piano Roll script, MIDI/score file processing, GUI trigger |
| generators | 15 | R10 | Offline theory/generation; native emission conditional |
| voice | 6 | R09 | DSP, authorized recording, optional dependencies |
| audio | 16 | R09, R12, R14 | DSP, optional capture/stem processing |
| samples | 6 | R09, R12 | Offline validation, managed import/provenance, approved-source downloads |
| **Total** | **267** | | |

Requirements not fully delivered by registry groups: R17 research-qualified skills; R18 approved Figma and desktop app; R20 independent package and installer/distribution. R16 remote tunnel: qualified in restricted representative scope (Batch 03 connector, Batch 06 multi-client invariants). R19 existing validations are not proof of complete policy enforcement; validate destructive actions, untrusted metadata, credentials, capture and tool permissions before release.

## Batch 04 checkpoint

The current local catalog has 268 flat actions (Batch 04 added two exact-tick Playlist selection actions; Batch 08 added five plugin descriptor/preset tools and a six-tool samples group), while the compact surface is 15 tools and the remote default (`full`) now serves the complete local surface — 268 flat tools + 11 compact routers — with restricted `read` (3 tools) / `tempo` (4 tools) profiles as explicit opt-ins. See the [installed native API inventory](BATCH04_API_INVENTORY.md) and [qualification checkpoint](BATCH04.md). Actual native Piano Roll reads, note insertion/edit/replacement/delete, MIDI exchange, chord/arpeggio, quantize, transpose, duplicate, humanize, timeline selection, step-grid and guarded routing passed on the 96 PPQ, 4/4 fixture. The per-handler status column distinguishes evidence from pending or restricted cases. Alternate native meter/PPQ are not qualified. The table above remains the historical upstream baseline.

## Baseline evidence and future inventory

Every flat action and parameter is listed in TOOLS.md; the [API notes](FL_API_2026.md) identify post-stub changes and native API version differences. The initial unit/stub, DSP and offline tests exercised many components, but do not qualify every action individually. Batch 01 verified live stdio/MIDI communication, metadata/transport/channel/mixer reads, tempo and routing changes, mixer fader readback, Piano Roll notes, native save/reopen, and WAV rendering with a real sample source on FL 26.2.1 build 5875 (API 45). Other actions remain unverified, conditional or unavailable unless separately tested. Batch 04 maps every applicable documented Image-Line function to a typed implementation, supported version, restrictions and concrete test ID/receipt. Batch 07 onward handles additional project/DSP/GUI gaps.

Known limits include bare generator specifications that reopen silently without instrument state, native Playlist clip placement/deletion, loading Channel Rack instruments, full arbitrary preset control, edition/license-specific plugins, FLP round-trip preservation, capture drivers and client audio modalities. See LIMITATIONS.md and BASELINE.md. Keep separate source-inventory, implementation and live-qualification statuses.
