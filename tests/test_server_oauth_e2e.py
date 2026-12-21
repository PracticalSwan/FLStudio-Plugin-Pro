"""Real end-to-end OAuth 2.1 flow: the actual `server.main(http=True)` entry
point behind the SDK auth middleware, driven by the SDK's OAuthClientProvider
(dynamic registration, PKCE, authorization code, token exchange) against a
local authorization-server fixture (`oauth_authority.LocalAuthority`).

No browser and no local callback server: the redirect handler performs the
authorize GET itself (urllib with a no-redirect opener) and hands the 302
Location to the callback handler.

Safety: the server is started with FLMCP_BRIDGE_DIR pointed at a
non-existent directory under pytest's tmp tree, journal persistence off, and
profile/token/remote env removed, so the live FL Studio bridge can never be
reached. Everything binds 127.0.0.1 on ephemeral ports; teardown sets
uvicorn's should_exit and joins the server thread.
"""
from __future__ import annotations

import asyncio
import os
import re
import socket
import threading
import time
import urllib.error
import urllib.request
from contextlib import asynccontextmanager
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import httpx2
import pytest
from anyio import run as anyio_run

pytest.importorskip("jwt")
pytest.importorskip("cryptography")

import uvicorn  # noqa: E402
from mcp import Client  # noqa: E402
from mcp.client.auth import OAuthClientProvider  # noqa: E402
from mcp.client.streamable_http import streamable_http_client  # noqa: E402
from mcp.shared.auth import AuthorizationCodeResult, OAuthClientMetadata  # noqa: E402

from fl_studio_mcp import server as server_module  # noqa: E402
from oauth_authority import LocalAuthority  # noqa: E402

# Registered but never bound: the redirect handler intercepts the flow instead.
_CALLBACK_URI = "http://127.0.0.1:8765/oauth-test-callback"
_ROGUE_AUDIENCE = "https://rogue.example/api"


@pytest.fixture(scope="module")
def authority():
    with LocalAuthority(scopes_supported=["flstudio:read"]) as instance:
        yield instance


@pytest.fixture(scope="module")
def oauth_server(authority, tmp_path_factory):
    """Run the real entry point in a daemon thread with the OAuth env wired to
    the fixture authority.

    uvicorn 0.56 has no Server.servers registry, so the Server instance is
    captured by wrapping Server.serve for the duration of the start; teardown
    sets should_exit on every captured server and joins the thread."""
    port = _free_port()
    resource = f"http://127.0.0.1:{port}/mcp"
    # Non-existent bridge directory under pytest's tmp tree: nothing in the
    # server can reach the real FL Studio bridge directory for this user.
    bridge_dir = tmp_path_factory.mktemp("oauth-e2e") / "bridge-does-not-exist"
    env_setup = {
        "FLMCP_BRIDGE_DIR": str(bridge_dir),
        "FLMCP_JOURNAL_PERSIST": "0",
        "PYTHONUTF8": "1",
        "FLMCP_TOOLSETS": "compact",  # pin the 14-tool surface this test asserts
        "FLMCP_OAUTH_ISSUER": authority.issuer,
        "FLMCP_OAUTH_RESOURCE": resource,
        "FLMCP_OAUTH_SCOPES": "flstudio:read",
        "FLMCP_OAUTH_JWKS_URI": authority.jwks_uri,
    }
    removed = {name: os.environ.pop(name, None)
               for name in ("FLMCP_REMOTE_PROFILE", "FLMCP_HTTP_TOKEN", "FLMCP_REMOTE_TARGET")}
    saved = {name: os.environ.get(name) for name in env_setup}
    os.environ.update(env_setup)

    captured_servers: list[uvicorn.Server] = []
    original_serve = uvicorn.Server.serve

    async def _capturing_serve(self, sockets=None):  # noqa: ANN001 - matches uvicorn signature
        captured_servers.append(self)
        return await original_serve(self, sockets)

    uvicorn.Server.serve = _capturing_serve
    failures: list[BaseException] = []

    def _run_server():
        try:
            server_module.main(http=True, host="127.0.0.1", port=port)
        except BaseException as exc:  # surfaced to the fixture via `failures`
            failures.append(exc)

    thread = threading.Thread(target=_run_server, name="flmcp-http-oauth-e2e", daemon=True)
    thread.start()
    try:
        _wait_listening(port, timeout=30.0, fail_fast=lambda: failures or (not thread.is_alive()))
        yield SimpleNamespace(port=port, url=resource, resource=resource)
    finally:
        uvicorn.Server.serve = original_serve
        for server_instance in captured_servers:
            server_instance.should_exit = True
        thread.join(timeout=20.0)
        for name, value in saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        for name, value in removed.items():
            if value is not None:
                os.environ[name] = value
    assert not failures, f"server entry point failed during startup: {failures!r}"
    assert not thread.is_alive(), "uvicorn server thread did not stop within the join timeout"


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_listening(port: int, *, timeout: float, fail_fast) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        blocked = fail_fast()
        if blocked:
            raise RuntimeError(f"server failed before accepting connections: {blocked!r}")
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                return
        except OSError:
            time.sleep(0.1)
    raise TimeoutError(f"port {port} never accepted connections")


