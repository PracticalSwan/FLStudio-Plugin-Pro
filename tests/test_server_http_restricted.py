"""Restricted remote profile over a real Streamable HTTP socket.

The HTTP surface must be exactly the dedicated tunnel's stdio surface: the same
tool names, exclusions, target gate and approval fingerprint, and it must never
answer without the configured credential. The real `serve-http` entry point runs
in-process on a loopback ephemeral port; the bridge is stubbed or absent so
nothing can reach FL Studio.
"""
from __future__ import annotations

import contextlib
import json
import socket
import threading
import time
from unittest.mock import Mock

import anyio
import pytest
from anyio import run
from httpx2 import AsyncClient
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from fl_studio_mcp import __version__, server as server_module

TOKEN = "restricted-http-test-token-0123456789abcdef-0123456789"
IDENTITY = {"controller": "123:http", "project": 3}
METADATA = {"title": "t", "channel_count": 1, "pattern_count": 2, "mixer_tracks": 3,
            "ppq": 96, "tempo": 126.0}
_READ_TOOLS = {"remote_health", "remote_project_metadata", "remote_transport_status"}
_EXCLUDED = [
    ("remote_set_tempo", {"bpm": 127.0, "expected_bpm": 126.0, "expected_revision": "a" * 64}),
    ("fl_enable_toolsets", {"enable": ["all"]}),
    ("fl_call_raw", {"action": "transport.record"}),
    ("fl_batch", {"actions": [{"action": "transport.start"}]}),
    ("fl_ping", {}),
    ("project_save", {}),
]


def _exchange_factory(metadata=METADATA, identity=IDENTITY):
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


@pytest.fixture
def stub_bridge(monkeypatch):
    """Route bridge exchanges to a scripted controller (no files, no FL Studio)."""
    from fl_studio_mcp import bridge_client

    def install(metadata=METADATA, identity=IDENTITY):
        exchange = Mock(side_effect=_exchange_factory(metadata, identity))
        monkeypatch.setattr(bridge_client.BridgeClient, "_exchange", exchange)
        return exchange
    return install


