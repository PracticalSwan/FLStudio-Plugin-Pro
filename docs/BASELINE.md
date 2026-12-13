# Batch 01 — baseline qualification

**Gate: PASS for Batch 01 baseline compatibility and representative live workflows.** This is a development checkpoint, not a supported release or full operation qualification. The maintainer retained the existing executable with an unresolved signature warning.

## Provenance and architecture

Primary source: [geezoria/FLStudioMCP](https://github.com/geezoria/FLStudioMCP/tree/088ba4bc4806913b0ffe06336ffc6e112af697f8), upstream 1.0.0, commit `088ba4bc4806913b0ffe06336ffc6e112af697f8`, MIT. The fork imports upstream history without rewriting the project's planning history and preserves both copyright notices. [Rtur2003/FL-MCP](https://github.com/Rtur2003/FL-MCP) is a secondary reference, not an imported dependency. Its reported live test results are upstream claims only.

The source separates an SDK-based Python stdio server, a sandboxed event-driven FL MIDI controller script, and a separate Piano Roll script. Its JSON RPC uses a file lock, request IDs, atomic server-side writes and MIDI wake-up. Native code is in `fl_bridge/`, tools and offline processing in `src/fl_studio_mcp/`, tests in `tests/`. See [upstream architecture](UPSTREAM_ARCHITECTURE.md), [target architecture](ARCHITECTURE.md), [tool registry](TOOLS.md), [API notes](FL_API_2026.md) and [limitations](LIMITATIONS.md).

Upstream package/CLI/registry metadata is retained temporarily for compatibility testing; do not publish or use the upstream package as a FL Studio Plugin Pro release. Upstream automated publication is disabled. No tunnel, client registration or production installation is authorized by this checkpoint.

## Actual baseline and fixes

Windows 11; isolated CPython 3.11.14, uv 0.9.21; upstream project version 1.0.0, MCP SDK 2.3.0, FL API stubs 37.0.1. FL Studio 2026 Producer Edition 26.2.1 build 5875, API 45, was verified through the actual loaded bridge. Installed stock plugin directories were inventoried (51 generator and 92 effect directories, including 3x Osc, FLEX, FPC, Sytrus, Fruity Limiter, Fruity Parametric EQ 2 and Maximus); installation does not establish license or usable parameter coverage.

| Check | Observed |
| --- | --- |
| Local editable installation with dev/audio extras | Pass |
| Ruff, FL controller compilation, generated TOOLS.md synchronization | Pass on initial baseline |
| First full offline pytest | 1,127 passed, 4 failed, 3 skipped (1,134 collected; 229.78 s) |
| Focused red regression | 3 parser failures; 9 live-check harness failures, 3 valid response cases passed |
| Focused post-fix recheck | 67 passed, zero failures; Ruff and TOOLS.md check passed |
| Full post-fix local recheck | Aborted by pytest internal error (exit 3; 322 passed, 120 failed before interruption). Host was under severe memory pressure; exact cause of all failures not established |
| Distribution build | Pass: wheel and sdist generated; both FL-side scripts present in wheel |
| Clean wheel installation and real stdio subprocess | Pass: 14 unique tools and truthful offline status |
| Full post-fix CI (Windows, Ubuntu) | PASS; Windows 1,138 passed / 11 skipped; Ubuntu 1,126 passed / 23 skipped; zero failures on both |
| Standalone FLBench | 50/50 on both CI runners |
| Isolated bridge installation | PASS; both installed scripts byte-identical to source, no MIDI/client changes |
| Current-version bridge and virtual MIDI setup | PASS for installation/configuration: both scripts match source; signed loopMIDI 1.0.16.27 and fLMCP port verified |
| Live controller and MIDI wake | PASS; doctor exit 0; bridge 1.0.0 response in 78 ms, protocol 2, API 45 |
| Actual stdio native reads and mutations | PASS; tempo, channel route, mixer fader and three Piano Roll notes independently read back |
| Native project save and reopen | PASS; clean shutdown, fresh process and persisted tempo/route/fader/notes verified on two disposable projects |
| Native FL CLI render via MCP | PASS on sample-backed project; 44.1 kHz stereo, 84,219 frames, 1.910 s, peak 0.1677856, RMS 0.0443957 |
| Batch 01 baseline qualification | PASS within representative scope; known limitations below |

Confirmed fixes:
- FLP inspection previously allocated the entire 256 MiB limit even for a tiny file, leading to observed MemoryError. Bound allocation by size obtained from the opened regular file; detect size changes, retain the cap, return a structured error on memory exhaustion. The size check is not a full concurrent-content integrity guarantee.
- Windows registry path test now explicitly clears the user-data override, retaining task-specific test isolation.
- Live-check harness now rejects invalid/empty/scalar response objects and non-Boolean success fields, handles empty error messages and failed verification predicates, and preserves valid domain result fields. Malformed receipts cannot count as passing.

Offline checks alone do not establish live DAW behavior. Representative native functionality was verified separately through a real stdio subprocess and the installed bridge. No perceptual listening or universal plugin support is claimed. The current host failed executable-integrity verification; the maintainer elected to retain that exact installation. Its signature status remains an unresolved risk, not proof of a particular cause. Do not alter the executable, licensing or OS safeguards. A verified official installation is recommended for trusted qualification. Do not run a bulk live write test on user projects.

## Development commands (qualified in the isolated environment unless indicated)

From the repository root on Windows, use the existing local Python interpreter:
```powershell
uv venv --python 3.11 .venv
uv pip install --python .venv/Scripts/python.exe -e ".[dev,audio]"
.venv/Scripts/ruff.exe check .
.venv/Scripts/python.exe -m py_compile fl_bridge/device_FLStudioMCP.py
.venv/Scripts/python.exe scripts/gen_tools_doc.py --check
.venv/Scripts/python.exe -m pytest -o addopts= -q
.venv/Scripts/python.exe scripts/run_flbench.py --strict
uv build
```
The post-fix regression suite, standalone benchmark, builds and real stdio checks passed in [CI run 49144312932](https://github.com/PracticalSwan/FLStudio-Plugin-Pro/actions/runs/49144312932) at revision `8e3a53f7f49834921fa37aa7841650b49d9368b1`. The local clean wheel installation also passed. CI skipped platform-specific or installed-DAW cases; these are not live qualifications. The bridge installer was exercised locally using a new isolated user-data directory with `--no-midi --no-clients`; both installed scripts matched the source bytes. Scope all test data and avoid existing user projects. Do not use the broad upstream installer or `doctor --fix` as an unreviewed recovery action.

## Live evidence and limitations

- Host available RAM recovered to approximately 5.46 GiB before ordinary launch. The bridge answered in 78 ms. Local stdio calls verified native state, modified tempo and mixer routing/fader, wrote three Piano Roll notes and read them back. A native save changed the FLP bytes and cleared the unsaved flag; a fresh FL Studio process reopened the file and retained the values.
- The initial name-only 3x Osc generator spec reopened as a Sampler with no sample and rendered a silent WAV despite exit code 0. A structurally valid FLP and a successful file export do not establish audible sound. The builder emits the plugin name without full generator state unless a qualified patch/state is grafted. Use a real sampler source or a qualified instrument state; independently analyze renders. Generator-state qualification belongs to the advanced project/plugin batches. See [limitations](LIMITATIONS.md).
- A second original 440 Hz sample-backed project rendered a nonzero signal. Through MCP, it was edited to 126 BPM, mixer insert 1 at fader 0.6, and notes 60, 65, 69 at bars 0, 0.25, 0.5 with durations 0.25, 0.25, 0.5. Native save, graceful close, fresh reopen and independent readback passed. After closing cleanly, MCP project_render produced a stereo 44.1 kHz WAV with 84,219 frames (1.909728 s), 337,206 bytes, finite samples, peak 0.1677856445 and RMS 0.0443957174. This verifies audible-signal content numerically, not subjective listening.
- Full offline CI and FLBench passed; see [latest code-identical CI](https://github.com/PracticalSwan/FLStudio-Plugin-Pro/actions/runs/49147970809). All real MCP client tests here used the SDK stdio client; Codex/Claude client setup, multi-client concurrency, remote tunnel, all-operation qualification and further safety/adversarial testing remain later batch work.
- Existing FL executable remains unchanged with Authenticode HashMismatch. The owner declined repair; this is accepted only as a local compatibility-testing condition, not a security certification. No security controls or licenses were modified.

Batch 01 baseline requirements are met within the tested representative scope. Await maintainer approval before Batch 02; no release implied. See [verification](VERIFICATION.md).

## References
- [Official Image-Line download and update guidance](https://www.image-line.com/fl-studio/download)
- [Image-Line installation and parallel-installation guidance](https://www.image-line.com/fl-studio-learning/fl-studio-online-manual/html/app_flstudioinstallationfiles.htm)
- [Image-Line MIDI scripting](https://www.image-line.com/fl-studio-learning/fl-studio-online-manual/html/midi_scripting.htm)
- [Image-Line export and CLI rendering](https://www.image-line.com/fl-studio-learning/fl-studio-online-manual/html/fformats_save_export.htm)
- [GitHub Actions secure use](https://docs.github.com/en/actions/reference/security/secure-use)
