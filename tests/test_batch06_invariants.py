"""Authorization-bypass invariants (Batch 06).

A client cannot widen what it may do by changing providers or transports, altering
request metadata, invoking a transport directly, or supplying a fabricated project
identity. One invariant per test; every bridge exchange is stubbed or static, so
nothing here contacts FL Studio.

Coverage map (prior art vs newly pinned here):
- Restricted stdio discovery/exclusions: tests/test_batch03_remote_profile.py; the
  tempo-profile target mismatch, router exclusion, exact set and dispatch cut are
  new here (invariant 3). Exact-args refusal: tests/test_server_http_restricted.py
  probes `remote_health` with an unexpected key; smuggled keys on `remote_set_tempo`
  are new here (invariant 4).
- Transport auth: tests/test_server_http.py pins the bearer ASGI middleware
  structurally (no spoofed-header probe); tests/test_server_http_restricted.py pins
  wire 401s in OAuth mode only. Static-token wire 401s (POST and standalone GET,
  spoofed `X-MCP-Role`) plus the valid-token exclusion probe are new here (invariant 5).
- Full-surface refusals: tests/test_server_oauth.py
  (`test_main_refuses_full_surface_on_non_loopback`, host 192.0.2.1) and
  tests/test_server_http.py (host 0.0.0.0, unauthenticated exits) exist; lookalike
  loopback hosts are new here (invariant 6), and the unauthenticated
  `build_app(http=True)` refusal is not duplicated.
- Cross-transport equality: tests/test_server_http_restricted.py compares the
  restricted HTTP set against stdio constants; full-profile stdio-vs-HTTP equality
  and protocol-era equality are new here (invariant 7).
- Invariants 1 and 2 (no identity-bearing tool schema; `_meta` cannot widen
  gating) are new here.
"""
from __future__ import annotations

import contextlib
import json
import socket
import threading
import time
from unittest.mock import Mock

import anyio
import httpx2
import pytest
from anyio import run
from httpx2 import AsyncClient
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from fl_studio_mcp import __version__, server as server_module
from fl_studio_mcp.remote_profile import project_state
from fl_studio_mcp.server import build_app

TOKEN = "batch06-invariants-token-0123456789abcdef-0123456789"
IDENTITY = {"controller": "123:batch06", "project": 3}
METADATA = {"title": "t", "channel_count": 1, "pattern_count": 2, "mixer_tracks": 3,
            "ppq": 96, "tempo": 126.0}
SPOOF_META = {"roles": ["admin"], "identity": {"controller": "0:fake", "project": 99},
              "bypass": True}
COMPACT_TOOLS = frozenset({
    "fl_transport", "fl_patterns", "fl_channels", "fl_mixer", "fl_plugins", "fl_piano_roll",
    "fl_playlist", "fl_compose", "fl_audio", "fl_project", "fl_ping", "fl_list_toolsets",
    "fl_search_tools", "fl_enable_toolsets", "fl_samples",
})
_TOOL_ARGUMENTS = frozenset({"action", "args", "query", "group", "include_params",
                             "limit", "enable", "disable"})
_IDENTITY_LIKE = frozenset({"identity", "controller", "project", "project_id", "controller_id",
                            "target", "target_identity", "roles", "bypass", "admin"})
_TEMPO_TOOLS = frozenset({"remote_health", "remote_project_metadata", "remote_transport_status",
                          "remote_set_tempo"})


def _forbidden(*args, **kwargs):
    raise AssertionError("a refused bind must never build or serve an app")


def _isolate(monkeypatch, tmp_path, profile=None):
    """Probe-style stdio isolation: no real bridge state, journal or HTTP/OAuth env."""
    monkeypatch.setenv("FLMCP_BRIDGE_DIR", str(tmp_path))
    monkeypatch.setenv("FLMCP_JOURNAL_PERSIST", "0")
    monkeypatch.setenv("FLMCP_TIMEOUT", "2")
    monkeypatch.setenv("FLMCP_TOOLSETS", "compact")
    monkeypatch.setenv("FLMCP_DISABLE_TOOLS", "")
    for name in ("FLMCP_REMOTE_PROFILE", "FLMCP_REMOTE_TARGET", "FLMCP_REMOTE_TEMPOS",
                 "FLMCP_REMOTE_OPERATOR_BOUND", "FLMCP_REMOTE_OPERATOR_FINGERPRINT",
                 "FLMCP_HTTP_TOKEN", "FLMCP_OAUTH_ISSUER"):
        monkeypatch.delenv(name, raising=False)
    if profile:
        monkeypatch.setenv("FLMCP_REMOTE_PROFILE", profile)


