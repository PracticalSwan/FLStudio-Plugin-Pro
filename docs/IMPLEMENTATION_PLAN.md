# Sequential implementation plan

**Status: Batches 01–02 representative qualification accepted with documented restrictions; .4 audit corrections and restricted remote stdio preflight implemented. Batch 03 restricted representative Windows qualification and corrective acceptance passed, including the refreshed ChatGPT mutation schema, stale replay rejection, local/remote coordination and controlled interruption recovery.** Later batches require separate owner authorization. Specification: REQUIREMENTS.md; architecture: ARCHITECTURE.md; test protocol: VERIFICATION.md. This is an outcome-level roadmap, not a file-level patch plan: the upstream baseline is pinned and imported; consult BASELINE.md and current local status. Derive exact files, interfaces, commands and expected test outputs from the real source at each batch start.

## Product direction (revised 2026-12-19)

FL Studio Plugin Pro is an MCP-first, AI-platform-independent integration: a standalone MCP server for FL Studio that any compatible AI assistant, coding agent or automation application can connect to through standardized interfaces. ChatGPT stays supported through its official Secure MCP Tunnel, but the product must not depend on ChatGPT, OpenAI services or any proprietary integration mechanism. Local stdio is the primary integration method; the optional OpenAI Secure MCP Tunnel and a future standard Streamable HTTP transport are connectivity mechanisms, not product dependencies. Platform-specific adapters are optional, lightweight and reuse the same core operations; no duplicated execution engines. Client compatibility is documented with evidence classes in [COMPATIBILITY.md](COMPATIBILITY.md); do not advertise untested compatibility. Batches 05–06 (below) carry the standards, transport and multi-client qualification work; later batches are unchanged except for renumbering.

## Gate procedure (applies to every batch)
1. Verify workspace/Git state, current status and owner authorization. Confirm prerequisites and relevant version/edition/client capabilities.
2. Inspect affected implementation and tests; record exact batch scope, source files, test commands and acceptance targets in STATUS.md before code changes.
3. Establish baseline and reproduce defects or missing behavior; add meaningful failing regression/feature tests when applicable.
4. Implement the smallest coherent change, preserving earlier qualified behavior. Use test-owned projects and protect user media/settings.
5. Run new targeted tests, relevant prior regression suites and required real application/client/audio checks. Check actual outcomes, not just process exits or screenshots. Include success, failure, boundary and concurrent cases where relevant.
6. Review diffs, security/privacy, dependency changes, resource use and unresolved issues; correct material defects and rerun affected checks. Automatically run applicable lint, tests, builds and CI, update documentation and lessons, and qualify scoped local installations. Commit/push verified changes as authorized under AGENTS.md; use a clearly identified qualification branch for a blocked batch, not an unsupported release. Verify remote HEAD and CI outcomes.
7. Record a gate receipt in STATUS.md: batch ID, revision/diff, environment, commands, expected/observed outcomes, counts, artifact locations, issues, skipped checks, limitations and decision (PASS / FAIL / BLOCKED). A required skipped check is BLOCKED. No unresolved material defects. Stop and report. Owner approval is required before the next batch; passing a batch alone does not authorize publication or later work.

## Batch overview
| ID | Deliverable | Dependency |
| --- | --- | --- |
| 01 | Qualified upstream and environment | Preparation; explicit authorization |
| 02 | Reliable local stdio and shared bridge | 01 PASS + approval |
| 03 | Real ChatGPT Secure MCP Tunnel integration | 02 PASS + approval |
| 04 | Native API completeness and Piano Roll | 03 PASS + approval |
| 05 | MCP standards compliance and transport independence | 04 PASS + approval |
| 06 | Multi-client safety and interoperability qualification | 05 PASS + approval |
| 07 | Advanced project/playlist/automation operations | 06 PASS + approval |
| 08 | Plugin/sound design and sample/audio workflows | 07 PASS + approval |
| 09 | Audio intelligence, mix/master and rendering | 08 PASS + approval |
| 10 | Validated production skills and agent workflows | 09 PASS + approval |
| 11 | Reference-faithful Figma design | 10 PASS + approval |
| 12 | Desktop application and integration | 11 PASS + approval |
| 13 | Full-system qualification and distribution | 12 PASS + approval |

