# AI client compatibility

FL Studio Plugin Pro is an MCP-first integration: any MCP-compatible AI assistant, coding agent or automation client can connect through the standard interfaces. ChatGPT remains supported, but the product does not depend on ChatGPT, OpenAI services or proprietary ChatGPT mechanisms.

**Integration tiers**

| Tier | Transport | Status |
| --- | --- | --- |
| Local stdio MCP server (`fl_studio_mcp serve`) | Standard MCP stdio; works offline, no ChatGPT/OpenAI account or tunnel required | Verified with official SDK clients and model-directed sessions (Batches 01–02, representative) |
| ChatGPT remote connector | Official OpenAI Secure MCP Tunnel forwarding the local stdio server | Verified through actual ChatGPT writes with generation binding (Batch 03, restricted representative scope) |
| Remote Streamable HTTP server | Standard MCP Streamable HTTP with OAuth 2.1 resource-server authentication | Planned; not implemented (roadmap Batch 05) |

**Classification used below** — *Verified*: qualified against this project on a tested installation. *Documented but untested*: the client's official documentation supports the connection pattern, but no live qualification against this project has been performed. *Experimental*: working pattern expected but only partially documented. *Unsupported*: no documented mechanism to connect a custom MCP server.

Verification dates and sources reflect research on 2026-12-19 against official vendor documentation; MCP client capabilities change quickly, so re-check each client's current docs before relying on a row. Nothing on this page grants a supported-release claim.

## Client matrix