# SDK OAuth client plumbing -----------------------------------------------------
class _MemoryTokenStorage:
    """In-memory TokenStorage; a fresh instance per client so flows never share tokens."""

    def __init__(self):
        self._tokens = None
        self._client_info = None

    async def get_tokens(self):
        return self._tokens

    async def set_tokens(self, tokens):
        self._tokens = tokens

    async def get_client_info(self):
        return self._client_info

    async def set_client_info(self, client_info):
        self._client_info = client_info


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001 - stdlib signature
        return None  # makes urllib raise HTTPError(302) instead of following it


def _authorization_redirect(authorization_url: str) -> str:
    """Perform the authorize GET without following the 302; return the Location."""
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(authorization_url, timeout=10) as response:
            raise AssertionError(f"authorize endpoint answered {response.status}, expected a 302 redirect")
    except urllib.error.HTTPError as error:
        if error.code != 302:
            raise AssertionError(f"authorize endpoint answered {error.code}, expected a 302 redirect") from error
        location = error.headers.get("Location")
        if not location:
            raise AssertionError("authorize endpoint sent a 302 without a Location header") from error
        return location


def _flow_handlers():
    """Browser-free redirect/callback pair as required by OAuthClientProvider."""
    location: dict[str, str] = {}

    async def redirect_handler(authorization_url: str) -> None:
        location["value"] = _authorization_redirect(authorization_url)

    async def callback_handler() -> AuthorizationCodeResult:
        query = parse_qs(urlsplit(location["value"]).query)
        return AuthorizationCodeResult(code=query["code"][0], state=query["state"][0])

    return redirect_handler, callback_handler


def _oauth_client(url: str) -> Client:
    """SDK client over Streamable HTTP with the real OAuthClientProvider auth."""
    redirect_handler, callback_handler = _flow_handlers()
    provider = OAuthClientProvider(
        server_url=url,
        client_metadata=OAuthClientMetadata(
            client_name="flmcp-oauth-e2e",
            redirect_uris=[_CALLBACK_URI],
            token_endpoint_auth_method="none",
        ),
        storage=_MemoryTokenStorage(),
        redirect_handler=redirect_handler,
        callback_handler=callback_handler,
    )

    @asynccontextmanager
    async def transport():
        async with httpx2.AsyncClient(auth=provider, timeout=30.0) as http:
            async with streamable_http_client(url, http_client=http) as streams:
                yield streams

    return Client(transport(), read_timeout_seconds=30)


def _initialize_request() -> dict:
    return {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "oauth-e2e-raw", "version": "0.0.0"},
        },
    }


# tests -----------------------------------------------------------------------
def test_unauthenticated_challenge_and_metadata_chain(oauth_server, authority):
    with httpx2.Client(timeout=15.0) as http:
        response = http.post(oauth_server.url, json=_initialize_request())
        assert response.status_code == 401
        challenge = response.headers.get("www-authenticate", "")
        match = re.search(r'resource_metadata="([^"]+)"', challenge)
        assert match, f"no resource_metadata in challenge: {challenge!r}"

        protected = http.get(match.group(1))
        assert protected.status_code == 200
        document = protected.json()
        assert document["resource"] == oauth_server.resource
        assert authority.issuer in document["authorization_servers"]

        as_metadata = http.get(f"{authority.issuer}/.well-known/oauth-authorization-server")
        assert as_metadata.status_code == 200
        assert as_metadata.json()["issuer"] == authority.issuer


