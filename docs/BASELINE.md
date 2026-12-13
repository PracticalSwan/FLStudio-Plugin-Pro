# Batch 01 — baseline qualification

**Gate: BLOCKED.** This is a development checkpoint, not a release or verified live DAW integration.

## Provenance and architecture

Primary source: [geezoria/FLStudioMCP](https://github.com/geezoria/FLStudioMCP/tree/088ba4bc4806913b0ffe06336ffc6e112af697f8), upstream 1.0.0, commit `088ba4bc4806913b0ffe06336ffc6e112af697f8`, MIT. The fork imports upstream history without rewriting the project's planning history and preserves both copyright notices. [Rtur2003/FL-MCP](https://github.com/Rtur2003/FL-MCP) is a secondary reference, not an imported dependency. Its reported live test results are upstream claims only.

The source separates an SDK-based Python stdio server, a sandboxed event-driven FL MIDI controller script, and a separate Piano Roll script. Its JSON RPC uses a file lock, request IDs, atomic server-side writes and MIDI wake-up. Native code is in `fl_bridge/`, tools and offline processing in `src/fl_studio_mcp/`, tests in `tests/`. See [upstream architecture](UPSTREAM_ARCHITECTURE.md), [target architecture](ARCHITECTURE.md), [tool registry](TOOLS.md), [API notes](FL_API_2026.md) and [limitations](LIMITATIONS.md).

Upstream package/CLI/registry metadata is retained temporarily for compatibility testing; do not publish or use the upstream package as a FL Studio Plugin Pro release. Upstream automated publication is disabled. No tunnel, client registration or production installation is authorized by this checkpoint.

## Actual baseline and fixes

Windows 11; isolated CPython 3.11.14, uv 0.9.21; upstream project version 1.0.0, MCP SDK 2.3.0, FL API stubs 37.0.1. FL Studio 2026 version 26.2.1.5875 was detected on the qualification host; its API/edition and licensed plugin availability were not validated live.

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
| Actual live native and audio operations | Blocked by severe host memory pressure; live controller load, edits and rendering not tested |
| Full qualification | Not passed |

Confirmed fixes:
- FLP inspection previously allocated the entire 256 MiB limit even for a tiny file, leading to observed MemoryError. Bound allocation by size obtained from the opened regular file; detect size changes, retain the cap, return a structured error on memory exhaustion. The size check is not a full concurrent-content integrity guarantee.
- Windows registry path test now explicitly clears the user-data override, retaining task-specific test isolation.
- Live-check harness now rejects invalid/empty/scalar response objects and non-Boolean success fields, handles empty error messages and failed verification predicates, and preserves valid domain result fields. Malformed receipts cannot count as passing.

No native FL version, plugin, rendering, real MCP-client, or perceptual audio claim follows from these offline tests. The current host failed executable-integrity verification; the maintainer elected to retain that exact installation. Its signature status remains an unresolved risk, not proof of a particular cause. Do not alter the executable, licensing or OS safeguards. A verified official installation is recommended for trusted qualification. Do not run a bulk live write test on user projects.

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

## Remaining gate

Verify live FL version/edition/API, controller loading, supported plugins, and native read/write/readback, notes, mixer, save/reopen and FL-render output on a test-owned project. Full offline CI, benchmark, stdio subprocess, build/install artifact, bridge script installation and MIDI configuration passed. The existing FL executable remains unchanged with Authenticode HashMismatch. No live launch performed because available physical memory fell below 0.4 GiB and virtual-memory headroom was low; do not interfere with unrelated workloads. Keep Batch 02 blocked until these requirements pass. See [verification](VERIFICATION.md).

## References
- [Official Image-Line download and update guidance](https://www.image-line.com/fl-studio/download)
- [Image-Line installation and parallel-installation guidance](https://www.image-line.com/fl-studio-learning/fl-studio-online-manual/html/app_flstudioinstallationfiles.htm)
- [Image-Line MIDI scripting](https://www.image-line.com/fl-studio-learning/fl-studio-online-manual/html/midi_scripting.htm)
- [Image-Line export and CLI rendering](https://www.image-line.com/fl-studio-learning/fl-studio-online-manual/html/fformats_save_export.htm)
- [GitHub Actions secure use](https://docs.github.com/en/actions/reference/security/secure-use)