## Batch 01 — upstream baseline and environment
**Scope:** Prepare local source and establish trust in foundation, not add product features. Do not overwrite planning files or create nested Git repos accidentally.
- [ ] Inspect current upstream HEAD, tags, history, license, dependency manifests, actual registry, bridge, installer, FLP/audio modules, skills, docs, tests and known issues. Compare FL-MCP for demonstrable gaps. Pin exact commit and record provenance.
- [ ] Resolve how to preserve planning documents and upstream Git history in this already nonempty directory. Prefer a controlled staged import/checkout that preserves both; no destructive clone workaround. Verify Git root/remotes and user changes; fork/publication only if authorized.
- [ ] Inventory local FL Studio version/edition/API, user data and MIDI paths, plugin availability, Windows/Python/uv/Git/runtime prerequisites, bridge conflicts and active sessions. No secrets in evidence.
- [ ] Create an isolated Python environment using actual upstream supported versions. Inspect installer before executing, keep unrelated scripts and configuration untouched. Install only authorized prerequisites; verify test-owned project and safe bridge setup.
- [ ] Run upstream tests, capture failures and observed counts; perform local stdio handshake, status, simple native read/write/readback, notes, mixer, project save/reopen and render on disposable project. Identify actual FL version-specific limitations.
- [ ] Create generated capability inventory with R01–R20 mapping and support states; seed risk register and baseline latency/resource measurements. Fix only material baseline blockers within this batch; re-evaluate upstream choice if fundamental incompatibility.
**Gate:** exact source revision/license, verified workspace/Git and environment, documented test commands and output, functioning representative native and audio workflows, no unresolved material baseline issue. No claim that all advertised features are qualified.

## Batch 02 — local stdio and reliable bridge
- [ ] Preserve standard SDK lifecycle; stdout protocol purity, stderr logging, tool discovery and client schemas. Local server must function without tunnel.
- [ ] Verify shared file-RPC/MIDI design, atomic request publication, IDs, per-instance locks, response correlation, timeout/cancellation handling, startup version handshake, stale-response rejection and project identity. Use existing mechanism where adequate; no daemon unless proven necessary.
- [ ] Introduce minimal correctness/safety checks: strict types/ranges, fresh identities, protected original media, no secrets or arbitrary eval. Confirm read/mutation annotations and concise discovery.
- [ ] Test actual Codex and Claude stdio connections (or record blocked client qualification); concurrent clients, reconnect/restart, malformed inputs, rapid requests, target switches, failed operations and non-idempotent retries.
**Gate:** actual local client sessions and repeatable state changes; no cross-client collisions or false successes in the qualified workflows; prior baseline passes. **Disposition (2026-12-15):** accepted for the restricted representative scope on candidate `1.0.0+batch02.3`, with prior actual Codex Desktop evidence, final-candidate Claude/native evidence and exact-code CI. The additional Desktop adversarial retest is deferred at the owner's direction because of usage limits. See [Batch 02 qualification](BATCH02.md) for restrictions and deferred checks. This is not final release qualification.

