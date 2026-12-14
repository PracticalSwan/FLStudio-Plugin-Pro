# Batch 02 corrective qualification

**Status: incomplete — offline corrective checkpoint and partial live protocol 3 verification; not a supported release.**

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
| B02-06 / F04–05 | Piano Roll response validates nonce, action counts, note counts, timing values and error structure; companion script emits completed-action count. Authoritative score identity, delayed and queued requests, partial native edits and independent mutation verification remain open. |
| B02-07 / F01–03 | Prior timeout no-replay guidance retained; durable reconciliation incomplete. |
| B02-08 / F01–02 | Observed conflicting Windows main windows or mismatched PID block dispatch; native multi-instance/restart testing and macOS coverage remain open. |
| B02-09 / F13 | Flat journal outcome recording occurs inside workflow exclusion; stale persistence across independent journal instances and other stores remains unresolved. |
| B02-10 / F09 | Mixed lock versions remain unsupported; migration and rollback boundaries not newly qualified. |
| B02-11 / F06 | Pending/unknown/partial receipts have explicit journal state and block automatic rollback; nested pending batch results are recognized. Full durable reconciliation remains open. |
| B02-12 / F02–14 | Existing bounded workflow lock retained; cancellation and performance matrix incomplete. |
| B02-13 / F07 | Prior render protection and native unchanged-copy evidence retained; expanded render race/format matrix incomplete. |
| B02-14 / F11 | Live harness uses common incomplete-status classification, including nested batches; additional operation-specific native postconditions remain required. |
| B02-15 / F15 | Canonical action restrictions and receipt regressions are application-level evidence only; adversarial privacy/injection and actual model behavior qualification remain open. |
| B02-16 / F16–17 | Qualification CI uses two-digit batch branch filter; runtime locks ignored; generated tools synchronized. Separate build identity, updated installation and exact-revision CI still need verification. |

The corrected controller and Piano Roll script must be installed together with a matching server. The existing installation remains at the prior verified checkpoint; no new DAW launch, audio recording, original-project modification or real Codex/Claude session is claimed.

### Corrective checkpoint verification

Windows Python 3.11.14: full regression 1,225 passed / 1 skipped / 19 warnings in 110.61 s. FLBench 50/50 in 17.8 s; Ruff, both script compilations, tool documentation and actual offline stdio (14 tools) passed. Wheel and sdist built; fresh offline wheel installation and stdio passed. Archive member checks passed for the listed private paths and runtime artifacts (76 wheel members, 142 sdist members). The observed dependency warnings concern deprecated audioread modules and short librosa input windows; they were not suppressed. Prior qualification evidence remains distinct. No new native installation or live client test was performed.

## Remaining acceptance blockers

- F01–F05: multiple-instance handling, explicit per-object identity, native Piano Roll score identity, unsafe queued legacy edits, strict Piano Roll receipts, delayed execution reconciliation and cancellation. The documented Piano Roll Score API does not expose project/channel/pattern identity.
- F06/F08/F09: complete outcome reconciliation, Save As destination proof and all rollback/overwrite boundaries; verify live behavior.
- F10: current FL executable integrity warning remains unresolved; preserve the owner-selected installed version.
- F12–F15: raw/typed policy parity and tool-disable bypass prevention, shared journal/memory/checkpoint concurrency, resource/latency qualification and adversarial metadata/credential boundary fixtures.
- Fresh edited-save-reopen-render proof (including custom-title/unsaved/Save As paths), broader live concurrent and recovery cases, actual Codex and Claude local sessions, and exact-revision CI remain required before a PASS. The two-process live SDK smoke is not qualification of either AI client. No Batch 03 authorization.

See [verification](VERIFICATION.md), [implementation plan](IMPLEMENTATION_PLAN.md) and [known limitations](LIMITATIONS.md).
