# Batch 02 corrective qualification

**Status: incomplete — representative live protocol 3 production workflow qualified; remaining client and safety gates open. Not a supported release.**

Baseline: Batch 01 representative qualification at `81c9cb9`. Protocol 3 deliberately rejects protocol 2 peers. Upgrade all controller and server processes together; do not mix versions of the FLP version-store lock implementation.

## Implemented and offline-tested

- F01–F03 (partial): strict bounded JSON messages, protocol/version/ID/identity validation, controller startup and project-load generations, per-request cross-process exclusion, and a whole-call workflow lock with generation pinning. Loading projects reject mutation. A timed-out operation may already have executed; do not replay blindly. The Windows atomic replace retry window tolerates transient sharing violations without exceeding the overall deadline.
- F06 (partial): strict Boolean receipts, batch item validation and aggregate partial-failure reporting; journal entries no longer report a failed/malformed batch as successful.
- F07 (partial): existing output files are never overwritten, even if a destination appears during rendering. Existing output directory only; link/reparse checks and same-volume hard-link publication; structural WAV/decoded compressed format validation. Compressed formats require the audio extra. Container validation does not establish audible output.
- F08 (partial): native save dispatch and Save As prompt are not persistence receipts. Typed save verifies a uniquely resolved existing FLP, changed flag, changed SHA-256 and valid FLP, or returns an explicitly unknown/unverified outcome. Save As needs manual confirmation and independent destination verification.
- F09 (partial): persistent kernel-managed version-store lock; existing legacy marker blocks access regardless of age. No automatic deletion of unknown locks. Mixed old/new writers are unsupported.
- F11 (partial): live qualification checks need meaningful postconditions; incomplete, unsupported and uncertain outcomes cannot pass. Do not automatically restore uncertain state.
- F16–F17 (partial): CI qualification branch and Windows clean wheel check; development metadata and packaging exclusions updated.

## Offline checkpoint evidence

Windows, Python 3.11.14: full pytest run 1,182 passed / 1 skipped (platform-dependent), 91.64 s; first run 1,180 passed / 1 failed / 1 skipped exposed a Windows command replacement race. Protocol tests 41 passed after fixing the bounded retry window. Ruff, native script compilation, generated tool docs, real stdio (14 unique tools), FLBench 50/50, wheel and sdist builds and fresh offline wheel installation passed. Archive member audit excluded private maintenance records, evidence, environment/credential files and caches. These results do not qualify the installed DAW, actual host clients or universal production coverage.

## Partial live verification

FL Studio 26.2.1 build 5875 (Producer Edition, API 45) loaded the protocol 3 controller; doctor answered in 85 ms. Two independent real stdio server processes completed 18 interleaved readbacks, a 126 → 127 → 126 BPM cross-client edit/readback and native Piano Roll readback. The typed Save tool correctly refused the fixture because its custom project title is not a filename and the path was absent from the recent-project list. The task-owned copy was closed without saving after inspecting the filename in FL's confirmation dialog; original and copy hashes were unchanged. Fresh native rendering of the unchanged copy produced 84,219 stereo frames at 44.1 kHz, peak 0.1677856 and RMS 0.0443957; all samples finite. Repeating the render to the existing destination was rejected and output hash preserved. No new edited-save-reopen workflow or actual Codex/Claude host session is established by these checks.

