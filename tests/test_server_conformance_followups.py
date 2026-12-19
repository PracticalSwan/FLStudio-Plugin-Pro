"""SEP-2575 subscriptions/listen scoping and prompts/get error shapes (Batch 05).

Two conformance follow-ups pinned end to end against the real transports.

Stateless JSON Streamable HTTP cannot hold a SEP-2575 `subscriptions/listen`
stream open (the request/response pair is the whole stream), so the full server
must not serve it there: discovery over the HTTP wire must stop advertising
`resources.subscribe` and the modern listChanged flags, and a
`subscriptions/listen` request must answer -32601 "Method not found" quickly
instead of stranding the client on a silent 200 stream. Stdio keeps the default
in-process bus, checked structurally on the low-level handler map. Separately,
`prompts/get` mistakes — an unknown prompt or a missing required argument —
must surface as the protocol invalid-params error (-32602) on both protocol
eras and both transports, decided by the serialize middleware before the SDK
renders, instead of the SDK's internal error mapping (-32603 modern, code 0
legacy).
"""
from __future__ import annotations

import contextlib
import socket
import threading
import time

import anyio
import pytest
from anyio import run
from httpx2 import AsyncClient
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.exceptions import MCPError
from mcp.types import (INVALID_PARAMS, METHOD_NOT_FOUND, SubscriptionsListenRequest,
                       SubscriptionsListenRequestParams, SubscriptionsListenResult,
                       SubscriptionFilter)

from fl_studio_mcp import server as server_module
from fl_studio_mcp.server import build_app

TOKEN = "conformance-followups-http-token-0123456789abcdef-01"


