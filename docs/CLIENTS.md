# Per-client setup guides

Verified per-client setup for FL Studio Plugin Pro. Every value below is a placeholder: replace `<your-...>` with your own local paths and identifiers, and never copy another user's tunnel ID, account or credentials. For the full client matrix and per-row classification, see [COMPATIBILITY.md](COMPATIBILITY.md); for multi-client concurrency semantics, see [BATCH06.md](BATCH06.md).

Server entry points used here:

- Local stdio: `python -m fl_studio_mcp serve` from an installed package (console alias `flmcp`).
- Remote profiles over Streamable HTTP (`full` default since 2026-12-26; `read`/`tempo` restricted opt-ins): `flmcp serve-http`.
- ChatGPT: the dedicated official Secure MCP Tunnel launcher (below).

Prerequisites for every client: FL Studio running with the fLMCP Bridge controller script enabled, the package installed in a project virtual environment, and the client running as the same OS user as FL Studio.

## ZCode

**Requirements:** ZCode CLI; the project venv with `fl_studio_mcp` installed.

**Configuration:** add the server under the top-level `mcp` object's `servers` map in your user-scope `%USERPROFILE%\.zcode\cli\config.json`:

```json
{
  "mcp": {
    "servers": {
      "flstudio": {
        "type": "stdio",
        "command": "<your-project>\\.venv\\Scripts\\python.exe",
        "args": ["-I", "-m", "fl_studio_mcp", "serve"],
        "env": {"PYTHONUTF8": "1"}
      }
    }
  }
}
```

The server auto-connects at session start; tools appear as `mcp__flstudio__*`. By default the server runs `FLMCP_TOOLSETS=compact`: 15 tools (4 discovery tools and 11 domain routers covering the 268-capability catalog). Add `FLMCP_TOOLSETS=all` to `env` only if the client's context window allows the 268 flat tools.

**Windows notes:** double the backslashes in `command` (or use forward slashes); `-I` runs the interpreter in isolated mode. Restart the ZCode session after editing the config.

**Verified:** a ten-stage end-to-end workflow (discovery, live native status, reversible edit with readback and restoration, invalid-request rejection) — `evidence/batch05/zcode-e2e-verification-20261219.json`.

**Limitations:** compact exposure is deliberate; the flat catalog is opt-in. Without FL Studio, tools return truthful offline state.

## Claude Desktop

**Requirements:** Claude Desktop (Microsoft Store build or classic installer); the same server prerequisites as above.

