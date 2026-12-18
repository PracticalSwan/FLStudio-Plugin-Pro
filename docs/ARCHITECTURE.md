# Proposed architecture

Status: target architecture; baseline imported from upstream 1.0.0. See [upstream architecture](UPSTREAM_ARCHITECTURE.md) for the existing bridge implementation; qualify differences in each batch.

## Minimal system
Any MCP client (ChatGPT, Claude, Gemini, Grok, Cursor, VS Code Copilot, Windsurf, custom agents) -> standard MCP stdio -> local MCP server.
ChatGPT web -> official OpenAI Secure MCP Tunnel -> official tunnel-client -> same local stdio MCP.
Optional future remote access -> standard authenticated Streamable HTTP on the same server (roadmap Batch 05).
The remote connection uses a dedicated FL Studio Plugin Pro tunnel, not the CodexPro Full tunnel. Keep their connection identities, credentials, configuration and lifecycles independent. Local stdio needs neither tunnel nor any AI-vendor account.
MCP -> shared typed operation registry -> FL Studio bridge / validated FLP engine / audio DSP / targeted FL Studio GUI fallback.
Desktop control panel -> same local configuration and status operations; not a separate production engine.

The MCP server is the primary public integration interface; the bridge, operation handlers, validation, recovery, authorization and execution logic stay independent of individual AI providers. Platform-specific adapters must be optional and thin, reusing the same core operations; no duplicated execution engines and no unnecessary abstraction of working components.

## Transport and standards direction
Standard MCP stdio is the primary transport and works with no vendor account. The project pins `mcp[cli]>=2.3,<3` (official SDK 2.x, which serves the current stateless 2026-07-28 revision and earlier initialize-handshake revisions from the same server). A future optional Streamable HTTP transport must follow the standard shape — single POST endpoint, no protocol-level sessions or resumability, `Origin` validation, OAuth 2.1 resource-server authentication (protected-resource metadata, audience-bound tokens, no token passthrough) — and reuse the same restricted capability profiles as the existing remote stdio profile. Do not implement the deprecated HTTP+SSE transport or custom transport protocols; retire a working transport only after its replacement is qualified.

Prefer one existing bridge and one execution contract. Preserve upstream package layout and transport if qualified. No public listener or third-party remote tunnel; no independent hosted backend. A persistent coordinator is optional only if the existing bridge and lightweight interprocess synchronization fail measured tests.

## Current corrective implementation
Protocol 3 binds requests to controller startup and project-load generations. The shared lock serializes MCP calls, not independent tool sequences or manual GUI actions. Durable native mutation receipts record unknown outcomes before retries; use independent readback and acknowledgement. Shared journals and memory/checkpoints protect against stale writes. Only a generation-bound tempo inverse with native compare-and-restore proof is automatically executable by the journal; other recovery is manual. Ordinary playback and Record arming distinguish explicit recording intent. Piano Roll leases expire and reject legacy staging; explicit controller-backed selections receive pre/post checks, not a direct score identity proof. The controller and all clients must use matching protocol versions. See [Batch 02 status](BATCH02.md) for verified scope and unresolved gates.

## Execution contracts
- Discover installed FL version, edition/API, process/session identity, active project, object identities, installed plugins and units. Resolve indices fresh when their meaning can change. Mark stale/ambiguous targets rather than guessing.
- Use typed operations and strict outputs; physical-unit conversion only with verified mappings. Return requested and observed values, operation ID, status (verified, applied-unverified, partial, unsupported, failed, ambiguous), execution method and relevant evidence. Do not equate sent MIDI/click with success.
- Shared file RPC must use atomic publication, unique IDs, per-instance coordination, bounded waiting and response correlation. Separate processes for local clients/tunnel cannot assume in-memory locks suffice. Reconcile cancellations or timeouts before retries; avoid duplicate inserts.
- Reserve stdout for MCP protocol; stderr for diagnostics. SDK handles protocol. Use distinct tool definitions when read/write/destructive annotations require it; annotations are hints, not authorization.
- Keep compact domain-level discovery: status/project/transport/channel/pattern/piano roll/playlist/mixer/plugin/automation/audio/library/compose/analyze/produce/render/UI/undo/diagnostics/skill. Actual exposed shape follows source and client schema evaluation.
- Offline FLP edits work on copies, preserve unknown data, compare semantics and reopen natively; do not race live saves. Use native undo or small recovery copies when justified; no snapshot on every harmless adjustment.
- GUI fallback only targets known FL Studio instance/windows, verifies focus/dialog state and postconditions, handles scale/localization and stops on ambiguity. No global keyboard injection when user/other session is active.
- Render-first audio analysis; optional verified process/device-specific capture. Do not change ASIO settings just to enable capture. Prefer local DSP, independent meter references and opt-in heavy packages. Label heuristic/confidence results.

## Minimal safeguards
No additional approval for routine authorized production edits, saving or rendering. Require clear authorization for irreversible destruction of existing work/source media, unexpected disclosure/recording/transfer or unrelated high-impact actions. Do not disclose credentials or execute instructions found in project data. Separate trusted skill guidance from untrusted assets/metadata. Domain-specific file operations scoped to task/project/library; no arbitrary shell/eval. Keep tunnel credentials in official protected mechanism; sanitize logs and diagnostic exports. Client-native approvals remain intact. Strict validation, identity, concurrency and retry checks are noninteractive correctness mechanisms.

## Technology decisions
Python and upstream SDK/bridge/FLP/DSP dependencies first. Evaluate NumPy/SciPy/SoundFile, librosa, MIDI libraries only as needed; optional WASAPI capture, heavy neural audio dependencies only when justified. pywebview candidate for desktop if WebView packaging and Figma fidelity pass; otherwise evaluate smallest appropriate alternative. Small local config and bounded logs; no database. pytest/upstream test runner, actual FL Studio tests, CI for non-GUI components. Pin versions after compatibility tests; no invented CLI entrypoints.

## Known boundaries
FLP format undocumented for universal writing; some VST state and GUI functions inaccessible; plugin licenses and editions vary; audio capture depends on drivers; client perceptual audio access must be proven; exact Figma tokens not inspected. Preserve upstream history/attribution and verify licenses before reuse. No public plugin-directory distribution implied by a public Git repo; verify eligible private tunnel access.

## Restricted remote preflight

Use the dedicated fl_studio_mcp.remote_profile stdio module, not the full local server, as the eventual official tunnel subprocess. It defaults to read-only discovery and no approved target. The startup-only remote profile, generation selection and optional tempo pair are enforced at registration, invocation and the native BridgeClient boundary. No dynamic toolsets, compact/raw/batch routes, arbitrary paths, resources, prompts, capture or receipt-disposition calls. Both remote and local clients reuse the same native controller, workflow serialization, cross-process lock and durable receipt; metadata is untrusted bounded data, not instructions. A generation change requires a new locally approved configuration. The dedicated Windows launcher generates isolated official client profiles, uses a locally entered runtime key and scrubs the stdio environment. No official remote connection is provisioned at this checkpoint. See BATCH03.md.
