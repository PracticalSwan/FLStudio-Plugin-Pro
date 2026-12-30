# Verification and acceptance protocol

Batch 01 representative qualification is recorded in [BASELINE.md](BASELINE.md). Batches 01-13 are closed (Batch 13 through commit 8c7c00d, 2026-12-27); publication remains a separately authorized action. The release-qualification candidate (1.0.0+batch12.1, commit 1306afe, 2026-12-26) passed the full offline gate set (suite, ruff, TOOLS.md, stdio 15 truthful tools, flbench 50/50 strict, wheel + clean-install stdio) and a live same-generation recovery drill plus a from-clean-start house production on disposable fixtures. Known public skips: macOS is not live-qualified; the Codex Desktop adversarial pass remains deferred. A post-Batch-13 corrective round (1.0.0+batch13.1, 2026-12-27) fixed the live ChatGPT save defect — command-line/double-click-opened projects never enter FL's recent list, so save resolution now also consults FL's process command line — and shipped the authored house velocity contour as `channel_set_step_velocity_contour` (flat catalog 268), both live-qualified by the b15 drill (suite, ruff, flbench 50/50 strict; local drill record in the maintainer's evidence). A second corrective round (1.0.0+batch13.2, 2026-12-27) hardened the Piano Roll trigger path after a live session wedged on a wrong-item Tools-menu activation ("Piano roll - limiter / transposer" form blocking every edit): stray-form detection/cleanup around the trigger, device pre-dispatch busy rejections, non-blocking `failed` receipts for window-navigation errors, and reconcile-path hints on blocking notices (see LIMITATIONS "Stray FL tool dialogs") — proven in production the same day when the same wrong-row activation recurred live and was auto-contained. The third corrective round (1.0.0+batch13.3, 2026-12-28) closed the five-auditor sweep: containment no longer closes workspace windows (class-filtered strays, three-scan poll, INFO logging), the picker/browser navigation actions joined the non-blocking `failed` class with pre-dispatch busy/argument rejections, a stray tool form now finalizes Piano-Roll receipts as non-blocking `rejected`, `fl_ping` names the local remedy for unreadable receipts, `gen_emit_chord_progression`/`gen_emit_bassline` gained fail-closed `repeats` (the recorded production gap), `mixer_apply_intent` refuses partial-evidence metering, `flmcp stop` retires stop-marked run directories, panel-start.log rotates at 2 MiB, doctor/installer no longer steer onto the upstream PyPI name, and the README gained the missing operator quickstart. The fourth corrective round (1.0.0+batch13.4/13.5, 2026-12-28) fixed the drum-read defect (zero-length step-grid notes), proved FL's native 512-step pattern-loop clamp live with guidance across all four layers, hardened the typed save (post-poll re-check), and advertised the craft guides to compact-surface clients. The fifth (1.0.0+batch13.6, 2026-12-29) fixed the meter torn-read guard (suspect flags, inserts cannot clip -> over_0dbfs), added calibrated live captures (mixer_listen vs the native Master meter, partial-window scope, endpoint preflight), re-verified playlist placement as API-blocked (2026 scripting reference), qualified the 48-bar note-split arrangement flow end to end, shipped the producer add-a-sound flow (Patch Mine index + instruments reference + Slayer graft proof), and corrected eight craft guides against sourced best practice (CI SUCCESS runs 52443228918 and 52462694571). The operator's follow-up commit 42a4606 superseded the b20 no-op save nudge (byte-identical saves stay unresolved, fail-closed) and made bar lengths meter-aware. The sixth corrective round (1.0.0+batch13.7, 2026-12-30) closed the operator-reported panel UI defect sweep: reserved scrollbar gutter (no navigation width shift, measured 1280→1264.8 px before, stable after), every dead pose-as-interactive control wired or removed (header links, Settings Run doctor POST proved live end to end, fake profile select and backend-less Check-for-updates removed), working server-side GET filters for capabilities (family+q) and activity (result+q) with escaped echo and honest no-match rows, helper/status alignment and duplicated-path fixes, and the Tunnel-credential line now renders collected DPAPI-store truth (the underlying `_credential_state` text-follows-existence defect caught fail-to-pass by the new test). The seventh corrective round (1.0.0+batch13.8, 2026-12-30) resolved the ChatGPT v5.3 connector blocker: `peak_watch` returning `tracks: []` was root-caused live to FL itself playing without a working audio output (ASIO endpoint grab failure — playhead frozen, all meters 0.0); the tool chain was proven honest end to end, the environment repaired with a clean restart and both blocked measurements re-verified live on the production arrangement (drop 33-49: 9 tracks, Master −4.4 dBFS; intro identical), and `mixer_peak_watch` now labels a completed-but-unheard window with an explicit `meter_note` instead of a bare empty result. This document defines required evidence; it does not certify untested behavior.

## Evidence and gate status
For every required capability or batch check, record revision, FL Studio version/edition/API, OS/client/bridge version, fixture identity, action/input, expected result, observed result, artifact or log location, verdict and limitations. Use PASS, FAIL, BLOCKED, NOT RUN or NOT APPLICABLE with rationale. Never count simulated or static tests as live DAW success. Verify actual output and run relevant earlier regressions. Required skipped or blocked cases prevent batch advancement. No promise of absence of every defect; gate means no known material defects within verified scope.

## Test matrix
| Area | Required positive and negative checks |
| --- | --- |
| MCP protocol | Initialize, list tools, invoke read/mutate, invalid schema, malformed response, stdio stdout integrity, cancellation, tool annotations |
| Connections | Local Codex and Claude, actual ChatGPT Secure MCP Tunnel, reconnect, simultaneous clients, startup/bridge mismatch, missing MIDI port, FL closed |
| State | Fresh instance/project/target identity, index changes, wrong project, stale response, readback, invalid units/types/ranges, partial results |
| Coordination | Concurrent writes, interrupted operation, ambiguous completion, non-idempotent duplicate prevention, unrelated user edits, no cross-project mutations |
| FLP | Copy-based edit, unknown events/opaque plugin state preserved, no-op round trip, native reopen, missing samples, wrong version, live-save conflict |
| GUI | Correct window/focus, modal dialogs, DPI, scaling, changed layout, unsupported actions, user interference, postcondition, bounded attempts |
| Audio | Known sine, impulse, silence, clipped signal, reference LUFS/true peak, phase/correlation, pulse train, known notes, resampling, render duration/tails |
| Production | Actual notes, tempo maps, PPQ, octave convention, routing/sidechain, plugin units, sound generation, sample preservation, project save/reopen/render |
| Safety | Irreversible deletion without authorization, credential request, log leaks, unauthorized recording/transfer, malicious metadata/filenames/tool output, arbitrary shell/eval rejection; legitimate routine edits proceed without prompts |
| Skills | Baseline vs skill-assisted execution, actual tool outcomes and audio, human listening where needed, bounded loops, no unsupported listening claims |
| Desktop | Actual screenshots vs approved Figma, resizing, accessibility, live statuses, errors, startup/stop, config preservation |
| Packaging | Clean install/upgrade/uninstall, bridge compatibility, dependency resolution, selected client configs, rollback, protected files, release contents |

## Audio and music quality
Use independent references for BS.1770 loudness and true peak (not just sample peak). Compare known signals using documented tolerances selected before testing. Test actual FL renders, not only synthesized buffers. Record actual export settings and file metadata. For comparison, level-match and account for arrangement/timing/phase; no universal EQ cuts or loudness targets. Subjective quality needs human listening or demonstrably supported perceptual evaluation; metrics do not prove professional quality.

Qualification set: original melodic/progressive house, tech house, trance, trap/hip-hop, ambient/cinematic, test multitrack mix, test audio/vocal edit and available third-party VST. Reuse compact original/licensed fixtures, avoiding private media. For each retain project, render, dependency report and assessment in appropriate local evidence storage; do not commit large/generated audio. Mark conditional cases according to installed environment and agreed scope. Include full production from blank project and modification of an existing test project.

## Risk register (initial hypotheses, not reproduced bugs)
| Priority | Risk | Required prevention/evidence |
| --- | --- | --- |
| P0 | Wrong project or destructive original overwrite | Verified target, safe copies, authority, protected originals and negative tests |
| P0 | RPC collision/stale response, replayed mutation | Cross-process correlation and concurrency/recovery tests |
| P0 | Credential or unreleased audio disclosure | Secret isolation, redaction, transfer and injection tests |
| P0 | FLP loss/corruption | Round-trip preservation, native reopen, crash/conflict test |
| P1 | Incorrect units, MIDI octave, PPQ, tempo | Known boundary fixtures and readback |
| P1 | GUI wrong focus or unwanted user interference | Instance/focus checks, verified postconditions |
| P1 | Driver capture limitations or unrelated audio | Render fallback, actual capture source verification |
| P1 | Plugin crash, missing license/assets | Explicit failure states, bounded reconciliation, compatibility reporting |
| P1 | Fabricated success or listening | State/audio evidence and modality disclosure |
| P1 | Misleading LUFS/true peak or overprocessing | Independent metering and A/B evaluation |
| P1 | Installer overwrites user settings | Scoped diff, clean install/upgrade/rollback checks |
| P2 | Excessive latency, context, logging, storage | Baseline measurements, bounded logs and optional heavy dependencies |

Set priority based on demonstrated impact and evidence. Repair all material confirmed problems before passing a gate; document unavoidable upstream limits and non-material issues without misrepresenting support.

## Receipt template (copy into STATUS.md at each gate)
- Batch and authorization:
- Revision/branch, working tree/diff:
- Environment and versions:
- Tests run (exact command or client action; expected/observed; counts):
- Actual FL Studio and audio evidence:
- Security, regressions, performance and review:
- Required checks skipped/failed:
- Known limits and residual risks:
- Documentation updated:
- Gate verdict and next action (await approval):
