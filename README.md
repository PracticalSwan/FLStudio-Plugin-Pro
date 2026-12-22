# FL Studio Plugin Pro

Open-source, MCP-first integration that lets any compatible AI assistant, coding agent or automation client drive music production in FL Studio. ChatGPT, Claude, Grok, Cursor, Windsurf and other MCP clients connect through the standard interfaces; see the [client compatibility matrix](docs/COMPATIBILITY.md).

**Status:** Batches 01–03 representative qualification, including Batch 03 corrective acceptance through the updated ChatGPT connector, passed on one Windows installation. The additional final-candidate Codex Desktop adversarial test is deferred. Batch 04 closed on 2026-12-19 as **PASS with documented limitations**: the native inventory is fully qualified or transparently limited, and the identity limitation is established with human-driven evidence (three same-process transitions with no identity change or callbacks; no identity API in the documented scripting surface). Project-bound remote access therefore stays behind a fail-closed binding gate: either a controller that proves the loaded project, or an explicit operator-approved binding that records a project fingerprint and refuses on any drift. Qualified native scope includes revision 3 installation, recording options, the positive time-signature setter verified through independent score-script numerator/denominator readback, transport/mixer/pattern/playlist/arrangement/UI operation families, loaded-plugin fixtures, a 90-second adversarial GUI/concurrency session with three concurrent clients, `plugins.fpcPads` on an operator-loaded FPC generator, and `playlist.refresh` in Performance Mode (one dispatch acknowledged, no dialog, live-clip re-render confirmed visually by the operator). See [Batch 04](docs/BATCH04.md). Batch 05 closed 2026-12-20 (MCP conformance corrections with an official authenticated suite run showing zero server-defect failures, an authenticated Streamable HTTP entry `flmcp serve-http` that also serves the restricted remote profile, OAuth 2.1 resource-server mode with a fail-closed JWKS posture) and Batch 06 closed 2026-12-20 (operator-mediated target binding, cross-client authorization invariants, per-client guides, multi-client qualification on three concurrent clients) — both CI-verified at exact revisions. Batch 07 closed 2026-12-20 (offline per-clip arrangement operations on saved FLP projects — delete/move/duplicate/trim clips and marker removal through a copy-on-write transaction engine with rollback, versioned restore points and a byte-fidelity round-trip audit; the live scripting API still cannot enumerate or edit Playlist clips, so offline FLP operations are the qualified path). Batch 08 delivered 2026-12-22, CI-verified: five plugin descriptor/preset tools (parameter descriptors with physical/display units, endpoint probing, named-preset enumeration and wrap-safe preset loading) and a six-tool samples group (magic-byte validation, managed import with provenance sidecars and copy-on-write FLP attach, allowlisted real-internet download with per-file license recording, offline fade/stretch DSP). Two honest negatives are recorded and documented in the affected tool descriptions: a browser selection cannot attach samples to channels (proven live), and loading an unvetted `.fst` can open FL's modal missing-plugin dialog, which stalls the automation loop until a human answers it. Not a supported release. Protocol 3 development requires matching server, MIDI controller and Piano Roll scripts; do not mix installations. Affected step, routing and selection operations accept native validation revisions 1–3; pattern-length, recording-options and time-signature writes require 3. Piano Roll writes require matching score mutation protocol 2. See [Batch 02 qualification](docs/BATCH02.md) for acceptance evidence and operating limitations.

The local qualification build is `1.0.0+batch02.4`. Build or install it from this checkout and install the FL scripts from the same build.

For the experimental private ChatGPT connection, see [Batch 03 per-user setup and restrictions](docs/BATCH03.md). Each user must provision their own official tunnel and runtime credential. The Windows launcher supports protected one-time credential enrollment after authenticated readiness and one launcher per tunnel identity. It does not grant access to a new FL project automatically.

`flmcp start` runs that whole chain as one command: it reads a per-user config under `%LOCALAPPDATA%\FLStudioPluginPro` (set up on first use with `flmcp start --client <official tunnel-client.exe> --tunnel-id <id> [--profile read|tempo --tempos <bpm>,<bpm>]`), derives the live identity from the bridge heartbeat, and reuses the recorded operator binding while identity and project fingerprint still match. After an FL restart the identity rotates; when the loaded project still matches the recorded fingerprint, `flmcp start` re-binds automatically with a one-line notice — no flag needed. If a different project is loaded, it refuses and asks you to verify the project at the FL window, then run `flmcp start --approve-target` once to vouch for it. `flmcp stop` stops the runtime. Windows only.

## Planned features

- Compose, arrange, design sounds, edit audio, mix, master and render in FL Studio.
- Connect any MCP-compatible client through local stdio; optional per-user OpenAI Secure MCP Tunnel for ChatGPT; an authenticated Streamable HTTP transport (`flmcp serve-http`: loopback static token or OAuth 2.1) is implemented (Batch 05).
- Use native FL Studio APIs, verified audio processing and targeted GUI fallbacks.
- Provide research-backed production skills and a desktop control panel.
- Protect projects, credentials and privacy without unnecessary approval prompts.

## Development

Development proceeds in individually tested batches. The foundation is [FLStudioMCP](https://github.com/geezoria/FLStudioMCP) (upstream 1.0.0, commit `088ba4bc`). [FL-MCP](https://github.com/Rtur2003/FL-MCP) is a secondary reference. The upstream package and CLI names are retained temporarily for baseline qualification; do not publish or install upstream registry packages as FL Studio Plugin Pro.

See the [roadmap](docs/IMPLEMENTATION_PLAN.md), [client compatibility](docs/COMPATIBILITY.md), [requirements](docs/REQUIREMENTS.md), [architecture](docs/ARCHITECTURE.md), [capability inventory](docs/CAPABILITIES.md) and [baseline results](docs/BASELINE.md) for technical details.

## Contributing

Contributions are welcome. Follow the [contribution guidelines](CONTRIBUTING.md), [project instructions](AGENTS.md) and [code of conduct](CODE_OF_CONDUCT.md). Report vulnerabilities privately according to the [security policy](SECURITY.md).

## License

[MIT](LICENSE) © 2026 Sithu Win San. Includes MIT-licensed fLMCP contributions; see the copyright notices in LICENSE.

Independent community project; not affiliated with Image-Line or OpenAI.