def test_sdk_client_full_oauth_flow(oauth_server, authority):
    async def scenario():
        async with _oauth_client(oauth_server.url) as client:
            tools = await client.list_tools()
            ping = await client.call_tool("fl_ping", {})
            return tools, ping

    tools, ping = anyio_run(scenario)
    names = {tool.name for tool in tools.tools}
    assert len(tools.tools) == 15, sorted(names)
    assert {"fl_ping", "fl_transport"} <= names

    # Bridge offline is the expected, truthful offline result: no error raised.
    assert not ping.is_error
    bridge = (ping.structured_content or {}).get("midi_bridge") or {}
    assert bridge.get("online") is False

    endpoints = [entry["endpoint"] for entry in authority.requests]
    assert "/register" in endpoints, "SDK client must have dynamically registered"
    assert "/authorize" in endpoints and "/token" in endpoints
    # First /token traffic in this module is this flow; every issued token must
    # carry the resource indicator as its audience. The SDK client sends
    # `resource` = the RFC 9728 PRM resource verbatim (identical to
    # FLMCP_OAUTH_RESOURCE here; no URL normalization difference observed).
    token_entries = [entry for entry in authority.requests if entry["endpoint"] == "/token"]
    assert token_entries and all(entry["aud"] == oauth_server.resource for entry in token_entries)
    authorize_entries = [entry for entry in authority.requests if entry["endpoint"] == "/authorize"]
    assert authorize_entries[-1]["resource"] == oauth_server.resource
    assert authorize_entries[-1]["scope"] == "flstudio:read"


def test_direct_http_rejects_bad_tokens(oauth_server, authority):
    # Each case mints a token valid in every dimension except the one under
    # test, so the observed status pinpoints the rejection reason.
    cases = [
        ("wrong audience", authority.issue_token(audience=_ROGUE_AUDIENCE), 401),
        ("expired", authority.issue_token(audience=oauth_server.resource, expired=True), 401),
        ("missing required scope", authority.issue_token(audience=oauth_server.resource, scopes=""), 403),
        ("unknown signing key", authority.issue_token(audience=oauth_server.resource, rogue_key=True), 401),
    ]
    with httpx2.Client(timeout=15.0) as http:
        for label, token, expected in cases:
            response = http.post(oauth_server.url, json=_initialize_request(),
                                 headers={"Authorization": f"Bearer {token}"})
            assert response.status_code != 200, f"{label} was accepted"
            assert response.status_code == expected, f"{label}: got {response.status_code}"


def test_sdk_client_fails_on_unusable_token(oauth_server, authority):
    """A compliant flow that yields an unusable token must fail loudly, not
    silently continue: the client gets tokens with a wrong audience, sees the
    401, and retries the flow before the transport surfaces the failure."""
    authority.token_overrides = {"aud": _ROGUE_AUDIENCE}
    try:
        async def scenario():
            async with _oauth_client(oauth_server.url) as client:
                return await client.list_tools()

        # Observed failure surface on this SDK build: the 401 travels out of the
        # transport as MCPError("Server returned an error response") wrapped in
        # an anyio ExceptionGroup — the client never silently continues.
        with pytest.raises(Exception):  # noqa: B017 - any failure beats silent success
            anyio_run(scenario)
    finally:
        authority.token_overrides = {}
    rogue = [entry for entry in authority.requests
             if entry["endpoint"] == "/token" and entry["aud"] == _ROGUE_AUDIENCE]
    assert rogue, "the client should have exchanged codes for the unusable tokens"


def test_two_independent_concurrent_clients(oauth_server):
    async def scenario():
        async def one(tag):
            async with _oauth_client(oauth_server.url) as client:
                tools = await client.list_tools()
                return tag, len(tools.tools)

        return await asyncio.gather(one("a"), one("b"))

    results = anyio_run(scenario)
    assert sorted(tag for tag, _ in results) == ["a", "b"]
    assert all(count == 15 for _, count in results)