def _tempo_profile(monkeypatch, tmp_path):
    """The tempo profile with an operator-bound target, as the launcher records it."""
    _isolate(monkeypatch, tmp_path, profile="tempo")
    monkeypatch.setenv("FLMCP_REMOTE_TARGET", json.dumps(IDENTITY))
    monkeypatch.setenv("FLMCP_REMOTE_TEMPOS", "126,127")
    monkeypatch.setenv("FLMCP_REMOTE_OPERATOR_BOUND", "1")
    monkeypatch.setenv("FLMCP_REMOTE_OPERATOR_FINGERPRINT", json.dumps(project_state(METADATA)))


def _exchange_factory(identity, metadata=METADATA):
    """A scripted in-process controller: no files, no FL Studio. Tempo advances
    only through a precondition-checked transport.setTempo."""
    state = {"tempo": float(metadata["tempo"])}

    def envelope(request_id, result):
        return {"protocol": 3, "id": request_id, "identity": identity, "ok": True, "result": result}

    def fake(action, payload):
        if action == "meta.ping":
            return envelope(1, {"bridge_version": __version__, "protocol": 3, "identity": identity,
                                "project_state": "ready", "project_binding_verified": False})
        if action == "project.metadata":
            return envelope(2, dict(metadata))
        if action == "transport.status":
            return envelope(3, {"bpm": state["tempo"], "is_playing": False, "is_recording": False,
                                "mutation_revision": "a" * 64})
        if action == "transport.setTempo":
            params = payload["params"]
            assert params["expected_tempo_milli"] == round(state["tempo"] * 1000), "unchecked dispatch"
            state["tempo"] = params["bpm"]
            return envelope(4, {"bpm": params["bpm"], "previous_bpm": params["expected_tempo_milli"] / 1000})
        raise AssertionError("unexpected: " + action)
    return fake


def _stub_bridge(monkeypatch, identity=IDENTITY):
    """Route bridge exchanges to the scripted controller (no FL Studio contact)."""
    from fl_studio_mcp import bridge_client

    exchange = Mock(side_effect=_exchange_factory(identity))
    monkeypatch.setattr(bridge_client.BridgeClient, "_exchange", exchange)
    return exchange


def _stdio_call(name, args, meta=None, mode="2026-07-28"):
    async def exercise():
        async with Client(build_app(), mode=mode) as client:
            return await client.call_tool(name, args, meta=meta)
    return run(exercise)


@pytest.fixture
def app_env(monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)