## Batch 03 — Secure MCP Tunnel
- [x] Verify official current OpenAI tunnel-client installation, account/workspace eligibility and private personal-plugin configuration. Provision a new dedicated FL Studio Plugin Pro tunnel, separate from CodexPro Full. Use independent official connection identity, protected credentials, configuration and lifecycle. Do not reuse, alter or restart the CodexPro Full tunnel. Use official stdio forwarding; no alternate remote endpoint or public listener.
- [x] Configure only with owner-authorized credentials through protected official workflow; never echo tokens. Verify correct server identity, tool discovery and error schema through actual ChatGPT.
- [x] Test remote read/write/render or representative edits, simultaneous local/remote calls, controlled interruption of an in-flight mutation, reconnect and recovery; ensure no duplicate changes, unexpected external audio transfer or credential leakage.
- [x] Document verified setup and explicit platform/client limitations; local stdio must remain independent.
**Gate:** real ChatGPT private connection and verified DAW operations, reconnect test, local regression, protected secrets. If eligibility or credentials unavailable, mark BLOCKED rather than simulate a pass. **Disposition (2026-12-16 ICT):** restricted representative scope and corrective acceptance PASS on the tested Windows installation; Batch 04 awaits separate owner authorization; see [Batch 03 qualification](BATCH03.md). Protocol-level cancellation notifications, arbitrary native callback cancellation, broader remote tools, independent-user installations and other platforms are not qualified. No release or later batch authorized by this checkpoint.

## Batch 04 — native MIDI/Piano Roll coverage
- [ ] Inventory exact official modules/functions for installed supported versions; map native callable operations and separate callbacks/constants. Prioritize transport, project, channel/step, patterns, piano roll, mixer, playlist exposed functions, plugin, automation, UI, arrangement and device.
- [ ] Add missing justified typed operations and discoverable schemas; preserve compact tools. Readback, units, PPQ, note octave, tempo/meter, range and changing indices tests.
- [ ] Qualify every applicable operation on isolated FL projects; mark conditional/manual/unavailable with reason and alternative. Include negative and boundary cases, existing regressions and actual note/route checks.
**Gate:** complete inventory; all advertised native operations verified or transparently limited, no false claims or unresolved material defects. No assumption every GUI feature has native coverage. **Disposition (2026-12-18 ICT):** blocked partial checkpoint; [Batch 04](BATCH04.md) and [installed API inventory](BATCH04_API_INVENTORY.md). Explicit changed-target abandonment reconciled the stopped-generation receipt without replay. Matching revision 2 installed; 1/512 step boundaries, 192 PPQ / 3/4, 7/2, 7/8 conversions, channel reorder, both actual partial-insertion rollback paths and original fixture restoration passed. Targeted reads now use PID-bound deferred publication; pre-publication queue/target and post-callback readiness checks passed 16 red-to-green cases and representative two-process native read concurrency; broader GUI/concurrency completeness remains pending. Additional native read, reversible mixer/channel controls and loop-mode/pattern-navigation round trips passed. Native project binding remains unverified after same-process project transition without a callback; actual remote health reports target mismatch. Additional native mixer dB, absolute tick seek and recording-switch round trips passed on revision 2. Step Edit mode side effect was restored. Recording-options source revision 3 adds complete preflight and strict Boolean validation; revision 3 is installed and positively live-qualified (2026-12-19) with a read-only fixture reverification. Positive meter setter, loaded-plugin/device and remaining applicable operations/signatures still require qualification. No Batch 05.

## Batch 05 — MCP standards compliance and transport independence
- [ ] Audit the server against the current stable MCP specification (research 2026-12-19: revision 2026-07-28, stateless protocol with per-request `_meta`; earlier initialize-handshake revisions remain in wide use). Pin the exact target revision(s) per deployment surface and document the dual-era behavior of the pinned SDK (`mcp[cli]>=2.3,<3`).
- [ ] Verify protocol conformance points that matter for this server: version/capability behavior, tool discovery and deterministic ordering, strict input schemas (JSON Schema 2020-12), structured tool output with `outputSchema`, tool annotations (`readOnlyHint`, `destructiveHint`, `idempotentHint`), error taxonomy (protocol errors vs `isError` tool results), cancellation notifications, progress reporting, and the annotations/values actually exposed by the 14 compact and 255 flat tools.
- [ ] Keep standard local stdio as the primary transport; qualify installed-package behavior outside the source workspace for each supported client configuration format (see COMPATIBILITY.md).
- [ ] Evaluate and, if authorized, implement an optional standard Streamable HTTP transport for remote clients on the current revision's shape: single POST endpoint, no protocol-level sessions or resumability, `Origin` validation, OAuth 2.1 resource-server authentication (RFC 9728 metadata, audience-bound tokens, no token passthrough), least-privilege capability profiles identical to the existing restricted remote stdio profile. Do not implement the deprecated HTTP+SSE transport or custom protocols.
- [ ] Qualify with an independent standards-compliant harness: MCP Inspector CLI plus the official conformance scenarios for the claimed revision; real stdio initialization, tool discovery, malformed requests, unsupported protocol versions, disconnect and reconnect behavior, multiple independent client sessions. No paid AI inference for deterministic protocol checks.
- [ ] Preserve the existing Secure MCP Tunnel path and the restricted remote profile; do not remove a working transport before its replacement is qualified.
**Gate:** documented target revision(s), conformance evidence from an independent harness, stdio unaffected, optional HTTP (if authorized) authenticated and restricted by the same capability profiles, no regression in qualified local or tunnel behavior. If a standard transport cannot satisfy the safety model, document the limitation rather than inventing a custom protocol.

