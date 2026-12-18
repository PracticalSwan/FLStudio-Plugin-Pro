# FL Studio Plugin Pro

Open-source, MCP-first integration that lets any compatible AI assistant, coding agent or automation client drive music production in FL Studio. ChatGPT, Claude, Gemini, Grok, Cursor, VS Code Copilot, Windsurf and other MCP clients connect through the standard interfaces; see the [client compatibility matrix](docs/COMPATIBILITY.md).

**Status:** Batches 01–03 representative qualification, including Batch 03 corrective acceptance through the updated ChatGPT connector, passed on one Windows installation. The additional final-candidate Codex Desktop adversarial test is deferred. Batch 04 is blocked on independently authenticated native project identity, remaining callback/concurrency qualification and applicable native coverage. Qualified native scope now includes: authorized stopped-target recovery, revision 3 installation, native pattern-length boundaries at alternate meters, channel reorder, injected partial-insertion rollback, original fixture restoration, recording options, transport start/stop/seek/tap-tempo, mixer solo/arm/select, the positive time-signature setter verified through independent score-script numerator/denominator readback, and loaded-plugin fixtures (parameter getters/setters and preset navigation on a loaded effect). Project-bound remote access remains restricted; see [Batch 04](docs/BATCH04.md). Not a supported release. Protocol 3 development requires matching server, MIDI controller and Piano Roll scripts; do not mix installations. Affected step, routing and selection operations accept native validation revisions 1–3; pattern-length, recording-options and time-signature writes require 3. Piano Roll writes require matching score mutation protocol 2. See [Batch 02 qualification](docs/BATCH02.md) for acceptance evidence and operating limitations.

The local qualification build is `1.0.0+batch02.4`. Build or install it from this checkout and install the FL scripts from the same build.

For the experimental private ChatGPT connection, see [Batch 03 per-user setup and restrictions](docs/BATCH03.md). Each user must provision their own official tunnel and runtime credential. The Windows launcher supports protected one-time credential enrollment after authenticated readiness and one launcher per tunnel identity. It does not grant access to a new FL project automatically.

## Planned features

- Compose, arrange, design sounds, edit audio, mix, master and render in FL Studio.
- Connect any MCP-compatible client through local stdio; optional per-user OpenAI Secure MCP Tunnel for ChatGPT; a standard authenticated Streamable HTTP transport is planned (roadmap Batch 05).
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