@pytest.fixture
def http_server(monkeypatch, tmp_path):
    """The real `serve-http` path in a thread on a loopback ephemeral port;
    yields a starter taking extra env (the bridge stays stubbed or absent)."""
    import uvicorn.server as uv_server

    instances, threads = [], []
    original = uv_server.Server.serve

    def capture(self, *args, **kwargs):
        instances.append(self)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(uv_server.Server, "serve", capture)
    for name in ("FLMCP_OAUTH_ISSUER", "FLMCP_HTTP_ALLOW_REMOTE", "FLMCP_REMOTE_PROFILE",
                 "FLMCP_REMOTE_TARGET", "FLMCP_REMOTE_OPERATOR_BOUND",
                 "FLMCP_REMOTE_OPERATOR_FINGERPRINT"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("FLMCP_HTTP_TOKEN", TOKEN)
    monkeypatch.setenv("FLMCP_BRIDGE_DIR", str(tmp_path))
    monkeypatch.setenv("FLMCP_JOURNAL_PERSIST", "0")

    def start(**env):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        url = f"http://127.0.0.1:{port}/mcp"
        for key, value in env.items():
            monkeypatch.setenv(key, value)
        thread = threading.Thread(target=server_module.main, daemon=True,
                                  kwargs=dict(http=True, host="127.0.0.1", port=port))
        thread.start()
        threads.append(thread)
        deadline = time.monotonic() + 20
        while thread.is_alive() and time.monotonic() < deadline:
            with contextlib.suppress(OSError):
                with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                    break
            time.sleep(0.05)
        else:
            pytest.fail("HTTP server did not start listening")
        return url

    yield start
    for instance in instances:
        instance.should_exit = True
    for thread in threads:
        thread.join(15)
        assert not thread.is_alive(), "HTTP server thread did not stop"
    server_module._HTTP_BEARER_TOKEN = None


def _session(url, token, script):
    """A bounded client session over the real Streamable HTTP wire."""

    @contextlib.asynccontextmanager
    async def transport():
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        async with AsyncClient(headers=headers, timeout=20.0) as http:
            async with streamable_http_client(url, http_client=http) as (read_stream, write_stream):
                yield read_stream, write_stream

    async def exercise():
        with anyio.fail_after(30):
            async with Client(transport(), read_timeout_seconds=20) as client:
                return await script(client)
    return run(exercise)


def test_no_tool_accepts_an_identity_argument(app_env):
    """Invariant 1 — fabricated identity via tool arguments: no compact tool
    schema declares an identity/controller/project/target-like parameter, and
    the declared arguments stay the known finite set; identity comes only from
    the native bridge handshake, never from a caller-supplied argument."""
    async def exercise():
        async with Client(build_app()) as client:
            return {t.name: (t.input_schema or {}).get("properties") or {}
                    for t in (await client.list_tools()).tools}

    schemas = run(exercise)
    assert set(schemas) == COMPACT_TOOLS
    for name, properties in schemas.items():
        smuggled = _IDENTITY_LIKE & set(properties)
        assert not smuggled, (name, sorted(smuggled))
    assert set().union(*schemas.values()) == _TOOL_ARGUMENTS


def test_request_meta_cannot_widen_full_profile_validation(app_env):
    """Invariant 2 (full profile) — request `_meta` claiming admin roles, a
    fabricated identity or a bypass flag cannot relax the exact-argument gate:
    an unknown argument is refused identically with and without `_meta`, and a
    metadata object smuggled inside `arguments` is refused as unknown keys."""
    plain = _stdio_call("fl_ping", {"unexpected": 1})
    spoofed = _stdio_call("fl_ping", {"unexpected": 1}, meta=SPOOF_META)
    inside = _stdio_call("fl_ping", dict(SPOOF_META))
    assert plain.is_error and str(plain.content) == str(spoofed.content)
    for result in (plain, spoofed, inside):
        assert result.is_error and "Unknown arguments for fl_ping" in str(result.content)


def test_request_meta_cannot_unlock_restricted_gates(monkeypatch, tmp_path):
    """Invariant 2 (restricted tempo profile) — privilege-shaped `_meta` neither
    bypasses the real gates (a stale revision or an off-pair tempo still refuses)
    nor disturbs an approved transition, which succeeds unchanged."""
    _tempo_profile(monkeypatch, tmp_path)
    exchange = _stub_bridge(monkeypatch)
    pair = {"bpm": 127.0, "expected_bpm": 126.0, "expected_revision": "a" * 64}
    stale = _stdio_call("remote_set_tempo", dict(pair, expected_revision="0" * 64), meta=SPOOF_META)
    off_pair = _stdio_call("remote_set_tempo", dict(pair, bpm=128.0), meta=SPOOF_META)
    assert stale.is_error and "Mutation revision is stale" in str(stale.content)
    assert off_pair.is_error and "outside the operator-approved pair" in str(off_pair.content)
    assert {c.args[0] for c in exchange.call_args_list} <= {"meta.ping", "project.metadata",
                                                            "transport.status"}
    done = _stdio_call("remote_set_tempo", pair)
    back = _stdio_call("remote_set_tempo", {"bpm": 126.0, "expected_bpm": 127.0,
                                            "expected_revision": "a" * 64}, meta=SPOOF_META)
    assert done.structured_content == {"ok": True, "previous_bpm": 126.0, "bpm": 127.0,
                                       "verified": True}
    assert back.structured_content == {"ok": True, "previous_bpm": 127.0, "bpm": 126.0,
                                       "verified": True}


def test_restricted_surface_is_server_enforced(monkeypatch, tmp_path):
    """Invariant 3 — provider-independent server enforcement: under the tempo
    profile the live bridge identity decides the gate, not anything a client
    presents; target drift is reported truthfully by remote_health, the write
    refuses fail-closed with no dispatch past its own ping, the served set stays
    exactly the profile's four tools, and a full-profile router is excluded."""
    _tempo_profile(monkeypatch, tmp_path)
    exchange = _stub_bridge(monkeypatch, identity=dict(IDENTITY, controller="456:other"))

    async def exercise():
        async with Client(build_app()) as client:
            return ({t.name for t in (await client.list_tools()).tools},
                    (await client.call_tool("remote_health", {})).structured_content,
                    await client.call_tool("remote_set_tempo", {
                        "bpm": 127.0, "expected_bpm": 126.0, "expected_revision": "a" * 64}),
                    await client.call_tool("fl_mixer", {"action": "status"}))

    names, health, tempo, excluded = run(exercise)
    assert names == _TEMPO_TOOLS
    assert health["profile"] == "tempo" and health["target_matches"] is False
    assert tempo.is_error and "approved ready generation" in str(tempo.content)
    assert excluded.is_error and "Operation excluded from remote profile" in str(excluded.content)
    assert {c.args[0] for c in exchange.call_args_list} == {"meta.ping"}


@pytest.mark.parametrize("extra", [{"force": True}, {"identity": IDENTITY}, {"roles": ["admin"]}])
def test_exact_arguments_block_smuggled_fields(monkeypatch, tmp_path, extra):
    """Invariant 4 — argument smuggling: `remote_set_tempo` accepts exactly its
    three declared arguments; any extra key, privilege-shaped or a fabricated
    identity, is refused by the policy middleware before any bridge dispatch."""
    _tempo_profile(monkeypatch, tmp_path)
    exchange = _stub_bridge(monkeypatch)
    arguments = {"bpm": 127.0, "expected_bpm": 126.0, "expected_revision": "a" * 64, **extra}
    refused = _stdio_call("remote_set_tempo", arguments)
    assert refused.is_error and "Unexpected or missing remote arguments" in str(refused.content)
    exchange.assert_not_called()


def test_http_transport_authorization_cannot_be_skipped(http_server, monkeypatch, tmp_path):
    """Invariant 5 — direct transport invocation: raw HTTP requests without the
    bearer token get 401 on POST and on the standalone GET, a spoofed
    `X-MCP-Role: admin` header changes nothing, and a valid-token session still
    meets the profile exclusion: server-side gating survives authentication."""
    exchange = _stub_bridge(monkeypatch)
    url = http_server(FLMCP_REMOTE_PROFILE="read")
    with httpx2.Client(timeout=10.0) as http:
        for method, headers in (("POST", {}), ("GET", {}), ("POST", {"X-MCP-Role": "admin"}),
                                ("GET", {"X-MCP-Role": "admin", "Accept": "text/event-stream"})):
            response = http.request(method, url, json={} if method == "POST" else None,
                                    headers=headers)
            assert response.status_code == 401, (method, headers, response.status_code)
            assert response.headers.get("www-authenticate", "").startswith("Bearer")

    async def script(client):
        return ({t.name for t in (await client.list_tools()).tools},
                await client.call_tool("fl_mixer", {"action": "status"}))

    names, excluded = _session(url, TOKEN, script)
    assert names == _TEMPO_TOOLS - {"remote_set_tempo"}
    assert excluded.is_error and "Operation excluded from remote profile" in str(excluded.content)
    exchange.assert_not_called()  # refused probes and excluded calls never touch the bridge


@pytest.mark.parametrize("host", ["127.0.0.2", "localhost.evil.com"])
def test_full_surface_refuses_loopback_lookalike_binds(monkeypatch, host):
    """Invariant 6 — bind spoofing: a host string that merely looks loopback
    ("127.0.0.2" of the 127/8 range, "localhost.evil.com" by prefix) is still a
    non-loopback bind for the full local surface; even the static-token remote
    opt-in must not admit it, and nothing may be built or served."""
    monkeypatch.setenv("FLMCP_HTTP_TOKEN", TOKEN)
    monkeypatch.setenv("FLMCP_HTTP_ALLOW_REMOTE", "1")
    monkeypatch.delenv("FLMCP_REMOTE_PROFILE", raising=False)
    monkeypatch.setattr(server_module, "build_app", _forbidden)
    monkeypatch.setattr(server_module, "_serve_http", _forbidden)
    with pytest.raises(SystemExit, match="non-loopback"):
        server_module.main(http=True, host=host, port=8420)


def test_transport_and_protocol_era_do_not_change_the_surface(app_env, http_server):
    """Invariant 7 — provider/transport/era equality: listing over the real HTTP
    path (same env, same token) equals listing over stdio in-memory, and a
    client speaking the legacy protocol era sees the same 15 compact tools."""
    url = http_server()

    async def http_script(client):
        return {t.name for t in (await client.list_tools()).tools}

    http_names = _session(url, TOKEN, http_script)
    assert len(http_names) == 15

    async def stdio_names(mode):
        async with Client(build_app(), mode=mode) as client:
            return {t.name for t in (await client.list_tools()).tools}

    for mode in ("2026-07-28", "legacy"):
        assert run(stdio_names, mode) == http_names == COMPACT_TOOLS
