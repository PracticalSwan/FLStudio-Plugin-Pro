# FL Studio Plugin Pro

Open-source MCP integration for agent-driven music production in FL Studio.

**Status:** Batches 01–03 representative qualification, including Batch 03 corrective acceptance through the updated ChatGPT connector, passed on one Windows installation. The additional final-candidate Codex Desktop adversarial test is deferred. Batch 04 has an expanded native API checkpoint with successful Piano Roll callbacks, note edits, transforms and routing; the authorized corrected scripts are installed and representative native requalification passed, including pre-edit rejection receipts; 192 PPQ/3/4 and distinct multi-channel targeting were exercised; project-bound remote access is restricted after missed native project-load callbacks, and intermittent callbacks, unresolved pattern-length receipt and broader qualification remain open; see [Batch 04](docs/BATCH04.md) for the verified scope and blocker. Not a supported release. Protocol 3 development requires matching server, MIDI controller and Piano Roll scripts; do not mix installations. Affected step, routing and selection writes require native validation revision 1 or 2; pattern-length writes require revision 2, which is source-qualified but awaits installation and native testing. Piano Roll writes require matching score mutation protocol 2. See [Batch 02 qualification](docs/BATCH02.md) for acceptance evidence and operating limitations.

The local qualification build is `1.0.0+batch02.4`. Build or install it from this checkout and install the FL scripts from the same build.

For the experimental private ChatGPT connection, see [Batch 03 per-user setup and restrictions](docs/BATCH03.md). Each user must provision their own official tunnel and runtime credential. The Windows launcher supports protected one-time credential enrollment after authenticated readiness and one launcher per tunnel identity. It does not grant access to a new FL project automatically.

## Planned features

- Compose, arrange, design sounds, edit audio, mix, master and render in FL Studio.
- Connect ChatGPT through a dedicated OpenAI Secure MCP Tunnel; connect Codex, Claude and other compatible clients through local stdio.
- Use native FL Studio APIs, verified audio processing and targeted GUI fallbacks.
- Provide research-backed production skills and a desktop control panel.
- Protect projects, credentials and privacy without unnecessary approval prompts.

## Development

Development proceeds in individually tested batches. The foundation is [FLStudioMCP](https://github.com/geezoria/FLStudioMCP) (upstream 1.0.0, commit `088ba4bc`). [FL-MCP](https://github.com/Rtur2003/FL-MCP) is a secondary reference. The upstream package and CLI names are retained temporarily for baseline qualification; do not publish or install upstream registry packages as FL Studio Plugin Pro.

See the [roadmap](docs/IMPLEMENTATION_PLAN.md), [requirements](docs/REQUIREMENTS.md), [architecture](docs/ARCHITECTURE.md), [capability inventory](docs/CAPABILITIES.md) and [baseline results](docs/BASELINE.md) for technical details.

## Contributing

Contributions are welcome. Follow the [contribution guidelines](CONTRIBUTING.md), [project instructions](AGENTS.md) and [code of conduct](CODE_OF_CONDUCT.md). Report vulnerabilities privately according to the [security policy](SECURITY.md).

## License

[MIT](LICENSE) © 2026 Sithu Win San. Includes MIT-licensed fLMCP contributions; see the copyright notices in LICENSE.

Independent community project; not affiliated with Image-Line or OpenAI.