## Batch 06 — multi-client safety and interoperability qualification
- [ ] Research and document secure multi-client operation: session/connection isolation, per-client capability scoping, stale authorization, concurrent requests, disconnects, conflicting mutations and shared-bridge serialization across local and remote clients.
- [ ] Extend the existing shared-lock and receipt discipline to multi-client cases: two or more genuinely independent clients (e.g., Claude Code + VS Code + ChatGPT tunnel) working the same project; verify coordination, no duplicate mutations, correct receipt reconciliation and fail-closed behavior on identity changes.
- [ ] Live-qualify the client matrix rows that are practical without paid inference: real local stdio sessions from at least two different vendors' clients against a disposable project; reclassify rows in COMPATIBILITY.md from "documented but untested" to "verified" only after actual connection, discovery, invocation and independent native readback.
- [ ] Publish per-client configuration guides (exact config files, Windows-specific notes) from verified evidence; keep ChatGPT-specific instructions as one guide among several, not the product definition.
- [ ] Verify security invariants across clients: a client cannot bypass authorization by changing providers, altering request metadata, invoking a transport directly or supplying fabricated project identity; authorization remains enforced by the server and native bridge.
**Gate:** multi-client evidence on real clients with independent native readback, updated compatibility matrix with verification dates, no cross-client collisions or false successes, documented limits for clients that cannot be tested. Paid subscriptions, accounts or credentials require separate authorization.

## Batch 07 — advanced arrangement and FLP
- [ ] Audit existing parser/writer, unknown event preservation, plugin state, copy/replace semantics and versions. Test no-op and edited round trips, native reopen, sample dependencies, unsaved/live save conflicts and undo limits.
- [ ] Implement missing practical playlist clip, pattern/automation lifecycle, timeline and arrangement features using best available native/FLP method.
- [ ] Targeted GUI fallback only for gaps: identify process/window/dialog/focus and verify postcondition; test DPI, window change, modal dialogs, cancellation and concurrent user edits. No broad OS control.
- [ ] Build a complex multi-section editable arrangement and verify timing, routing, saved/reopened state, render and original fixture preservation.
**Gate:** safe structural edits and representative full arrangement; no unexplained unknown-event loss or live overwrite; clearly classified coverage.

## Batch 08 — plugins, sound design, samples and audio editing
- [ ] Discover actual instruments/effects/licenses and parameter descriptors; qualify mapping to physical units for important stock plugins; no assumed linear normalized mapping.
- [ ] Prioritize installed 3x Osc, Sytrus/FLEX/other stock synths, Sampler/FPC/Slicex, Parametric EQ 2, Limiter, Maximus and common reverb/delay. Add dedicated third-party adapters only with actual installed plugin and justified need.
- [ ] Verify synth patch creation, preset/state restoration, automation, effects chain, sidechain routing, sample import/chop/stretch/loop/fade and recording/vocal editing as supported. User participation/recording authorization where needed.
- [ ] Validate missing plugins, unsupported presets, licensed/trial states, plugin crashes, sample rates, missing assets, source preservation and audible output.
**Gate:** real rendered instruments and samples with intended changes; native state and audio evidence; conditional support accurately reported.

