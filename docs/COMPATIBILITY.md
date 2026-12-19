# AI client compatibility

FL Studio Plugin Pro is an MCP-first integration: any MCP-compatible AI assistant, coding agent or automation client can connect through the standard interfaces. ChatGPT remains supported, but the product does not depend on ChatGPT, OpenAI services or proprietary ChatGPT mechanisms.

**Integration tiers**

| Tier | Transport | Status |
| --- | --- | --- |
| Local stdio MCP server (`fl_studio_mcp serve`) | Standard MCP stdio; works offline, no ChatGPT/OpenAI account or tunnel required | Verified with official SDK clients and model-directed sessions (Batches 01–02, representative) |
| ChatGPT remote connector | Official OpenAI Secure MCP Tunnel forwarding the local stdio server | Verified through actual ChatGPT writes with generation binding (Batch 03, restricted representative scope) |
| Streamable HTTP server (`flmcp serve-http`) | Standard MCP Streamable HTTP, stateless JSON; loopback-first, authenticated on every method and path — static bearer token (`FLMCP_HTTP_TOKEN`, minimum 32 characters) or OAuth 2.1 resource-server mode (`FLMCP_OAUTH_ISSUER` + JWKS validation, RFC 9728 metadata, 401 challenges); DNS-rebinding protection always on | Implemented and live-qualified on loopback (2026-12-19); restricted read/tempo profiles served over HTTP with the same authentication; non-loopback exposure requires the operator's own OAuth issuer/resource configuration |

**Classification used below** — *Verified*: qualified against this project on a tested installation. *Documented but untested*: the client's official documentation supports the connection pattern, but no live qualification against this project has been performed. *Experimental*: working pattern expected but only partially documented. *Unsupported*: no documented mechanism to connect a custom MCP server.

Verification dates and sources reflect research on 2026-12-19 against official vendor documentation; MCP client capabilities change quickly, so re-check each client's current docs before relying on a row. Nothing on this page grants a supported-release claim.

## Client matrix