@pytest.fixture
def app_env(monkeypatch, tmp_path):
    """Probe-style isolation for the in-memory full server: no real bridge state,
    no journal file and no HTTP, OAuth or remote-profile environment."""
    monkeypatch.setenv("FLMCP_BRIDGE_DIR", str(tmp_path))
    monkeypatch.setenv("FLMCP_JOURNAL_PERSIST", "0")
    monkeypatch.setenv("FLMCP_TIMEOUT", "2")
    monkeypatch.setenv("FLMCP_TOOLSETS", "compact")
    monkeypatch.setenv("FLMCP_DISABLE_TOOLS", "")
    for name in ("FLMCP_REMOTE_PROFILE", "FLMCP_HTTP_TOKEN", "FLMCP_OAUTH_ISSUER",
                 "FLMCP_OAUTH_RESOURCE"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def http_server(monkeypatch, tmp_path):
    """The real full-profile `serve-http` path in a thread on a loopback ephemeral
    port (same pattern as the restricted profile's fixture in
    test_server_http_restricted.py; the bridge is absent but prompts are static)."""
    import uvicorn.server as uv_server

    instances, threads = [], []
    original = uv_server.Server.serve

    def capture(self, *args, **kwargs):
        instances.append(self)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(uv_server.Server, "serve", capture)
    for name in ("FLMCP_OAUTH_ISSUER", "FLMCP_OAUTH_RESOURCE", "FLMCP_HTTP_ALLOW_REMOTE",
                 "FLMCP_REMOTE_PROFILE", "FLMCP_REMOTE_TARGET", "FLMCP_REMOTE_OPERATOR_BOUND",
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


def test_listen_handler_scoping_is_stdio_only(app_env):
    """The disable is scoped to the stateless HTTP build: stdio still serves the
    stream that carries change notifications, HTTP does not."""
    assert "subscriptions/listen" in build_app()._lowlevel_server._request_handlers
    assert "subscriptions/listen" not in build_app(http=True)._lowlevel_server._request_handlers


def test_http_discover_omits_subscription_capabilities(http_server):
    """Pre-fix the HTTP wire advertised `resources.subscribe` and the modern
    listChanged flags (the capability derivation keys off the served listener);
    post-fix discovery must not promise either."""
    url = http_server()

    async def script(client):
        caps = client.server_capabilities
        return (caps.resources.subscribe if caps.resources else None,
                caps.prompts.list_changed if caps.prompts else None,
                caps.tools.list_changed if caps.tools else None)

    subscribe, prompts_changed, tools_changed = _session(url, TOKEN, script)
    assert not subscribe, subscribe
    assert not prompts_changed and not tools_changed


def test_http_subscriptions_listen_answers_method_not_found(http_server):
    """Pre-fix the served listener held the stateless stream open and the request
    ran to its read timeout; post-fix the method is refused (-32601) quickly."""
    url = http_server()

    async def script(client):
        request = SubscriptionsListenRequest(
            params=SubscriptionsListenRequestParams(notifications=SubscriptionFilter()))
        try:
            with anyio.fail_after(8):
                await client.session.send_request(request, SubscriptionsListenResult)
        except MCPError as exc:
            assert exc.code == METHOD_NOT_FOUND, exc.code
            return "refused"
        except TimeoutError:
            pytest.fail("subscriptions/listen hung on the silent stateless stream (pre-fix defect)")
        pytest.fail("subscriptions/listen returned a result; it must stay unserved over HTTP")

    assert _session(url, TOKEN, script) == "refused"


@pytest.mark.parametrize("mode", ["2026-07-28", "legacy"])
def test_unknown_prompt_is_invalid_params(app_env, mode):
    """Pre-fix symptoms: -32603 on the modern era, code 0 on the legacy era."""
    async def exercise():
        async with Client(build_app(), mode=mode) as client:
            with pytest.raises(MCPError) as exc_info:
                await client.get_prompt("no_such_prompt_xyz", {})
            return exc_info.value.code
    assert run(exercise) == INVALID_PARAMS


@pytest.mark.parametrize("mode", ["2026-07-28", "legacy"])
def test_missing_prompt_argument_is_invalid_params(app_env, mode):
    async def exercise():
        async with Client(build_app(), mode=mode) as client:
            with pytest.raises(MCPError) as exc_info:
                await client.get_prompt("make_beat", {})
            return exc_info.value.code
    assert run(exercise) == INVALID_PARAMS


@pytest.mark.parametrize("mode", ["2026-07-28", "legacy"])
def test_unknown_prompt_argument_is_invalid_params(app_env, mode):
    """An undeclared argument name would die inside the SDK's render call and
    surface as -32603; the middleware answers invalid params with the valid
    list, mirroring the tools/call unknown-argument branch."""
    async def exercise():
        async with Client(build_app(), mode=mode) as client:
            with pytest.raises(MCPError) as exc_info:
                await client.get_prompt(
                    "make_beat", {"genre": "trap", "bpm": "140", "bars": "4", "vibe": "moody"})
            return exc_info.value.code
    assert run(exercise) == INVALID_PARAMS


def test_valid_prompts_render_without_the_bridge(app_env):
    """Positive control: bodies are static text, so rendering performs no I/O."""
    async def exercise():
        async with Client(build_app(), mode="2026-07-28") as client:
            beat = await client.get_prompt(
                "make_beat", {"genre": "trap", "bpm": "140", "bars": "4"})
            hum = await client.get_prompt("hum_to_melody", {})
            return len(beat.messages), len(hum.messages)
    beat_messages, hum_messages = run(exercise)
    assert beat_messages > 0 and hum_messages > 0


def test_http_prompts_get_runs_the_same_middleware(http_server):
    """The HTTP transport keeps serving prompts and keeps the -32602 pre-validation:
    rendering works over the wire and an unknown prompt is invalid params, not a
    silent stream or an internal error."""
    url = http_server()

    async def script(client):
        hum = await client.get_prompt("hum_to_melody", {})
        with pytest.raises(MCPError) as exc_info:
            await client.get_prompt("no_such_prompt_xyz", {})
        return len(hum.messages), exc_info.value.code

    hum_messages, code = _session(url, TOKEN, script)
    assert hum_messages > 0 and code == INVALID_PARAMS