| Client | Local stdio | Remote Streamable HTTP | Auth for a custom server | Configuration | Classification |
| --- | --- | --- | --- | --- | --- |
| ChatGPT (web) | No — official Secure MCP Tunnel or public HTTPS URL | Yes | OAuth (CIMD/DCR), API key, or none; workspace approval for custom servers | Plugins → Add custom MCP server → Connection: Tunnel or URL | Tunnel: Verified (Batch 03). Direct remote URL: Documented but untested |
| ChatGPT (desktop app) | Yes — shares `~/.codex/config.toml` with the Codex host | Yes | OAuth / bearer / session | Same config as Codex CLI | Documented but untested |
| Codex CLI / Codex app | Yes (`[mcp_servers]` in `~/.codex/config.toml`, project `.codex/config.toml` for trusted projects) | Yes | OAuth, bearer env var, custom headers | `codex mcp add` | Documented but untested |
| Claude Desktop | Yes (`mcpServers` in `%APPDATA%\Claude\claude_desktop_config.json`) | Yes (custom connectors, cloud-side, HTTPS 443) | OAuth, API key, or none | Settings → Developer → Edit Config | Documented but untested |
| Claude Code | Yes (`.mcp.json` project scope, `~/.claude.json` local/user scopes) | Yes | OAuth 2.0, bearer headers | `claude mcp add` | Documented but untested |
| Gemini CLI | Yes (`mcpServers` in `~/.gemini/settings.json` or project `.gemini/settings.json`) | Yes (`httpUrl` key) | OAuth 2.0 + DCR, custom headers | `gemini mcp add` | Documented but untested |
| Antigravity CLI (Google's successor client for individual Gemini users) | Yes (`~/.gemini/config/mcp_config.json`, workspace `.agents/mcp_config.json`) | Yes — explicitly no legacy HTTP+SSE | OAuth 2.0 + PKCE (CIMD/DCR), custom headers | `mcpServers` map | Documented but untested |
| Grok (xAI consumer app) | Cloud-side stdio for Grok Bot plugins only; local stdio only via documented third-party tunneling (ngrok/Cloudflare) | Yes — server must be reachable on the public internet | OAuth 2.1 + PKCE, bearer, custom headers | grok.com/connectors → Custom MCP | Documented but untested |
| Grok (xAI API) | No | Yes (plus legacy SSE) | Authorization token + headers | API request payload | Documented but untested |
| Cursor (docs now published as Grok Build) | Yes (`~/.cursor/mcp.json` global, `.cursor/mcp.json` project) | Yes | OAuth + PKCE (DCR or static `auth`), headers, env interpolation | `mcpServers` map | Documented but untested |
| Visual Studio Code + GitHub Copilot | Yes (`.vscode/mcp.json` with `servers` + `inputs`; `~/.copilot/mcp-config.json` portable format) | Yes (`type: "http"`; SSE fallback) | OAuth, secret-storage inputs, env refs | MCP: Add Server command | Documented but untested; 128-tool per-request cap documented by Microsoft |
| Windsurf / Devin Desktop (Windsurf became Devin Desktop in June 2026; legacy paths still read) | Yes (`%AppData%\devin\mcp_config.json`; legacy `~/.codeium/windsurf/mcp_config.json`) | Yes (`serverUrl` + headers; OAuth for remote only) | OAuth (remote), headers, env | Settings → Tools → Add Server | Documented but untested |
| JetBrains IDEs (AI Assistant 2025.1+) | Yes (Settings → Tools → AI Assistant → MCP; Import from Claude) | Yes (plus legacy SSE) | Not documented | Settings UI JSON | Documented but untested |
| Zed | Yes (`context_servers` in settings.json) | Yes | Headers or MCP OAuth | settings.json | Documented but untested |
| Cline / Roo Code (VS Code extensions) | Yes (`~/.cline/data/settings/cline_mcp_settings.json`) | Yes (`streamableHttp`) | Headers, OAuth wizard | Extension UI | Documented but untested |
| LibreChat / Open WebUI | Yes (admin `mcpServers` in `librechat.yaml`); Open WebUI's documented path is the `mcpo` OpenAPI proxy | Yes | OAuth / admin config | Admin UI | Documented but untested |
| Clients with only platform-proprietary plugins and no custom MCP support | — | — | — | — | Unsupported |

## Practical configuration notes

- The stdio server command is `python -m fl_studio_mcp serve` from an installed package (console alias `flmcp`). Windows clients that shell out through `npx` wrappers are irrelevant here: a direct interpreter command avoids the historical `cmd /c npx` quoting problems.
- Every local client should run the server as the same OS user as FL Studio; the file-RPC bridge directory is per-user and never shared.
- Client tool caps are mostly context-driven; the only hard documented cap found is VS Code Copilot's 128 tools per request. The project exposes 14 compact tools by default and an `all` toolset of 255 flat tools; compact is the recommended exposure for constrained clients.
- Remote HTTP (once implemented) will require OAuth 2.1 with protected-resource metadata, audience-bound tokens and no token passthrough, per the MCP authorization specification. The existing Secure MCP Tunnel keeps working unchanged and remains the supported remote path for ChatGPT.
- Do not configure one tunnel identity for multiple purposes: the FL Studio Plugin Pro tunnel is separate from any other tunnel by design.

## Sources (accessed 2026-12-19)

- MCP specification and SDK: modelcontextprotocol.io (current revision 2026-07-28), github.com/modelcontextprotocol/python-sdk (mcp 2.x, MCPServer), MCP Registry preview
- OpenAI: learn.chatgpt.com/docs/extend/mcp, developers.openai.com/api/docs/guides/secure-mcp-tunnels, github.com/openai/codex
- Anthropic: code.claude.com/docs/en/mcp, support.claude.com custom connectors article
- Google: github.com/google-gemini/gemini-cli MCP docs, antigravity.google/docs/mcp
- xAI: docs.grok.com (remote MCP tools, connectors, custom MCP tunneling, Grok Bot MCP, Grok Build/Cursor docs)
- Microsoft: code.visualstudio.com MCP configuration reference and Copilot MCP docs, github.com/microsoft/mcp Fabric troubleshooting (128-tool cap)
- Cognition/Devin: docs.devin.ai (Cascade MCP, Devin Desktop FAQ); JetBrains: jetbrains.com/help/ai-assistant/mcp.html; zed.dev/docs/ai/mcp; docs.cline.bot; docs.roocode.com; librechat.ai; docs.openwebui.com