Hosted CI at c5e2203: Windows passed all applicable steps, including fresh wheel installation. Ubuntu failed one render test (1,160 passed, 22 skipped) because the test changed global sys.platform and libsndfile attempted a Windows-only entry point. Replaced global platform mutation with module-local test doubles; all 11 render tests and lint passed locally. Exact follow-up CI [49341810469](https://github.com/PracticalSwan/FLStudio-Plugin-Pro/actions/runs/49341810469) at `857529b03d7e7d8e5b449cd3efc67d3be369fe49` succeeded. Independent audit records Windows 1,173 passed / 10 skipped and Ubuntu 1,161 passed / 22 skipped; FLBench 50/50 and builds plus fresh installed-wheel checks passed on both. These are results for that exact revision, not subsequent changes.

## Independent audit continuation (December 15, 2026)

The B02-01–B02-16 handoff was reproduced against the qualification branch. This is a corrective source checkpoint, not a completed batch or an installed upgrade.

| Finding | Disposition |
| --- | --- |
| B02-01 / F12 | Named tool exclusions are discovery/availability controls; optional `FLMCP_DISABLE_ACTIONS` enforces exact native RPC exclusions before direct or batch dispatch. Raw Save and legacy Piano Roll actions require typed workflows. Semantic equivalence across all operations and agent-level authorization are not certified. |
| B02-02 | Delayed automation binds to controller/project generation, rejects initially active transport, limits jobs/points/timing/values, invalidates stale jobs and reports applied/failed points. Per-object identity, wake ownership, verified recording filters and native clip persistence remain open. Do not qualify automatic recording without verified non-audio capture settings. |
| B02-03 / F08 | Save requires a unique controller-PID-bound Windows caption and valid native changed flag, with repeated window binding during persistence verification. Custom titles, unsaved/Save As, authoritative path discovery and macOS PID binding remain limited. |
| B02-04–05 / F03 | Malformed heartbeat state/PID/generation and ambiguous nested JSON keys rejected; targeted regression tests pass. |
| B02-06 / F04–05 | Piano Roll response validates nonce, action counts, notes, timing and errors. Single-use leases expire within 15 seconds; failed triggers clear the queue, legacy staging is rejected and global hotkey fallback is removed. Controller-backed explicit selections receive pre/post generation and target checks; native script binds to FL PID. Native edit/readback passed. Authoritative score identity and cancellation of a callback already executing remain API limitations. |
| B02-07 / F01–03 | Durable shared mutation receipts persist before dispatch; unknown outcomes block later native mutations until independent readback and explicit acknowledgement. Abandoned commands are neutralized, and pending response publication is preserved. Simulated lost-response and cross-process regressions passed, including one real native tempo mutation with injected response loss and independent-process reconciliation; broader native interruption cases remain open. |
| B02-08 / F01–02 | Observed conflicting Windows main windows or mismatched PID block dispatch; native multi-instance/restart testing and macOS coverage remain open. |
| B02-09 / F13 | Journal refresh and writes use a persistent kernel lock and unique IDs. Project memory uses digest-based optimistic concurrency; stale snapshots cannot replace current data. New mixer checkpoints carry generation and reject malformed receipts or mismatched targets before writes. Legacy checkpoints remain conditional. |
| B02-10 / F09 | Mixed lock versions remain unsupported; migration and rollback boundaries not newly qualified. |
| B02-11 / F06 | Pending/unknown/partial receipts have explicit journal state and block automatic rollback; nested pending batch results are recognized. Durable unknown-outcome receipts and pre-dispatch rollback intent now prevent blind replay; interrupted undo and generation mismatch regressions passed. Independent native recovery matrix remains open. |
| B02-12 / F02–14 | Existing bounded workflow lock retained; cancellation and performance matrix incomplete. |
| B02-13 / F07 | Prior render protection and native unchanged-copy evidence retained; expanded render race/format matrix incomplete. |
| B02-14 / F11 | Live harness uses common incomplete-status classification, including nested batches; additional operation-specific native postconditions remain required. |
| B02-15 / F15 | Canonical action restrictions and receipt regressions are application-level evidence. Nested named credential fields and echoed values are redacted in journal arguments/errors; adversarial synthetic fixtures passed. Actual model behavior, recording-filter safety and all-operation policy equivalence remain open. |
| B02-16 / F16–17 | Qualification CI uses two-digit batch branch filter; runtime locks ignored; generated tools synchronized. Separate build identity, updated installation and exact-revision CI still need verification. |

The corrected controller and Piano Roll scripts were installed together with the development server after backing up the previous scripts. No audio recording, original-project modification, executable change or global AI-client configuration change was performed.

### Corrective checkpoint verification

Windows Python 3.11.14: full regression 1,225 passed / 1 skipped / 19 warnings in 110.61 s. FLBench 50/50 in 17.8 s; Ruff, both script compilations, tool documentation and actual offline stdio (14 tools) passed. Wheel and sdist built; fresh offline wheel installation and stdio passed. Archive member checks passed for the listed private paths and runtime artifacts (76 wheel members, 142 sdist members). The observed dependency warnings concern deprecated audioread modules and short librosa input windows; they were not suppressed. Prior qualification evidence remains distinct. No new native installation or live client test was performed.

### Latest native and local-client evidence

- FL Studio Producer Edition 26.2.1 build 5875/API 45: paired controller and Piano Roll scripts installed; doctor 87 ms. Two independent actual SDK stdio processes completed ten interleaved metadata reads and cross-client notes, tempo and mixer edits/readback on a new disposable sampler project.
- Initial filename-based project was absent from MRU. Typed Save correctly refused the unverified path. The test-owned launched file was then saved with independent exact-file verification; MRU subsequently resolved it. Typed Save of the edited fixture returned verified disk hash. A fresh FL process retained 126 BPM, mixer insert 1/fader 0.6, route 1 and notes 60/65/69 at bars 0/.25/.5 with durations .25/.25/.5. Graceful close succeeded.
- The paired Piano Roll script initially could not read the Hardware directory in the embedded FL interpreter. Rejected requests now emit correlated errors. The fix uses in-process PID validation and MIDI controller generation/selection pre/post checks without changing FL file-access restrictions. Direct score identity is not exposed by the public Score API ([official Piano Roll API](https://www.image-line.com/fl-studio-learning/fl-studio-online-manual/html/pianoroll_scripting_api.htm), [MIDI API](https://www.image-line.com/fl-studio-learning/fl-studio-online-manual/html/midi_scripting.htm)).
- Fresh native MCP render of the edited/reopened project: 44,100 Hz stereo, 84,219 frames, 1.909728 s, peak 0.1677856445, RMS 0.0443957174, 337,170 bytes, finite samples. A repeat to the existing WAV was rejected; both source and output hashes remained unchanged. No subjective listening claimed.
- Claude Code 2.1.220: an isolated local registration using the real Claude MCP interface reported Connected and exit 0. No existing Claude configuration or inference session was used. This qualifies transport health, not model-directed tool invocation. CodexPro's supported session integration is read-only/handoff; the operator prohibits Codex CLI invocation for project maintenance. Actual Codex client session remains blocked.
- Before the last Piano Roll corrections, the full local suite passed 1,250 tests / one platform skip. Focused Piano Roll tests after the corrections passed 34/34, including expired request, wrong process and selection mismatch. Final full-source run: 1,254 passed / 1 platform-specific skip / 19 warnings in 95.87 s; FLBench 50/50 in 15.0 s. Ruff, both script compilations, generated docs and 14-tool actual offline stdio passed.

- Representative native unknown-outcome recovery: on a separate disposable copy, a real tempo change to 127 BPM completed but its response was deliberately discarded by the test harness. A second Python process observed the durable unknown receipt, rejected a mutation before reconciliation, independently read back 127 BPM, acknowledged the exact request and restored 126 BPM. Saved and closed the recovery copy; the original qualification file hash remained unchanged.

### Independent follow-up baseline (December 15, 2026)

[CI 49367291803](https://github.com/PracticalSwan/FLStudio-Plugin-Pro/actions/runs/49367291803) passed for `93a515f0fb65fe40da573b9cbcb3755391cdb208`. Windows recorded 1,245 passed, 10 skipped and 20 warnings in 114.35 s. Ubuntu recorded 1,233 passed, 22 skipped and 20 warnings in 85.43 s. FLBench passed 50/50 on both (14.4 s Windows, 10.2 s Ubuntu). Both jobs passed static and generated tool checks, real offline stdio, builds and fresh installed-wheel checks. The 1,254-pass result above is a separate local run.

| Baseline artifact | Independently verified SHA-256 |
| --- | --- |
| Installed MIDI controller | `2794408d2f6b3dab092872d869d7d4d6f62f918ded9c0a513ad53359c3d8a43b` |
| Installed Piano Roll script | `f0bc491c692a986e50906546ee62931077a30f82d92d1f4ada00b4153648d976` |
| Edited and reopened qualification FLP | `9fb544628465eb8cc4d62832f125f9725e73bf4f584b5d1c384f3223eae71df1` |
| Qualification WAV | `af0989fb2270e568344347a8d1670fdd32cf54ef3a798c40b2db3fefd6e11679` |

### Follow-up corrections

- **B02-R01/R02.** `fl_reconnect` verifies an unresolved tempo request by issuing a fresh `transport.status` RPC bound to the original controller/project generation and comparing the observed BPM with the recorded intent. The receipt stores the readback ID and generation. For other operations, run `flmcp recover` to inspect the receipt. After independently inspecting the original native state and confirming it is idle, the local operator can use `flmcp recover --acknowledge-inspected REQUEST_ID`. For a changed generation whose original state cannot be recovered, use `flmcp recover --abandon-changed-target REQUEST_ID` to record abandonment. Neither operator disposition verifies the original write.
- **B02-R03/R08.** An incomplete batch with known successful writes is partial. Unknown effects hold the shared mutation block and unresolved entries stop automatic rollback. The tool preserves ordered results and the journal retains their compact outcomes. A native handler error without evidence of no effect keeps an unresolved receipt. The bridge records verified pre-dispatch rejections and scheduled writes as rejected and dispatched, respectively.
- **B02-R06.** Piano Roll timing validation checks numeric bounds before conversions and checks bar/quarter consistency when meter information is present. The lease validator also rejects oversized expiry values. Operation-specific score postconditions still require qualification.

The corrective checkpoint passed local Windows Python 3.11.14 tests (1,267 passed, one platform skip, 19 warnings, 104.52 s), Ruff, both native script compilations, generated tool documentation, offline stdio, and FLBench (50/50, 17.3 s). Wheel and sdist builds passed archive scope checks (76 and 144 members). The wheel passed a fresh isolated install and the 14-tool offline stdio smoke test. Native qualification on a matched installation is pending. The baseline hashes and historical native evidence above identify the earlier installation.

## Remaining acceptance blockers

- F01–F05: native multi-instance and manual GUI race qualification, per-object identity and already-running callback cancellation. Expiring requests, legacy-queue rejection, receipt checks and pre/post selected-target checks are implemented and tested. Direct score identity remains unavailable from the documented Score API.
- F06/F08/F09: broader interrupted-operation and rollback boundary cases; authoritative custom-title, unsaved and Save As destination proof. Representative durable native recovery, typed Save and render no-clobber passed.
- F10: current FL executable integrity warning remains unresolved; preserve the owner-selected installed version.
- F12–F15: all-operation raw/typed semantic policy parity, broader resource/latency and adversarial model behavior, and verified automation recording filters. Canonical action exclusions, shared journal/memory/checkpoint protections and named credential-redaction fixtures passed.
- Representative edited-save-reopen-render, actual Claude local connection health and exact-revision CI passed for the independent audit baseline. Custom-title/unsaved/Save As destination verification, broader native recovery and multi-instance cases, model-directed local sessions, and CI on the final candidate remain required before a PASS. No Batch 03 authorization.

See [verification](VERIFICATION.md), [implementation plan](IMPLEMENTATION_PLAN.md) and [known limitations](LIMITATIONS.md).