| Client | Local stdio | Remote Streamable HTTP | Auth for a custom server | Configuration | Classification |
| --- | --- | --- | --- | --- | --- |
| **ZCode** | Yes (user-scope MCP config in `~/.zcode/cli/config.json` → `mcp.servers`) | Not needed (local) | None | Add server entry with `command` = venv python, `args` = `["-I","-m","fl_studio_mcp","serve"]`; auto-connects | **Verified** (2026-12-19: in-session `mcp__flstudio__fl_ping` + `fl_transport` + `fl_piano_roll` + `fl_project` tools returned live native state; 10-stage end-to-end workflow incl. reversible edit cycle and invalid-request rejection) |
| ChatGPT (web) | No — official Secure MCP Tunnel or public HTTPS URL | Yes | OAuth (CIMD/DCR), API key, or none; workspace approval for custom servers | Plugins → Add custom MCP server → Connection: Tunnel or URL | Tunnel: Verified (Batch 03). Direct remote URL: Documented but untested |
| ChatGPT (desktop app) | Yes — shares `~/.codex/config.toml` with the Codex host | Yes | OAuth / bearer / session | Same config as Codex CLI | Documented but untested |
| Codex CLI / Codex app | Yes (`[mcp_servers]` in `~/.codex/config.toml`, project `.codex/config.toml` for trusted projects) | Yes | OAuth, bearer env var, custom headers | `codex mcp add` | Documented but untested |
| Claude Desktop | Yes (`mcpServers` in `claude_desktop_config.json`; **Microsoft Store build reads it from `%LOCALAPPDATA%\Claude-Data\claude_pzs8sxrjxfjjc\`** — the app-shipped `README.txt` in that folder officially documents it as the data folder; the old MSIX-virtualized `%APPDATA%` path is tombstoned at update time and the in-app "Edit Config" button may open it) | Yes (custom connectors, cloud-side, HTTPS 443) | OAuth, API key, or none | Settings → Developer → Edit Config (note: on Store builds this may open the dead `%APPDATA%` path) | **Verified** (2026-12-19: Store build 19.39161.4.0; `fl_ping` + `fl_transport` status + expanded editing workflow with 16-note score read and 127→126 tempo round trip, independently confirmed) |
| Claude Code | Yes (`.mcp.json` project scope, `~/.claude.json` local/user scopes) | Yes | OAuth 2.0, bearer headers | `claude mcp add` | Documented but untested |
| Grok (xAI consumer app) | Cloud-side stdio for Grok Bot plugins only; local stdio only via documented third-party tunneling (ngrok/Cloudflare) | Yes — server must be reachable on the public internet | OAuth 2.1 + PKCE, bearer, custom headers | grok.com/connectors → Custom MCP | Documented but untested |
| Cursor (docs now published as Grok Build) | Yes (`~/.cursor/mcp.json` global, `.cursor/mcp.json` project) | Yes | OAuth + PKCE (DCR or static `auth`), headers, env interpolation | `mcpServers` map | Documented but untested |
| Windsurf / Devin Desktop (Windsurf became Devin Desktop in June 2026; legacy paths still read) | Yes (`%AppData%\devin\mcp_config.json`; legacy `~/.codeium/windsurf/mcp_config.json`) | Yes (`serverUrl` + headers; OAuth for remote only) | OAuth (remote), headers, env | Settings → Tools → Add Server | Documented but untested |
| JetBrains IDEs (AI Assistant 2025.1+) | Yes (Settings → Tools → AI Assistant → MCP; Import from Claude) | Yes (plus legacy SSE) | Not documented | Settings UI JSON | Documented but untested |
| Zed | Yes (`context_servers` in settings.json) | Yes | Headers or MCP OAuth | settings.json | Documented but untested |
| Cline / Roo Code (VS Code extensions) | Yes (`~/.cline/data/settings/cline_mcp_settings.json`) | Yes (`streamableHttp`) | Headers, OAuth wizard | Extension UI | Documented but untested |
| LibreChat / Open WebUI | Yes (admin `mcpServers` in `librechat.yaml`); Open WebUI's documented path is the `mcpo` OpenAPI proxy | Yes | OAuth / admin config | Admin UI | Documented but untested |
| Clients with only platform-proprietary plugins and no custom MCP support | — | — | — | — | Unsupported |

## Per-client setup guides (verified clients)

### ZCode

Add to `~/.zcode/cli/config.json` under `mcp.servers`:
```json
{"flstudio": {"type": "stdio", "command": "<venv-python>\Scripts\python.exe",
  "args": ["-I","-m","fl_studio_mcp","serve"], "env": {"PYTHONUTF8": "1"}}}
```
Restart the session; tools appear as `mcp__flstudio__*`. Verified with `fl_ping`, `fl_transport`, `fl_piano_roll` and `fl_project` in a live session.

### Claude Desktop (Microsoft Store build)

Add `mcpServers` to `%LOCALAPPDATA%\Claude-Data\claude_pzs8sxrjxfjjc\claude_desktop_config.json` (the Store build migrates its data here at update time; the in-app Edit Config button may point to the dead `%APPDATA%` path). Fully quit the app from the system tray, then restart. Verified with a model-directed editing workflow.

### Claude Desktop (classic installer)

Add `mcpServers` to `%APPDATA%\Claude\claude_desktop_config.json` with the same schema. Restart the app after editing.

### ChatGPT (tunnel)

See [Batch 03 setup](BATCH03.md). Requires the dedicated `tunnel-client` binary, a provisioned tunnel ID, and a DPAPI-protected runtime key.

## Practical configuration notes

- The stdio server command is `python -m fl_studio_mcp serve` from an installed package (console alias `flmcp`). Windows clients that shell out through `npx` wrappers are irrelevant here: a direct interpreter command avoids the historical `cmd /c npx` quoting problems.
- Every local client should run the server as the same OS user as FL Studio; the file-RPC bridge directory is per-user and never shared.
- Client tool caps are mostly context-driven; the project exposes 14 compact tools by default and an `all` toolset of 255 flat tools; compact is the recommended exposure for constrained clients.
- Streamable HTTP (`flmcp serve-http`) is implemented, loopback-first, with DNS-rebinding protection (allowed hosts/origins) always on and authentication enforced on every method and path including `GET /mcp`: a static bearer token (`FLMCP_HTTP_TOKEN`, minimum 32 characters) or OAuth 2.1 resource-server mode (`FLMCP_OAUTH_ISSUER`; `FLMCP_OAUTH_RESOURCE` is derived for loopback binds and required for non-loopback binds). The restricted read/tempo profiles are served with the same authentication. The full local tool surface is loopback-only: a non-loopback bind is refused unless `FLMCP_REMOTE_PROFILE` selects a restricted profile. The existing Secure MCP Tunnel keeps working unchanged and remains the supported remote path for ChatGPT.
- Remote targets are operator-mediated: `flmcp approve-remote-target` records the target identity, the project's structural fingerprint and the operator's vouching. `remote_health` reports `operator_bound` and `approval_state_matches`; on API 45 `project_binding_verified` stays `false` because the native API cannot produce that flag — expected, not a fault.
- Multi-client writes coordinate through the mutation revision carried in `transport.status`: `remote_set_tempo` refuses a stale revision before any native dispatch when a peer write landed between the client's read and its call (`INVALID_ARGUMENT`, never replayed); peer reads never invalidate the revision. Verified with three concurrent clients (ZCode, Claude Desktop, ChatGPT).
- Subscriptions/listen is served on stdio; the stateless JSON HTTP transport intentionally does not serve it and omits the subscription capability and change-notification advertisements, because the SEP-2575 request/response pair cannot be held open in stateless JSON responses.
- `prompts/get` with an unknown prompt or a missing required argument returns JSON-RPC -32602 (invalid params) on both protocol eras; tool execution errors keep the SDK-default `isError` result shape (documented decision).
- Do not configure one tunnel identity for multiple purposes: the FL Studio Plugin Pro tunnel is separate from any other tunnel by design.

## Sources (accessed 2026-12-19)

- MCP specification and SDK: modelcontextprotocol.io (current revision 2026-07-28), github.com/modelcontextprotocol/python-sdk (mcp 2.x, MCPServer), MCP Registry preview
- OpenAI: learn.chatgpt.com/docs/extend/mcp, developers.openai.com/api/docs/guides/secure-mcp-tunnels, github.com/openai/codex
- Anthropic: code.claude.com/docs/en/mcp, support.claude.com custom connectors article
- Google: github.com/google-gemini/gemini-cli MCP docs, antigravity.google/docs/mcp
- xAI: docs.grok.com (remote MCP tools, connectors, custom MCP tunneling, Grok Bot MCP, Grok Build/Cursor docs)
- Cognition/Devin: docs.devin.ai (Cascade MCP, Devin Desktop FAQ); JetBrains: jetbrains.com/help/ai-assistant/mcp.html; zed.dev/docs/ai/mcp; docs.cline.bot; docs.roocode.com; librechat.ai; docs.openwebui.com
