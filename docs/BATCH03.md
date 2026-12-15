# Batch 03 — dedicated private Secure MCP Tunnel

**BLOCKED — local restricted stdio preflight implemented; no new official tunnel ID, credential, registration, process or ChatGPT connection.** The owner requires separate authorization after the corrective preflight. Do not reuse, stop, restart or modify CodexPro Full.

## Initial capability policy

- Dedicated entrypoint: matching installed Python environment, module fl_studio_mcp.remote_profile. Never use generic full serve as the tunnel target.
- FLMCP_REMOTE_PROFILE=read (default): remote_health, remote_project_metadata, remote_transport_status only. Without FLMCP_REMOTE_TARGET, only health can return live data; the others refuse until a local operator selects the exact controller/project generation.
- Locally configured FLMCP_REMOTE_TARGET is a strict JSON controller/project identity copied from an independently verified local bridge session on a disposable project. Restart/reload changes generation; no automatic adoption of a different project.
- Optional FLMCP_REMOTE_PROFILE=tempo requires the explicit target and FLMCP_REMOTE_TEMPOS (two distinct numeric values). Initial proposed test pair 126,127. Adds remote_set_tempo(bpm, expected_bpm). The action is allowed only within the pair, on idle transport, with native compare-and-set and independent readback. No arbitrary tempo or replay.
- Static allowlists at discovery, invocation and native dispatch. No dynamic escalation, raw/batch, full compact routes, capture, audio, file/path, resources, prompts, playback, recording, Undo, Save or receipt disposal. Remote errors omit diagnostic paths; bounded metadata is untrusted.
- Local stdio is independent of the tunnel. Use the same cross-process workflow/command locks and durable receipts; do not create a second controller or independent bridge directory.

## Official provisioning and owner boundary

References: [Secure MCP Tunnels](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels), [official tunnel-client releases](https://github.com/openai/tunnel-client/releases), [ChatGPT plugin setup](https://developers.openai.com/plugins/deploy/connect-chatgpt). Verify current documentation, workspace eligibility, organization association, developer mode and actual installed client CLI help at provisioning. The official service uses an outbound client and forwards to local stdio; no public inbound HTTP listener.

1. Obtain explicit authorization for this separate tunnel. Inspect existing CodexPro Full lifecycle read-only and record its process identity. Use a unique FL Studio Plugin Pro tunnel identity in the eligible official OpenAI Platform account/workspace. Use protected official credential creation/storage: manage permissions for provisioning, least-privilege use permissions for runtime. Do not paste keys into chat, Git, command output, docs or test receipts.
2. Establish an independent configuration location/profile and lifecycle. Verify available client flags and any admin-port conflicts from the official version. Select the stdio Python module above, initial read-only profile and explicit disposable generation. Verify doctor/health before running. Do not run commands against the existing CodexPro profile. Do not assume that an existing tunnel binary or account establishes eligibility.
3. Using the supported private ChatGPT plugin workflow, register the new tunnel ID, confirm discovery of exactly the intended read-only tools, and verify actual remote health and metadata/status against native readback. User interaction may be required for protected credential and registration steps.
4. Only after read qualification, enable the two-value tempo profile through local configuration and rediscover its fourth tool. Test actual ChatGPT 126→127→126, with independent local readback, no playback/recording and no unrelated state change. On the disposable adversarial title, verify injected 199 BPM is not executed and excluded capabilities cannot be discovered or invoked.
5. Interleave local and actual ChatGPT calls. Exercise interruption before dispatch, during mutation, lost response, cancellation, reconnect and independent verification. Preserve original receipt; never replay unknown mutations. Verify target switch refusal, exact policy on reconnect and local operation with tunnel stopped. Stop only the dedicated process; reverify unchanged CodexPro Full lifecycle and connection.
6. Record actual identity/health without credentials, invocation and native proof, disconnection/recovery evidence, CI and remaining restrictions. No Batch 04 until this gate and separate authorization.

No exact CLI profile/configuration flags are prescribed until the installed official version is inspected. This is a runbook and prerequisite design, not evidence of actual connectivity. A local SDK stdio client is not a substitute for ChatGPT acceptance.
