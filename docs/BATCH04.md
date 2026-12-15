# Batch 04 — native API qualification checkpoint

**Disposition: BLOCKED, partial verified implementation.** The owner authorized Batch 04 from the final Batch 03 revision a7a6b8ada6844bc54ea4b45f5a6134f7e7cc8501. No Batch 05 work, release or main merge.

## Installed API and scope

- FL Studio Producer Edition 26.2.1 build 5875, API 45, embedded Python 3.12.1; controller/score script build 1.0.0+batch02.4, protocol 3.
- [Installed API inventory](BATCH04_API_INVENTORY.md): 452 callable symbols, 164 symbols with static handler references, 166 handler rows, 556 integer constants, documented controller callbacks and the separate factory Piano Roll reference. Static presence is not behavioral qualification. Exhaustive official-manual discrepancy matching and per-operation qualification remain open.
- Added two local Playlist selection tools, exposed through the existing compact Playlist router and mix preset. Flat catalog 255, compact 14, restricted remote 4. No native script or remote profile change.
- Explicit note arrays now have a nested typed schema; invalid numeric/Boolean values, extra fields, conflicting timing aliases, invalid target indices and out-of-range note fields fail before staging. Legacy time/duration aliases still mean bars. For FSC-derived input, explicitly select compatible fields and convert file-format units. The supported MIDI pitch range remains 0–127.
- Replacement uses the existing native import action that constructs the new notes before clearing and attempts rollback on insertion failure. Rollback is not guaranteed for every native failure.
- Optional include_ticks on Piano Roll read reconstructs integer ticks from native PPQ and quarter-note values, accepting only floating-point representation error; it does not independently authenticate the score identity.

## Qualification evidence

| Check | Observed disposition |
| --- | --- |
| Flat and compact discovery; strict note and tick input | PASS, MCP client tests |
| Playlist selection ticks 1–385, 96–192, 0–384 | PASS, actual local stdio and independent native readback at 96 PPQ / 384 ticks per bar; prior inactive selection restored |
| Invalid Playlist Boolean/fractional/empty ranges | PASS, rejected without receipt change |
| Six invalid Piano Roll write requests | PASS, actual local stdio; queue bytes and recovery receipt unchanged |
| Current fixture channel 0 to mixer insert 1 | PASS, actual stdio plus independent native channel/track reads; no route mutation |
| Note-field schema, timing aliases, replacement staging and tick reconstruction | PASS, automated simulated bridge/native tests; actual positive note operation not qualified |
| Actual explicit Piano Roll read | BLOCKED: Tools menu trigger reported success, but no matching state receipt within five seconds; previous state file unchanged, queue empty and controller receipt acknowledged. No note mutation attempted. Exact GUI cause not established. |
| Existing approved ChatGPT profile | PASS, actual health/transport read, matching generation/build, 126 BPM idle; no remote writes or runtime restart |
| Affected regression | PASS, 268 tests; Ruff, generated-tool-doc check and real offline stdio smoke passed |

The selection work used the existing disposable in-memory qualification project, not an original project or a new generation. It remains unsaved; no save, project reload, new target authorization or change of credential was performed. Original saved fixtures are protected.

## Remaining gate

Diagnose the Piano Roll callback mismatch using the exact bound FL window and verified script/menu identity without sending uncontrolled desktop input. Reproduce and verify a fresh read before attempting note writes. Complete positive/negative note and routing changes on isolated fixtures, real PPQ/meter/octave/index/boundary tests, marker/group/repeat and documented-only capability classification, and remaining native operation qualification or justified restrictions. Source presence and simulated tests are not substitutes for actual FL execution. Preserve the previously qualified restricted remote surface and operator-approved generation. No advancement until the Batch 04 gate passes.
