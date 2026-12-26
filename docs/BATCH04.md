# Batch 04 — native API qualification checkpoint

**Disposition: PASS with documented limitations (closed 2026-12-19; the original checkpoint header read BLOCKED and was superseded the same day by the closing session at the end of this document).** The owner authorized Batch 04 from the final Batch 03 revision a7a6b8ada6844bc54ea4b45f5a6134f7e7cc8501. No Batch 05 work, release or main merge.

## Installed API and scope

- FL Studio Producer Edition 26.2.1 build 5875, API 45, embedded Python 3.12.1; controller/score script build 1.0.0+batch02.4, protocol 3.
- [Installed API inventory](BATCH04_API_INVENTORY.md): 452 callable symbols, 166 symbols with current repository static handler references, 166 handler rows, 556 integer constants, documented controller callbacks and the separate factory Piano Roll reference. Static presence is not behavioral qualification. Function-name comparison covers the 11 official MIDI module tables; signature, constant and per-operation qualification remain incomplete.
- Added two local Playlist selection tools, exposed through the existing compact Playlist router and mix preset. Flat catalog 255, compact 14, restricted remote 4 (at Batch 04; current surface 15 tools / 267 capabilities). No native script or remote profile change.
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
| Note-field schema, timing aliases, replacement staging and tick reconstruction | PASS, automated simulated bridge/native tests; positive native cases verified below |
| Actual explicit Piano Roll read | Initial attempt timed out without a matching receipt and made no note mutation. Subsequent trigger correction: three consecutive actual stdio reads, matching request IDs, verified selected target, identical 16-note score and empty queue. |
| Existing approved ChatGPT profile | PASS, actual health/transport read, matching generation/build, 126 BPM idle; no remote writes or runtime restart |
| Affected regression | PASS, 268 tests; Ruff, generated-tool-doc check and real offline stdio smoke passed |

The selection work used the existing disposable in-memory qualification project, not an original project or a new generation. It remains unsaved; no save, project reload, new target authorization or change of credential was performed. Original saved fixtures are protected.

## Callback correction and native continuation

On the same approved FL generation, the host observed a correct Tools menu at both virtual and physical DPI coordinates. The merged sorted menu selected ComposeWithLLM after five Up presses. A separately inspected navigation/activation sequence produced a fresh score receipt. The trigger now separates navigation from activation, allows 250 ms for selection to settle, checks message-post success and revalidates the bound form, process and exact popup before publication and Enter. Existing unrelated menus/dialogs are not dismissed. Three actual subsequent stdio reads passed without a diagnostic patch. This qualifies the correction on the tested host; the precise cause of the original asynchronous failure and all possible GUI races are not proven.

Strict note matching, edit filters, positive duration, target indices, chord/arpeggio pitch and count bounds reject malformed values before staging. The routing tool accepts an optional exact channel name guard; raw/batch and typed routes reject coercive indices. No installed native script or remote profile changes were needed.

| Native test | Observed result |
| --- | --- |
| Isolated new pattern 2 | Empty initial score; pitches 0, 60 and 127, off-grid starts 1/97/192 ticks, lengths 1/23/96; velocity, pan, color, mute and slide verified |
| Filtered edit and replacement | MIDI 60 duration 48 ticks, velocity .5, slide false; unrelated notes unchanged; replacement MIDI 64 at tick 1, length 95 |
| MIDI exchange | Export independently parsed at 96 PPQ, 4/4; 480 PPQ, 7/8 source mapped by bar into 96 PPQ, 4/4 target (start 384, length 192, pitch 67, color 5) |
| Note transforms | Chord/arpeggio exact entry, quantize, +12-semitone transpose, duplication at +384 ticks, bounded humanize, targeted delete and clear |
| Piano Roll timeline | Set 1–385 and collapse to 0; native getter verified in same callback |
| Channel step grid | Four hits, repeat 7, velocity 75, grid bit set/clear; independent readback and cleared score |
| Routing | Insert 1→2→1, independent channel/track readback; observed-name guard succeeds |
| Invalid input | Ten additional actual stdio malformed note/filter/route/meter calls rejected before dispatch; queue and recovery receipt unchanged |
| Additional native reads | 18 structured responses across channel, mixer, Playlist, transport, project and arrangement; arrangement.current is a placeholder, marker positions/track height not exposed by these responses |
| Regression | 323 affected tests passed; 101-test follow-up including server discovery, compact and restricted remote profiles, and portable fixture isolation passed; counts overlap |
| Final state | Original pattern 1 notes identical, selection restored, channel 0 routed to insert 1, 126 BPM idle; queue empty, receipt acknowledged, original generation retained |
| Protection | Four saved artifacts, two installed scripts and FL executable SHA-256 unchanged; both tunnel processes unchanged; actual ChatGPT health/status online, matching build and target |