**Configuration (Microsoft Store build — critical Windows note):** the Store build reads its config from `%LOCALAPPDATA%\Claude-Data\<profile-folder>\claude_desktop_config.json`, **not** `%APPDATA%\Claude`. The old MSIX-virtualized `%APPDATA%` path is tombstoned when the app updates (an update may leave a transient `.user-data-left` marker in the old folder), and the in-app "Edit Config" button may still open the dead path. The profile-folder name is machine-specific; locate the folder that contains `claude_desktop_config.json` under `%LOCALAPPDATA%\Claude-Data\` and edit that file:

```json
{
  "mcpServers": {
    "flstudio": {
      "command": "<your-project>\\.venv\\Scripts\\python.exe",
      "args": ["-I", "-m", "fl_studio_mcp", "serve"],
      "env": {"PYTHONUTF8": "1"}
    }
  }
}
```

**Windows notes:** fully quit the app from the system tray, then relaunch, or the server entry is not reloaded. The classic installer build uses the same `mcpServers` schema in `%APPDATA%\Claude\claude_desktop_config.json`.

**Verified:** a model-directed expanded editing workflow (score read and tempo round trip), independently confirmed against fresh native readback — `evidence/batch05/claude-desktop-editing-20261219.json`.

**Limitations:** each Claude Desktop session spawns its own stdio server process; concurrent edits from several clients coordinate through the bridge receipt and mutation revision (BATCH06.md).

## ChatGPT (official Secure MCP Tunnel)

**Requirements:** your own authorized OpenAI Platform organization/workspace with tunnel eligibility, your own dedicated tunnel ID and least-privilege runtime key (never share a tunnel or credential between users), and the official `tunnel-client` binary with its published release digest verified. The launcher is Windows-only. See [BATCH03.md](BATCH03.md) for the full provisioning and qualification record.

**Configuration:**

1. Provision the dedicated tunnel and runtime key in your own account ([tunnel settings](https://platform.openai.com/settings/organization/tunnels), [runtime API keys](https://platform.openai.com/settings/organization/api-keys)), and register a private developer-mode connector in ChatGPT pointed at the tunnel. Enter the key only at the local masked prompt.
2. Start the launcher for unbound read-only discovery:

```powershell
python -m fl_studio_mcp.tunnel_launch --client "<path-to-your-tunnel-client.exe>" --tunnel-id "<your-tunnel-id>"
```

3. Project binding is fail-closed. Read the current generation locally and confirm the intended project in FL Studio yourself, then re-run the launcher with explicit operator approval:

```powershell
python -c "import json; from fl_studio_mcp.bridge_client import BridgeClient; p=BridgeClient().ping(); print(json.dumps(p['identity']))"
python -m fl_studio_mcp.tunnel_launch --client "<path-to-your-tunnel-client.exe>" --tunnel-id "<your-tunnel-id>" --target "<identity-json>" --operator-approve-target
```

4. Optional tempo profile: add `--profile tempo --tempos "<approved-bpm-1>,<approved-bpm-2>"` (two distinct BPM values you approve locally). The pair is a policy decision, not a product default. In practice prefer `flmcp start`, which automates this whole sequence for the restricted profiles — identity derivation from the bridge, approval capture on first use and after a same-project FL restart, protected credential storage, readiness gating, and automatic recovery of the supervised runtime; the raw launcher command above is the manual equivalent. Since 2026-12-26 `flmcp start` defaults to the `full` profile (the complete local surface over the authenticated tunnel, no approval capture needed); pass `--profile read` or `--profile tempo` explicitly for the restricted flow described here.
5. HTTP alternative: `flmcp approve-remote-target --profile tempo --tempos "<approved-bpm-1>,<approved-bpm-2>" --operator-approve-target` applies the same checks and prints the `FLMCP_REMOTE_*` variables for `flmcp serve-http`, which additionally requires `FLMCP_OAUTH_ISSUER` or a loopback `FLMCP_HTTP_TOKEN` (minimum 32 characters).

The restricted profiles expose `remote_health`, `remote_project_metadata` and `remote_transport_status` (read), plus `remote_set_tempo` in the tempo profile — no capture, playback or recording control, filesystem, raw RPC or dynamic tool selection. The default `full` profile serves the complete local surface instead, with the same fail-closed receipts and a persisted action journal.

**Verified:** restricted health checks (exactly the intended tools discovered, health fields, exclusion refusals) — `evidence/batch05/chatgpt-restricted-health-20261219.jsonl`; concurrent-session rounds with actual remote writes against two other local clients on 2026-12-20 — `evidence/batch05/concurrent-three-clients-20261220.jsonl`. A stale-revision refusal on `remote_set_tempo` is expected, not a fault: a peer write landed between your read and your call. Re-read `remote_transport_status` and copy the fresh `mutation_revision`; never refresh the revision to retry an uncertain mutation.

**Limitations:** the read profile without an approved target reports health only; tempo changes are restricted to the approved pair on an idle transport; independent-user installations on other platforms are not yet qualified.

## Other clients

- MCP Inspector CLI — verified only as a test harness: `tools/list` against the stdio server returned the expected catalog (`evidence/batch05/inspector-tools-list-20261219.json`). This is a harness check, not a user-facing qualification.
- Everything else (Claude Code, Codex CLI/app, ChatGPT desktop via the Codex config, Grok, Cursor/Grok Build, Windsurf/Devin Desktop, JetBrains IDEs, Zed, Cline/Roo Code, LibreChat/Open WebUI): documented connection patterns in the [COMPATIBILITY.md](COMPATIBILITY.md) matrix, but **not qualified against this project**. Do not extrapolate from the verified rows above; each client needs its own live qualification before it gets a guide here.

## Common rules

- Run every local client as the same OS user as FL Studio; the file-RPC bridge directory is per-user and never shared across accounts.
- Keep exactly one runtime per tunnel identity: the official protocol allows a single active instance, and the duplicate-start guard refuses a second launch.
- Never share credentials: each user provisions their own tunnel and runtime key; enrollment happens at a local masked prompt, and storage is encrypted per product, tunnel ID and Windows account.
- The HTTP server refuses to start without authentication: a static bearer token (`FLMCP_HTTP_TOKEN`, minimum 32 characters) or an OAuth 2.1 issuer (`FLMCP_OAUTH_ISSUER`); authentication is enforced on every method and path.
- Non-loopback HTTP binds require authentication and a profile: `full` (default for the tunnel) serves the complete local surface; `read`/`tempo` serve the restricted profiles. Without a profile, a non-loopback bind is refused.