## Batch 09 — audio intelligence and mix/master
- [ ] Reuse existing DSP; validate peak/RMS, LUFS, true peak, dynamics, spectrum, phase/stereo, silence, beat/key confidence, section/reference comparisons against independent signals and implementations.
- [ ] Qualify actual rendering and format/stem boundaries, plugin tails and sample rates. Prefer render-first; optional capture only if verified FL source and driver, no unrelated desktop audio.
- [ ] Verify mixer gain staging, EQ response, compression/sidechain behavior, panning, reverb/delay, level-matched A/B and mastering. Avoid fixed universal loudness targets.
- [ ] Test client audio modality separately (can receive/display/play vs can perceptually analyze). Provide metrics and previews if direct listening unavailable.
**Gate:** reproducible correct analysis and verified rendered audio, before/after evidence, no misleading claims of perceptual evaluation.

## Batch 10 — music production skills
- [ ] Complete source review and licensing register per RESEARCH.md. Evaluate upstream playbooks; develop eight canonical skills with progressive references and genre variations; map each to actual supported tools.
- [ ] Run baseline vs skill-assisted tasks on controlled briefs, same environment/model where feasible. Score completion, tool errors, unsupported actions, audio/structure evidence, unnecessary calls, quality and cost. Human listening for subjective judgments.
- [ ] Qualify original projects across several genres plus editing an existing test multitrack, sample/audio and available VST tasks. Complete editable FLP, render, reopen and review.
- [ ] Revise or remove ineffective/duplicated skills. Test bounded iterative producer workflow: inspect, plan, execute, measure, evaluate, refine, deliver.
**Gate:** actual skill execution through MCP and real FL Studio; qualified audio and production artifacts; no inflated quality claims. Final genre scope reflects tested evidence.

## Batch 11 — Figma design
- [ ] Inspect exact Community reference, license, components, design tokens, dimensions, typography and states. Duplicate/adapt only when authorized; do not invent unavailable reference details.
- [ ] Design five focused screens with real backend state and error flows. Review layout, accessibility, scaling and visual consistency. Obtain owner design approval before implementation.
**Gate:** accessible reference and license, approved project-specific Figma design with documented tokens and states. If reference inaccessible, BLOCKED pending source access or owner-approved alternative.

## Batch 12 — desktop application
- [ ] Select lightweight GUI stack after testing reference fidelity, native packaging and overhead. Reuse existing project/service APIs.
- [ ] Implement overview, connections, capabilities, activity, settings; service lifecycle, actual health, selected client configuration, diagnostics, credentials handling, bounded logs and optional startup.
- [ ] Verify real desktop screenshots against approved Figma at representative sizes and display scaling; test disconnected/error/pending states, long paths, keyboard navigation, service failure, config preservation and startup/shutdown.
**Gate:** visual and functional parity with approved design, no redundant engine or unnecessary background service, qualified real connectivity and diagnostics.

## Batch 13 — full-system release qualification
- [ ] Run full applicable unit, integration, live, protocol, security and audio suites. Review material risks in VERIFICATION.md. Repeat representative production from clean starts.
- [ ] Test clean install, upgrade, bridge/server compatibility, selected client setup, uninstall/rollback and scoped cleanup; preserve unrelated user data. Qualify platform claims only on tested environments.
- [ ] Audit dependencies/license/attribution, secrets, documentation, capability status, reproducibility and release artifact contents. Establish release version only on actual evidence.
- [ ] Final review and fixes; document known upstream limitations and skipped optional checks. Get explicit release/publication authority; inspect branch/status/diff/remotes/upstream/staged set. No force-push.
**Gate:** all prior required gates passed, actual remote/local clients and end-to-end production, no unresolved critical/high or other material defects, approved design, validated installation and documentation. Publication is a separate authorized action; verify exact release artifact and destination if performed.