@pytest.fixture
def http_server(monkeypatch, tmp_path):
    """Start the real `serve-http` path in a thread; yields a starter returning the URL."""
    import uvicorn.server as uv_server

    instances, threads = [], []
    original = uv_server.Server.serve

    def capture(self, *args, **kwargs):
        instances.append(self)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(uv_server.Server, "serve", capture)
    for name in ("FLMCP_OAUTH_ISSUER", "FLMCP_HTTP_ALLOW_REMOTE", "FLMCP_REMOTE_PROFILE",
                 "FLMCP_REMOTE_TARGET", "FLMCP_REMOTE_OPERATOR_BOUND", "FLMCP_REMOTE_OPERATOR_FINGERPRINT"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("FLMCP_HTTP_TOKEN", TOKEN)
    monkeypatch.setenv("FLMCP_BRIDGE_DIR", str(tmp_path))
    monkeypatch.setenv("FLMCP_JOURNAL_PERSIST", "0")

    def start(**env):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        url = f"http://127.0.0.1:{port}/mcp"
        for key, value in env.items():  # a callable receives the server URL
            monkeypatch.setenv(key, value(url) if callable(value) else value)
        thread = threading.Thread(target=server_module.main, daemon=True,
                                  kwargs=dict(http=True, host="127.0.0.1", port=port))
        thread.start()
        threads.append(thread)
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline and thread.is_alive():
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                    break
            except OSError:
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


@contextlib.asynccontextmanager
async def _transport(url, token):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    async with AsyncClient(headers=headers, timeout=20.0) as http:
        async with streamable_http_client(url, http_client=http) as (read_stream, write_stream):
            yield read_stream, write_stream


def _session(url, token, script):
    async def exercise():
        async with Client(_transport(url, token), read_timeout_seconds=20) as client:
            return await script(client)
    return run(exercise)


def _list(client):
    return client.list_tools()


def _call(name, args):
    async def script(client):
        return await client.call_tool(name, args)
    return script


def _three_clients(url):
    async def exercise():
        found = []

        async def one(index):
            async with Client(_transport(url, TOKEN), read_timeout_seconds=20) as client:
                found.append((index, {t.name for t in (await client.list_tools()).tools}))

        async with anyio.create_task_group() as group:
            for index in range(3):
                group.start_soon(one, index)
        return found
    return run(exercise)


def test_http_surface_is_the_restricted_profile_and_needs_the_token(http_server, stub_bridge):
    url = http_server(FLMCP_REMOTE_PROFILE="read")
    stub_bridge()
    for token in (None, "wrong-token"):
        with pytest.raises(Exception):
            _session(url, token, _list)

    async def script(client):
        results = {}
        for name, args in [*_EXCLUDED, ("remote_health", {"unexpected": 1}),
                           ("remote_project_metadata", {}), ("remote_transport_status", {})]:
            result = await client.call_tool(name, args)
            results[f"{name}:{sorted(args)}"] = (result.is_error, str(result.content)[:300])
        with pytest.raises(Exception):
            await client.read_resource("fl://playlist")
        return ({t.name for t in (await client.list_tools()).tools},
                list((await client.list_resources()).resources),
                list((await client.list_prompts()).prompts), results,
                (await client.call_tool("remote_health", {})).structured_content)

    names, resources, prompts, results, health = _session(url, TOKEN, script)
    concurrent = _three_clients(url)
    assert names == _READ_TOOLS
    assert len(concurrent) == 3 and all(found == _READ_TOOLS for _, found in concurrent)
    assert not resources and not prompts
    assert health == {"online": True, "build": __version__, "matching_build": True,
                      "target_matches": False, "project_binding_verified": False,
                      "operator_bound": False, "approval_state_matches": None,
                      "project_ready": True, "profile": "read"}
    assert "Unexpected or missing remote arguments" in results.pop("remote_health:['unexpected']")[1]
    for name, args in _EXCLUDED:
        is_error, text = results.pop(f"{name}:{sorted(args)}")
        assert is_error and "Operation excluded from remote profile" in text, (name, text)
    for name in ("remote_project_metadata", "remote_transport_status"):
        is_error, text = results.pop(f"{name}:[]")
        assert is_error and "approved ready generation" in text, (name, text)  # no approved target
    assert not results


def test_http_target_gate_and_approval_fingerprint(http_server, stub_bridge):
    """Operator binding works over HTTP exactly as over stdio, including refusal
    when a same-process project transition keeps the controller generation."""
    from fl_studio_mcp.remote_profile import project_state

    url = http_server(FLMCP_REMOTE_PROFILE="read", FLMCP_REMOTE_TARGET=json.dumps(IDENTITY),
                      FLMCP_REMOTE_OPERATOR_BOUND="1",
                      FLMCP_REMOTE_OPERATOR_FINGERPRINT=json.dumps(project_state(METADATA)))
    exchange = stub_bridge()
    read = _session(url, TOKEN, _call("remote_project_metadata", {}))
    assert not read.is_error, str(read.content)[:200]
    assert read.structured_content == {"title": "t", "channel_count": 1, "pattern_count": 2,
                                       "mixer_tracks": 3, "tempo": 126.0}
    status = _session(url, TOKEN, _call("remote_transport_status", {}))
    assert not status.is_error and status.structured_content["bpm"] == 126.0
    health = _session(url, TOKEN, _call("remote_health", {})).structured_content
    assert health["operator_bound"] is True and health["target_matches"] is True
    assert health["approval_state_matches"] is True
    assert {call.args[0] for call in exchange.call_args_list} == {
        "meta.ping", "project.metadata", "transport.status"}

    # File > New / Open in the same FL process: identity unchanged, project replaced.
    drift = stub_bridge({**METADATA, "title": "Other", "ppq": 345})
    for name in ("remote_project_metadata", "remote_transport_status"):
        refused = _session(url, TOKEN, _call(name, {}))
        assert refused.is_error and "re-approval" in str(refused.content), name
    assert {call.args[0] for call in drift.call_args_list} == {"meta.ping", "project.metadata"}
    health = _session(url, TOKEN, _call("remote_health", {}))
    assert not health.is_error  # still diagnosable, and it names the reason:
    assert health.structured_content["approval_state_matches"] is False


def test_http_identity_drift_refuses_despite_operator_binding(http_server, stub_bridge):
    from fl_studio_mcp.remote_profile import project_state

    url = http_server(FLMCP_REMOTE_PROFILE="read", FLMCP_REMOTE_TARGET=json.dumps(IDENTITY),
                      FLMCP_REMOTE_OPERATOR_BOUND="1",
                      FLMCP_REMOTE_OPERATOR_FINGERPRINT=json.dumps(project_state(METADATA)))
    drift = stub_bridge(identity=dict(IDENTITY, controller="999:other-generation"))
    refused = _session(url, TOKEN, _call("remote_project_metadata", {}))
    assert refused.is_error and "approved ready generation" in str(refused.content)
    assert [call.args[0] for call in drift.call_args_list] == ["meta.ping"]


def test_http_tempo_profile_changes_tempo_only_within_the_approved_pair(http_server, stub_bridge):
    """The tempo profile adds exactly `remote_set_tempo` over HTTP; the approved
    pair, the precondition checks and the binding gate match the stdio surface."""
    from fl_studio_mcp.remote_profile import project_state

    url = http_server(FLMCP_REMOTE_PROFILE="tempo", FLMCP_REMOTE_TARGET=json.dumps(IDENTITY),
                      FLMCP_REMOTE_TEMPOS="126,127", FLMCP_REMOTE_OPERATOR_BOUND="1",
                      FLMCP_REMOTE_OPERATOR_FINGERPRINT=json.dumps(project_state(METADATA)))
    exchange = stub_bridge()

    def change(bpm, expected, revision):
        return _session(url, TOKEN, _call("remote_set_tempo", {
            "bpm": bpm, "expected_bpm": expected, "expected_revision": revision}))

    async def script(client):
        return ({t.name for t in (await client.list_tools()).tools},
                (await client.call_tool("remote_health", {})).structured_content,
                (await client.call_tool("remote_transport_status", {})).structured_content)

    names, health, status = _session(url, TOKEN, script)
    assert names == _READ_TOOLS | {"remote_set_tempo"}
    assert health["profile"] == "tempo" and health["operator_bound"] is True
    revision = status["mutation_revision"]
    assert change(128.0, 126.0, revision).is_error  # outside the approved pair
    assert change(127.0, 126.0, "0" * 64).is_error  # stale revision
    assert change(126.0, 127.0, revision).is_error  # wrong current tempo
    done = change(127.0, 126.0, revision)
    assert not done.is_error and done.structured_content == {
        "ok": True, "previous_bpm": 126.0, "bpm": 127.0, "verified": True}
    restored = change(126.0, 127.0, revision)
    assert not restored.is_error and restored.structured_content["verified"] is True
    dispatched = [call.args[0] for call in exchange.call_args_list if call.args[0] == "transport.setTempo"]
    assert dispatched == ["transport.setTempo"] * 2


def test_http_health_is_truthful_when_bridge_absent(http_server):
    """No controller: the remote health tool must fail truthfully, never report online."""
    url = http_server(FLMCP_REMOTE_PROFILE="read")
    result = _session(url, TOKEN, _call("remote_health", {}))
    assert result.is_error and "Native operation rejected or unresolved" in str(result.content)


def test_http_restricted_profile_with_oauth(http_server, stub_bridge):
    """OAuth-authenticated Streamable HTTP (the remote-exposure path) serves
    exactly the restricted profile with the same target gate and exclusions."""
    pytest.importorskip("jwt")
    pytest.importorskip("cryptography")
    import httpx2
    from oauth_authority import LocalAuthority
    from test_server_oauth_e2e import _oauth_client

    from fl_studio_mcp.remote_profile import project_state

    stub_bridge()
    with LocalAuthority(scopes_supported=["flstudio:read"]) as authority:
        url = http_server(
            FLMCP_REMOTE_PROFILE="read", FLMCP_REMOTE_TARGET=json.dumps(IDENTITY),
            FLMCP_REMOTE_OPERATOR_BOUND="1",
            FLMCP_REMOTE_OPERATOR_FINGERPRINT=json.dumps(project_state(METADATA)),
            FLMCP_OAUTH_ISSUER=authority.issuer, FLMCP_OAUTH_RESOURCE=lambda address: address,
            FLMCP_OAUTH_SCOPES="flstudio:read", FLMCP_OAUTH_JWKS_URI=authority.jwks_uri)

        async def scenario():
            async with _oauth_client(url) as client:
                names = {t.name for t in (await client.list_tools()).tools}
                metadata = await client.call_tool("remote_project_metadata", {})
                excluded = await client.call_tool("fl_call_raw", {"action": "transport.record"})
                return names, metadata, excluded

        names, metadata, excluded = run(scenario)
        assert names == _READ_TOOLS
        assert not metadata.is_error and metadata.structured_content["title"] == "t"
        assert excluded.is_error and "Operation excluded from remote profile" in str(excluded.content)
        # The token was issued for this exact resource; nothing is served without it.
        tokens = [entry for entry in authority.requests if entry["endpoint"] == "/token"]
        assert tokens and all(entry["aud"] == url for entry in tokens)
        initialize = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                      "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                                 "clientInfo": {"name": "probe", "version": "0"}}}
        with httpx2.Client(timeout=10.0) as http:
            for token in (None, f"Bearer {TOKEN}"):
                headers = {"Authorization": token} if token else {}
                for method, path in (("POST", "/mcp"), ("GET", "/mcp")):
                    response = http.request(method, url.rsplit("/", 1)[0] + path, json=initialize if method == "POST" else None,
                                            headers=headers)
                    assert response.status_code == 401, (method, path, token, response.status_code)
                    assert "resource_metadata=" in response.headers.get("www-authenticate", "")


def test_full_profile_serves_the_full_surface_over_http(http_server, stub_bridge):
    """Operator decision 2026-12-26: FLMCP_REMOTE_PROFILE=full serves the
    complete local surface over authenticated Streamable HTTP — discovery
    routers and write tools present, no restricted-app tools — and a mutating
    native action reaches the bridge instead of a remote-profile refusal."""
    exchange = stub_bridge()
    url = http_server(FLMCP_REMOTE_PROFILE="full")

    async def script(client):
        names = {t.name for t in (await client.list_tools()).tools}
        assert {"fl_ping", "fl_compose", "mixer_set_volume_db"} <= names
        assert "remote_set_tempo" not in names
        result = await client.call_tool("fl_call_raw",
                                        {"action": "meta.ping", "params": {}})
        assert not result.is_error, str(result.content)
        return names

    _session(url, TOKEN, script)
    assert exchange.call_count >= 1
    dispatched = {str(c.args[0]) for c in exchange.call_args_list if c.args}
    assert "meta.ping" in dispatched