The new pattern slot remains in memory as empty default-named Pattern 2: FL does not provide native pattern deletion. Step metadata and undo history may remain, so this is not a claim of byte-identical in-memory project restoration. The disposable project was not saved, reloaded or replaced. The original saved fixtures remain unchanged. Target selection is verified; the score script cannot independently authenticate pattern/channel identity. MIDI octave convention: FL labels MIDI 60 C5 (standard MIDI pitch number is unchanged); +12 was verified. Native project meter/PPQ were not changed.

## Independent audit corrective checkpoint

A01–A08 have corrective repository implementation and regression coverage; A09 remains partially classified. The installed controller and score script were deliberately not changed. Controller protocol 3 retains its build identifier and reports native validation revision 1 in the corrected source; the separate score mutation protocol is now 2. The new host refuses affected native writes against the older installed scripts. These are source corrections, not a claim of corrected native execution.

- Strict host and native step types, binary step arrays, target and length bounds, PPQ-dependent shift limits, selection/routing readback, duplicate-name rejection and group-relative mixer link translation.
- Exact note matching defaults to native ticks, with optional duration/color, explicit tolerance and explicit multiple-match permission. Bound matching work and validate converted timing before editing. Compare full note-content multisets, including optional group/repeat properties, before claiming success; rollback only where restoration can be verified. Ambiguous outcomes remain unresolved.
- Validate transforms and generated notes, and route clear-plus-add replacement through preflight and rollback-capable import. Reject misleading zero-duration receipts, require insertion counts, and remove automatic global Undo advice.
- Reject unavailable Quick Quantize rather than claim verified note changes without readback. Use score quantize instead. Arrangement identity is explicitly unknown rather than a fabricated index.
- Earlier host regression: 18 tests red-to-green; 64 malformed actual stdio requests rejected without queue/receipt changes. Corrective source regression covers sorted insertion failure, overlap/ambiguity, exact ticks, synthetic alternate PPQ/meter, transform and native readback failures.
- Actual existing-generation stdio: six guarded old-script writes refused, queue and acknowledged receipt unchanged; ten additional read responses, including explicit no-plugin errors. Typed arrangement identity unavailable. All seven protected hashes unchanged; four process identities retained; actual restricted ChatGPT health/status matched and remained idle at 126 BPM. No saved project, installed script, credential or tunnel mutation.

## Authorized corrected-script installation and native requalification (2026-12-16 ICT)

The owner authorized matching-script installation and reload. Both files were installed with verified local recovery copies. FL Studio's in-place Script output reload preserved the existing process and unsaved disposable project, but necessarily created a new controller identity. Controller validation revision 1 was observed; score mutation protocol 2 produced correlated receipts. The actual restricted ChatGPT connector remained online and refused access to the new generation until separately approved. No remote target authorization, credential or tunnel configuration was changed.

| Native test | Observed result |
| --- | --- |
| Original score after reload | Independent stdio read, exact 16-note array match |
| Exact matches and explicit disambiguation | Same-pitch starts at ticks 1 and 5, duration/color filtering, exact deletion and explicit multiple-match deletion passed; adjacent note retained |
| Score replacement and clearing | Replacement verified, empty test pattern read independently, original score unchanged |
| Dynamic step length and fill | 16 to 32 steps, periodic fill, bit 31, clear and restore 16 steps verified |
| Step parameters and grid | Repeat 7, velocity 75, grid bit on/off, four invalid native step/index cases rejected |
| Routing | Name-guarded route 1 to 2 and mixer-link return to 1 verified |
| Selection | Playlist ticks 1 to 385, clear, overflow rejection; Piano Roll selection and clear verified |
| Score transforms | Chord, arpeggio, quantize, transpose, duplicate and humanize verified |
| Explicit pre-edit refusal | Ambiguous edit/delete, overflowing replacement, sub-tick duration, sub-tick quantize and excessive tolerance: six correlated rejections, zero completed/applied actions, unchanged independent score reads |

A preflight failure in the score script formerly produced an uncertain mutation receipt. Dedicated pre-edit validation exceptions now mark only a first-action rejection; the host rejects a contradictory or non-Boolean rejection flag. Setter failure after mutation stays unknown; a later preflight failure after a completed action stays partial. Four initially failing regression cases were corrected; post-dispatch and receipt-consistency cases passed. The authorized score-only update was verified in FL without reloading the controller a second time.

The original 16 notes, selection, route, tempo and idle state were restored, and the test pattern is empty. Pattern length 16, step metadata and undo history can differ from the earlier empty slot; no byte-identical project restoration is asserted. Native rollback after an actual partial insertion failure remains unqualified; rollback and post-dispatch failures are exercised in simulated regression tests. Live pre-edit preservation is not rollback evidence.

The [inventory](BATCH04_API_INVENTORY.md) compares the 11 official function-name tables with the 14 installed modules: 368 documented names, 366 shared, two manual-only, 86 installed-only relative to those tables. This is not an exhaustive signature, constant, callback or behavior audit.

## Pattern-length host correction and additional native reads (2026-12-17 ICT)

The installed scripts and controller generation were retained. An initial local cold ping failed while remote health reported online; a bounded MIDI wake produced a fresh heartbeat and three subsequent cold pings succeeded. No reproducible persistent failure or reason to change the wake timeout was established.

- Eight actual local stdio calls: project snapshot, two mixer peak queries, focused window, pattern lookup and three plugin parameter/preset queries. The sampler has no plugin target; the latter three returned explicit errors. Project metadata, command recovery receipt and score queue were unchanged.
- The pattern-length typed schema previously coerced Boolean/string/floating-point indices and step counts. Shared raw/batch validation omitted length argument validation. Strict positive integer targets/steps, positive finite numeric bar/beat lengths and exactly one unit now apply before dispatch.
- The native handler previously returned success even when its observed length differed. The host now checks returned pattern index, converted requested steps and actual step length before acknowledging single or batch execution. Missing, Boolean or mismatched readback is unresolved, not success. The additional checks do not establish an independent native timebase for every meter.
- Actual stdio: 39 malformed typed/raw/batch requests refused with unchanged command, receipt and queue bytes. On the existing empty pattern 2, eight beats, one bar and explicit steps produced lengths 32, 16, 32, 16. Independent grid and score reads verified the empty test pattern and unchanged original 16-note score, route and final selection. No project save, reopen, controller reload or generation change.
- The official [Channel Rack manual](https://www.image-line.com/fl-studio-learning/fl-studio-online-manual/html/channelrack.htm) describes an explicit 512-step limit. Native upper-bound and alternate-meter conversion checks still require dedicated qualification. The host numerical range is not a claim that FL accepts every value within it.

## Alternate native fixture and targeting corrections (2026-12-17 ICT)

The owner authorized Save As and isolated sequential project lifecycles. A new saved checkpoint preserves the original disposable project. A separate fresh template and a generated three-channel, two-pattern fixture were opened in the existing FL Studio process. Native controller and Piano Roll readback independently confirmed 192 PPQ, 3/4, 576 ticks/bar. The installed controller and score script were not replaced by a second FL instance.

**Critical lifecycle discrepancy:** opening different saved and new projects changed actual project contents, title, channel count and tempo, but API 45 did not deliver the expected project-load callback. Its controller/project generation stayed unchanged. A matching generation is not sufficient proof of identity. The corrected restricted host requires an explicitly verified native project-binding capability before project-bound dispatch; the dedicated launcher refuses new target approval without it. The current controller does not provide that capability. Existing remote runtime remains online but its old approved target does not match; no credentials or tunnel configuration changed. Synthetic verified-binding regression retains the restricted tempo contract, but does not qualify actual native binding.

**Score targeting:** the previous generic Piano Roll window opening returned channel 0's notes while channel 1 was selected. Use the documented channel-specific event ID with ui.openEventEditor, validate indices before selecting, and refuse legacy target responses. Repeated activation toggles the editor closed on the observed FL build. The Windows host checks process-bound visibility and restores it only after the targeted event editor call, before publishing the score request. This improves explicit target selection; the Score API still lacks independent channel/pattern identity. The corrected controller was installed and reloaded with a verified recovery copy, without restarting FL Studio.

| Actual alternate fixture check | Observed result |
| --- | --- |
| Native timebase and meter | 192 PPQ, 3/4, 576 ticks/bar; native note duration 144 ticks for a quarter bar |
| Multiple channel/pattern reads | Distinct MIDI 60, 61, 62 on three channels, including two duplicate names; MIDI 70 at tick 288 in pattern 2 |
| Event editor window toggles | Eight diagnostic read-only transitions passed after restoring visibility |
| Routing | Duplicate-name guard refused; unique route 3 to 4 and mixer-link return to 3 independently verified |
| Exact tick writes | Channel 1/pattern 2: ticks 1 and 5, exact deletion of tick 1, duplication to tick 581, clear; separate channel/pattern content preserved |
| Final independent note preservation | Channel 2/pattern 1 final automated read timed out; visually confirmed script-menu activation independently returned MIDI 62 at tick 0, length 144 |
| Remaining callback issue | Intermittent no-receipt reads even with visible targeted editor; do not replay uncertain writes |
| Rollback fault injection | Preflight callback timed out; no test-only script installed and no native fault injected |
| Alternate pattern length mutation | FL reported busy during requested two-bar edit; receipt unknown, observed pattern lengths still 12 steps; no retry or automatic acknowledgement |

The host pattern-length corrections from the previous checkpoint remain in scope. Seven new targeted open/visibility regression cases failed before correction and passed after; the expanded affected suite passed 461 tests. The new unverified-binding regression failed before the remote restriction and passed afterward; the remote protocol/profile/launcher suite passed 136 tests, plus a separate remote health/refusal regression. These suites overlap. Native fixture evidence does not establish every GUI race, automatic callback reliability, actual channel reorder or all alternate denominators.

## Recovery and offline continuation (2026-12-17 ICT)

Exact CI run [49888964906](https://github.com/PracticalSwan/FLStudio-Plugin-Pro/actions/runs/49888964906) passed at revision `b591ca41298a84624db6c0d7bf0eb4aae59d9d98`: Windows 1,539 passed / 10 skipped; Ubuntu 1,521 passed / 28 skipped; FLBench 50/50, static checks, actual offline stdio, builds and platform-specific installed-wheel checks passed on both. This does not qualify the outstanding native cases.

Fresh native inspection found the original unresolved pattern-length receipt, matching reported controller generation, 192 PPQ / 3/4, both patterns still 12 steps, idle transport, no detected FL dialogs and an empty score queue. No acknowledgement or replay was performed. A separate recovery defect was reproduced: ordinary operator disposition checked only controller responsiveness rather than idle transport. The host now requires fresh generation-bound transport readback, explicit Boolean false for playback and recording, and a complete successful result. Twelve new cases failed before correction and passed afterward; 314 affected tests and 15 final focused tests passed, as did lint, generated documentation and real offline stdio. No native script changes or live recovery disposition were made. The actual restricted remote health check remained online with a target mismatch.

## Stopped-target continuation and pattern-length preflight (2026-12-17 ICT)

Exact CI [49907946379](https://github.com/PracticalSwan/FLStudio-Plugin-Pro/actions/runs/49907946379) passed at `e16296ae03670d742318ec2fc4e4706d0f56cd77` (Windows 1,551 passed / 10 skipped; Ubuntu 1,533 passed / 28 skipped; FLBench 50/50, builds and installed-wheel checks on both). The owner subsequently authorized inspected acknowledgement of the unresolved pattern-length request. The original FL process had exited before fresh inspection: no main window or process, stopped heartbeat, bridge unavailable. The original generation cannot provide fresh idle proof. No acknowledgement, abandonment, restart or replay was performed. Both saved FLP digests match the previous checkpoint; independent parser inspection verifies the original 96 PPQ/126 BPM fixture contains 16 notes and the alternate 192 PPQ fixture contains four notes across three channels. This is disk verification, not a live restoration. The score queue is empty; installed scripts retain their original hashes. Actual remote health refused while the bridge was unavailable; no target approval or tunnel restart.

The previous native setter accepted coercive indices, out-of-range lengths and a guessed 4/4 timebase when the native values were unavailable. The host also permitted excessive step/beat values and did not require the new native preflight revision. Source correction: revision 2 requires exact positive integer pattern indices, one unit, a valid native PPQ/PPB read, conversion to 1–512 steps, and an affirmative native `safeToEdit()` check. Existing guarded operations accept known revisions 1 or 2; pattern-length requests require revision 2. Setter exceptions remain unknown. The limit and predicate follow the [Channel Rack manual](https://www.image-line.com/fl-studio-learning/fl-studio-online-manual/html/channelrack.htm) and [MIDI scripting manual](https://www.image-line.com/fl-studio-learning/fl-studio-online-manual/html/midi_scripting.htm), not universal native qualification. Eighteen cases failed before correction and subsequently passed; 57 focused and 569 affected tests passed, plus lint, compilation, generated docs and real offline stdio. The installed revision 1 controller remains untouched; source revision 2 awaits installation and native verification.

## Authorized changed-target recovery and expanded native qualification (2026-12-18 ICT)

Exact predecessor CI [50103700285](https://github.com/PracticalSwan/FLStudio-Plugin-Pro/actions/runs/50103700285) passed at `481026b61a68237494494e58f8d0ab17af69c214`: Windows 1,571 passed / 10 skipped, Ubuntu 1,553 passed / 28 skipped; FLBench 50/50 and package checks on both. The owner explicitly authorized changed-target abandonment. A fresh idle disposable copy, different controller generation and correlated transport readback established the required disposition; the historical abandoned receipt was retained before subsequent operations. No original mutation replay. A graceful restart installed revision 2 with a verified recovery copy of revision 1. The production score script remained unchanged.

| Actual native case | Result |
| --- | --- |
| Revision 2 pattern length, 192 PPQ / 3/4 | 16, 512, 1, 12 steps read back; protected patterns retained; excessive and sub-step requests refused |
| 192 PPQ / 7/2 and 7/8 | Native PPB 2,688 and 672, respectively; 56 and 14 steps/bar; all three length units exercised; 7/8 also passed 1 and 512 steps, off-grid note at tick 1 with length 23 |
| Channel index reorder | Actual Channel Rack reorder and inverse on three channels, including duplicate names; independent targeted note and route reads confirmed both index orders |
| Fault-injected partial insertion | Test-only copy of production score script injected a failure immediately after the first actual native addNote; both replacement and append restored the original complete two-note multiset; independent read confirmed other protected score contents and routes; exact temporary installed script removed |
| Reversible native controls | 15 operations independently read back and restored: pattern color; channel name/color/volume/pan/pitch/mute; mixer name/color/pan/mute/stereo separation; Playlist name/color/mute |
| Targeted Piano Roll read | Two new failing regressions reproduced missing PID binding and premature publication; fixed using the existing bound trigger and fresh ready-state identity/selection checks. 100 focused tests passed; ten actual successive 7/8 reads and two restored 4/4 reads succeeded. Other callback race causes and concurrent user changes remain conditional. |
| Original project restoration | Byte-identical working copy loaded after controlled restart; native 96 PPQ/384 PPB, 4/4, 126 BPM, channel 0 route 1, original 16 exact notes in pattern 1 and empty pattern 2 independently verified. Final selected channel 0/pattern 1, idle, queue empty. Both disk digests unchanged; selection changed the in-memory dirty flag. |
| Project identity | Same-process transition from saved 192 PPQ / 7/8 to a new 96 PPQ / 4/4 project retained generation and emitted no load callback. A GUI Open selection instead selected New; the saved test fixture remained intact, then the original working copy was restored by restart. No reliable native binding established. |
| Actual restricted connector | Health online, matching build, target mismatch on restored generation; no remote write, new target approval, credential mutation or tunnel restart |

The first alternate-denominator fixture used raw FLP event 18 value 8, which FL interpreted as eight sixteenth-note steps per beat (7/2), not 7/8. Value 2 produced actual 7/8; the wrong-named fixture remains separate negative/positive encoding evidence. The live denominator **setter** remains unqualified; loaded native meter verification is not proof of setter behavior. Native score identity remains unauthenticated even when selected target and note contents match. The controlled fault proves the tested rollback paths, not every native exception. Earlier historical pending statements describe their respective checkpoints.

## Callback race and additional native operations (2026-12-18 ICT)

Verified predecessor CI [50149987128](https://github.com/PracticalSwan/FLStudio-Plugin-Pro/actions/runs/50149987128) at 7b94e25a1920873d77b5a44ba8ad8d5d3b64406f: Windows 1,573 passed / 10 skipped; Ubuntu 1,555 passed / 28 skipped, FLBench 50/50 and package checks on both.

- Reproduced ten pre-publication races (read and clear, channel/pattern/generation/loading/other queue changes) and six post-callback false-success cases (loading, mismatched PID and Boolean selection). The host now brackets target selection readback with fresh ready-state controller/PID checks immediately before publication and after callback, and refuses an intervening queued request. All 16 red-to-green; 116 affected tests passed.
- Actual sequential Piano Roll reads 1/2/1 and five reads through two separate local MCP subprocesses (two concurrent pairs plus final selection restoration) returned exact expected 16-note/empty scores. The queue remained empty and receipts resolved. A separate native write round trip inserted MIDI note 72 at tick 7 with duration 19 into the empty second pattern, independently read back the exact note, deleted it by exact match, and independently verified both the empty second pattern and all 16 original notes in the first pattern. This tests coordinated local clients and a reversible write, not arbitrary concurrent GUI actions or independently authenticated score identity.
- Actual mixer checkpoint and color conversion, selected-channel read, snap read and swing read returned verified values. Native next/previous pattern and song/pattern/song loop-mode round trips passed independent readback. Five more reversible controls passed on the restored disposable working copy: swing 0 to 0.25 to 0; unused insert EQ gain 0.5 to 0.6 to 0.5; effect-slot bypass and restore; master send 0.8 to 0.5 to 0.8; route disable and enable. Complete unused-insert checkpoint matched after restoration. Saved original and working-copy bytes were not overwritten.
- Fresh installed census: 14 modules, 452 callables. Relevant project getters return title, author or genre; program title is a caption; the recording filename is not the project filename. No authoritative project identifier or separate native MIDI numerator/denominator getters were found. Existing live controller reported 209 MIDI wakes, zero idle callbacks and no project-load callback. This observation and the prior same-process transition demonstrate that generation equality is insufficient. The official MIDI API documents the load callback and the meter setters; the separate Piano Roll API provides read-only meter numerator/denominator, but no channel/pattern identity. Equal ticks-per-bar can describe multiple signatures. The existing time-signature setter deliberately reports uncertain dispatch; positive setter qualification needs a reliable independent pair readback/recovery workflow on a disposable target. No new unresolved receipt was intentionally created and no remote access was reapproved.

## Recording-options preflight and additional native controls (2026-12-18 ICT)

Exact predecessor CI [50164366860](https://github.com/PracticalSwan/FLStudio-Plugin-Pro/actions/runs/50164366860) passed at `79a76b66222a47f08dbaf39c75cc6c305755f126`: Windows 1,589 passed / 10 skipped; Ubuntu 1,571 passed / 28 skipped; FLBench 50/50 on both.

On the installed revision 2 controller, independent native readback verified mixer -6 dB and +3 dB changes and complete restoration of the unused insert checkpoint, absolute tick seeks at 96, 192 and 0, metronome and countdown toggles, a combined two-option update, and Step Edit on/off. The seek harness initially stopped on a valid reconciled receipt; fresh readback established its state before continuing without replay. Step Edit also changed Song mode to Pattern mode; subsequent independent transport readback and a correlated inverse restored Song mode and all five recording switches. No protected FLP was saved. Other units, plugin/device controls, passthrough and recording cases are not established.

The previous recording-options handler could apply an earlier toggle before discovering a later unavailable getter or command; permissive Boolean coercion was accepted by multiple interfaces. Source revision 3 validates exact Boolean inputs (null only for optional settings), rejects unknown fields, validates the complete native command plan before the first toggle, and treats unexpected getter values as unavailable. Setter exceptions after dispatch remain unknown, not automatically retried. Returned states are intended settings; independently read back actual switches. Overdub has no native getter. The host rejects recording-options writes against older controllers; the actual revision 2 refusal left the receipt and options unchanged. Thirteen regression cases failed before correction and passed afterward. Seven revision-gate cases and five additional native-handler cases cover invalid getter values and post-dispatch uncertainty. Full local suite: 1,623 passed / one skipped / 19 warnings. Revision 3 was subsequently installed over revision 2 with a verified recovery copy and positively live-qualified on 2026-12-19 (see the checkpoint section below); no change to remote project binding.

## Revision 3 installation, positive qualification and fixture reverification (2026-12-19 ICT)

The revision 3 recording-options controller was installed over revision 2 in the retained FL Studio process (PID 25356) with a verified revision 2 recovery copy. The installed controller bytes match the qualified source SHA-256 `45493f0051a5dcf0101bfd103c8324ae213f50f51295d2dcf428909758760d32`; the heartbeat reports native validation revision 3 under the new controller identity `25356:1797615751067414300:427657156000000`. The protected production Piano Roll script remained unchanged.

| Actual revision 3 case | Result |
| --- | --- |
| Combined recording options | Metronome and countdown set true together; independent readback observed both true; the other three switches false |
| Idempotent repeat | The identical second request reported `changed: []` with an acknowledged receipt |
| Restoration | Both options returned to false; all five switches independently false |
| Receipt reconciliation | Final receipt `1797615769551057100` acknowledged (`transport.setRecordingOptions`) |
| Fixture reverification | Read-only harness under revision 3: 96 PPQ/384 PPB, 4/4, 126 BPM, song mode, stopped at position zero, one channel routed to insert 1, two patterns, pattern 1 exact historical 16-note score (score-script read matches the retained readback), pattern 2 empty, five switches false, selection restored to channel 0/pattern 1, identity and revision 3 confirmed before and after |

The historical abandoned receipt `1797449896544409300` and the previous acknowledged receipts remain unchanged. Evidence: `evidence/batch04/native-rev3-install-20261219.json`, `native-rev3-options-20261219.jsonl`, `native-rev3-continuation-20261219.py` and `native-rev3-continuation-20261219.json`. Remote project binding is unchanged and remains restricted.

## Reversible controls, meter setter, plugin fixtures and identity A/B (2026-12-19 ICT)

On the retained revision 3 fixture (PID 25356 first, then a controlled restart), four qualification harnesses and a restart orchestration passed under the installed revision 3 controller:

| Actual native case | Result |
| --- | --- |
| Transport start/stop | Playback flip with fresh `isPlaying` RPC readbacks; position restored to tick 0 via the qualified seek |
| Tap tempo | Four spaced pulses moved 126→137.0 BPM; restored exactly 126. Rapid unspaced taps had no observed effect |
| Jog | Acknowledged receipts, but bounded: the press moved to the empty one-bar song region end (383 ticks) and clamped there; the typed "16th-note steps" description did not match observed behavior |
| Mixer solo/arm/select | Solo and arm round trips with independent `isTrackSolo`/`isTrackArmed` readback; recording switches stayed false and transport stayed stopped. Select returned the echoed selection; no independent active-track getter exists in the API 45 mapping |
| Channel solo/triggerNote | Trigger + velocity-0 note-off acknowledged with no persistent project change. Solo is bounded: `isChannelSolo` reports true on this single-channel fixture before and after both requests and after a pristine reload, so a state change is not establishable here |
| Positive meter setter | 4/4→3/4→4/4 with the safe recovery workflow: uncertain dispatch receipt reconciled by inspected operator disposition (fresh idle transport), fresh quarters-per-bar/PPB reads, then independent score-script pair readback ([3,4], [4,4]); the 16-note multiset unchanged |
| Loaded-plugin fixture | Fruity Delay 3 loaded from the install-side factory preset (the first run crashed before recording and had already occupied slot 0; the recorded load appended a second instance to slot 1 — the silent double-apply is disclosed, and both instances' parameter APIs were qualified); positive `isValid/name/paramCount/params/getParam/findParam/presetCount/setParam/setParamValue` (60% verified true, out-of-range 120% honestly unchanged) and preset navigation (parameter snapshots changed; exact preset indexing unreadable). No unload action exists, so the fixture was restored by the controlled reload |
| Port −1 A/B | Graceful close without saving (posted WM_CLOSE + N accelerator on the TMsgForm Confirm), registry Port −1→0, relaunch, 100 s observation: zero OnIdle callbacks. The Port −1 hypothesis is falsified as the cause of missing idle callbacks. Port reverted with verified readback |
| Fixture reload and reverification | Pristine fixture reloaded (fresh PID 72492, new controller identity, revision 3): 16-note score exact, empty pattern 2, route 1, switches false, selection 0/1, FX slots empty |

Findings recorded: the typed `mixer_load_effect` resolver staged cross-drive presets into the user temp folder (never on FL's drive) and recorded a blocking unknown receipt for a zero-action refusal; fixed in source with a same-name factory retry on FL's drive, FL-drive staging, and regression tests. The historical abandoned receipt remains untouched. The pending/conditional prefix count is now 2 (`playlist.refresh`, `plugins.fpcPads` — both fixture-blocked); the closing session below supersedes this count.

## Identity investigation closed and remaining rows qualified (2026-12-19 ICT, operator present)

The identity investigation closed with human-driven evidence. With the operator present, a deliberate **File → New** was performed in FL Studio's menu while a read-only observer polled identity, metadata, load status and callback counters every 2 seconds (`identity-transition-baseline-20261219.json`, `native-identity-operator-transition-20261219.jsonl`): the project fully changed (adversarial title cleared, channels 1→5, patterns 2→0) while the controller identity/generation stayed unchanged, `last_project_load` stayed `null`, and idle calls stayed zero. This is the third same-process transition without any identity change or callback, now performed by a human via the menu, and the official manual documents no project filename/path/generation identifier for controller scripts (only title/author/genre/changed-flag; `OnIdle` is documented only as "called from time to time"). **Conclusion: the installed API cannot provide reliable same-process project identity; the documented fail-closed binding gate is the designed alternative and stays in force. (Superseded 2026-12-26 for the default `full` profile by operator decision: no binding ceremony; the gate remains in force for the `read`/`tempo` opt-ins.)**

With the operator present, the remaining applicable pending rows were qualified on the restored fixture through four harnesses (`native-remaining-rows-a/b/b2-20261219`, `native-visual-batch-20261219`, `native-adversarial-gui-20261219`):

| Actual native case | Result |
| --- | --- |
| `mixer.setSlot` | Enable/disable and mix round trips with fresh slot readback and exact restoration |
| Undo family | `saveUndo` grew the history 6→7; undo/redo dispatched with the level hint moving 1/6→2/7→1/7 and project state intact; `getUndoHistoryPos` on this build does not move as its name suggests (observation recorded) |
| `patterns.clone` | The clone landed adjacent to the source; its content matched the source 16 notes by independent score read |
| `patterns.duplicateData` | Duplicates data in place (16→32 notes, length 32) with score readback |
| `patterns.clear` | **Modal finding:** `clearPattern` opened a modal Confirm on this build (the handler's clear-at-once docstring claim is wrong here); the modal blocks the controller callback thread and starves the heartbeat until answered — the operator clicked Yes, and an independent score read confirmed the cleared clone |
| `patterns.move` | Relative move up/down with list-order readback and restoration |
| `playlist.soloTrack` / `addMarker` / `jumpMarker` | Solo round trip with fresh readback; named marker added at bar 1 (list readback); jump moved the playhead (position readback) |
| `plugins.setPreset` | **Unsupported on API 45** (`plugins.setPreset` not exposed); the qualified next/prev navigation remains the documented alternative; the zero-action refusal recorded a blocking unknown receipt (host finding, reconciled) |
| `plugins.showEditor` | Show/hide dispatches with operator-visual confirmation of the Fruity Delay 3 editor appearing and disappearing |
| `ui.hint` / `hideWindow` / `scrollToChannel` / `browserNavigate` / `browserSelect` / `showPicker` / `playlist.selectTool` / `transport.setPlaybackSpeed` | All dispatched with acknowledged receipts and **operator-visual confirmation** (hint text shown; browser hidden/returned; channel rack highlight; browser selection movement with folder toggle — the programmatic caption readback row for this step was lost by the evidence file's last-writer-wins overwrite and the effect is attested by the recorded operator confirmation; playlist tool icon switched; playback audibly 1.25× and restored; plugin picker opened, closed by operator Escape) |
| `channels.rerollLoopStarter` | Bounded: native IndexError (no-op) on the step-less Sampler channel; receipt reconciled after fresh reads established no observable change; the 16-note score confirmed intact |
| Adversarial GUI/concurrency | 90-second session with the operator freely interacting with FL while three concurrent clients ran: 56/56 coordinated write cycles completed with correct readbacks, 0 refusals, 0 uncertain outcomes, 249 interleaved reader reads, final state intact |
| Fixture restoration | Controlled close-without-save (the posted-N flow answered a real dirty-project save prompt) and relaunch; full reverification passed on PID 74056, identity `74056:1797627014452290100:438920390000000` |

Incidents recorded honestly: one failed score-read trigger activated the wrong factory script ("Randomized Arpeggiator") whose visible dialog made FL busy; the agent dismissed it with a posted `WM_CLOSE` (attribution: agent, with the operator present) and the retrigger succeeded — trigger robustness remains a documented weakness. Two further score-read attempts left unresolved `ui.openPianoRoll` target-selection receipts, reconciled after fresh inspection with the operator present. The first plugin-fixture run crashed unrecorded (TypeError) and had already loaded the plugin into slot 0 before its rerun appended a second instance — the double-apply is disclosed above. `rerollLoopStarter` and `setPreset` refusals left blocking unknown receipts that were reconciled after inspection; the `IndexError` dispatch was subsequently reproduced with its receipt recorded (`native-audit-corrections-20261219.jsonl`). Audit-corrected numbers: the retained tap-tempo evidence records 137.0 BPM (earlier prose said 145/147); FL's own autosave wrote `_2`/`_3` fixture backups next to the opened file, differing from the canonical hash, retained and documented. A source audit also found three mixer tools annotated `read_only_hint=true` while they start playback and solo/mute tracks (`mixer_peak_watch`, `mixer_diagnose`, `mixer_compare_masking`) — corrected to write annotations with a regression test.

## Disposition

**Batch 04: PASS with documented limitations (2026-12-19, owner-authorized).** All applicable native inventory rows are live-qualified, bounded with documented reasons, or documented as unsupported with alternatives; the last two conditional rows were closed on 2026-12-19 — `plugins.fpcPads` live-qualified on an operator-loaded FPC generator, and `playlist.refresh` as a bounded live dispatch (acknowledged in standard mode, and qualified in Performance Mode the same day — one dispatch acknowledged with the live-clip re-render confirmed visually by the operator); `project.new`/`project.open` remain excluded behind the documented identity limitation. The identity limitation is established with human-driven evidence and the fail-closed binding gate stays in force: project-bound remote access remains restricted (health-only), and no generation substitution is permitted. (Batch 05 later added operator-mediated binding for one pinned target with the same fail-closed checks; see BATCH03.md.) Known weaknesses recorded: the score-read Tools-menu trigger can misfire or activate the wrong script under changed menu state; `patterns.clear` and UI dialogs can block the bridge and require an operator; the undo-history position getter is unreliable on this build. No Batch 05 gate is claimed by this document; Batch 05 (MCP standards compliance and transport independence) proceeds under separate owner authorization.
