"""Streamable HTTP entry point guard rails (Batch 05); no real sockets bound."""
from __future__ import annotations

import os
from types import SimpleNamespace

import anyio
import pytest

from fl_studio_mcp import server as server_module


def _ctx(http_request):
    """A minimal stand-in for the SDK request context."""
    return SimpleNamespace(method="tools/call", request=http_request)


class _FakeRequest:
    def __init__(self, authorization=None):
        self.headers = {"authorization": authorization} if authorization else {}


TOKEN = "loopback-test-token-0123456789abcdef-0123456789abcdef"


def test_stdio_requests_pass_without_token(monkeypatch):
    monkeypatch.delenv("FLMCP_HTTP_TOKEN", raising=False)
    server_module._HTTP_BEARER_TOKEN = None
    assert server_module._http_bearer_error(_ctx(None)) is None


def test_http_request_without_token_fails_closed(monkeypatch):
    monkeypatch.setenv("FLMCP_HTTP_TOKEN", TOKEN)
    server_module._HTTP_BEARER_TOKEN = "secret-token"
    try:
        assert server_module._http_bearer_error(_ctx(_FakeRequest())) is not None
        assert server_module._http_bearer_error(_ctx(_FakeRequest("Bearer wrong"))) is not None
        assert server_module._http_bearer_error(_ctx(_FakeRequest("Bearer secret-token"))) is None
        assert server_module._http_bearer_error(_ctx(_FakeRequest("bearer secret-token"))) is None  # RFC 7235
        # compare_digest rejects non-ASCII str: odd input must still be a clean refusal.
        assert server_module._http_bearer_error(_ctx(_FakeRequest("Bearer tökén"))) is not None
    finally:
        server_module._HTTP_BEARER_TOKEN = None


def test_main_refuses_http_without_token(monkeypatch):
    monkeypatch.delenv("FLMCP_HTTP_TOKEN", raising=False)
    with pytest.raises(SystemExit, match="FLMCP_HTTP_TOKEN"):
        server_module.main(http=True)


def test_main_refuses_a_weak_static_token(monkeypatch):
    monkeypatch.setenv("FLMCP_HTTP_TOKEN", "short-token")
    monkeypatch.delenv("FLMCP_OAUTH_ISSUER", raising=False)
    with pytest.raises(SystemExit, match="weak static token"):
        server_module.main(http=True)


def test_main_derives_the_loopback_oauth_resource_and_never_invents_a_public_one(monkeypatch):
    """Tokens are audience-bound to the server URL: the default is derived for a
    loopback bind, and a public bind must name its URL explicitly."""
    monkeypatch.delenv("FLMCP_OAUTH_RESOURCE", raising=False)
    monkeypatch.delenv("FLMCP_HTTP_TOKEN", raising=False)
    monkeypatch.setenv("FLMCP_OAUTH_ISSUER", "https://as.example.com")
    served = []
    monkeypatch.setattr(server_module, "build_app", lambda **kwargs: object())
    monkeypatch.setattr(server_module, "_serve_http", lambda app, host, port: served.append(port))
    server_module.main(http=True, host="127.0.0.1", port=8420)
    assert os.environ["FLMCP_OAUTH_RESOURCE"] == "http://127.0.0.1:8420/mcp"
    monkeypatch.delenv("FLMCP_OAUTH_RESOURCE", raising=False)  # a fresh process
    server_module.main(http=True, host="::1", port=8500)
    assert os.environ["FLMCP_OAUTH_RESOURCE"] == "http://[::1]:8500/mcp"
    monkeypatch.delenv("FLMCP_OAUTH_RESOURCE", raising=False)
    monkeypatch.setenv("FLMCP_HTTP_ALLOW_REMOTE", "1")
    with pytest.raises(SystemExit, match="FLMCP_OAUTH_RESOURCE"):
        server_module.main(http=True, host="0.0.0.0", port=8443)
    assert served == [8420, 8500]
    monkeypatch.delenv("FLMCP_OAUTH_RESOURCE", raising=False)  # main() wrote it directly


def test_main_refuses_non_loopback_without_opt_in(monkeypatch):
    monkeypatch.setenv("FLMCP_HTTP_TOKEN", TOKEN)
    monkeypatch.delenv("FLMCP_HTTP_ALLOW_REMOTE", raising=False)
    monkeypatch.setattr(server_module, "build_app", lambda **kwargs: object())
    with pytest.raises(SystemExit, match="loopback"):
        server_module.main(http=True, host="0.0.0.0")


def test_main_starts_loopback_http_with_token(monkeypatch):
    monkeypatch.setenv("FLMCP_HTTP_TOKEN", TOKEN)
    served = []

    class _FakeApp:
        pass

    built = []
    monkeypatch.setattr(server_module, "build_app",
                        lambda **kwargs: built.append(kwargs) or _FakeApp())
    monkeypatch.setattr(server_module, "_serve_http",
                        lambda app, host, port: served.append((app, host, port)))
    server_module.main(http=True, host="127.0.0.1", port=8420)
    try:
        assert built == [{"http": True}]
        assert len(served) == 1 and isinstance(served[0][0], _FakeApp)
        assert served[0][1:] == ("127.0.0.1", 8420)
        assert server_module._HTTP_BEARER_TOKEN == TOKEN
    finally:
        server_module._HTTP_BEARER_TOKEN = None


def test_main_serves_restricted_profile_over_http_only_when_authenticated(monkeypatch):
    """The restricted remote profile may use Streamable HTTP, but only through
    the same authenticated path as the full server (never unauthenticated)."""
    monkeypatch.setenv("FLMCP_REMOTE_PROFILE", "read")
    monkeypatch.delenv("FLMCP_REMOTE_TARGET", raising=False)
    monkeypatch.delenv("FLMCP_OAUTH_ISSUER", raising=False)
    monkeypatch.delenv("FLMCP_HTTP_TOKEN", raising=False)
    monkeypatch.delenv("FLMCP_HTTP_ALLOW_REMOTE", raising=False)
    with pytest.raises(SystemExit, match="FLMCP_HTTP_TOKEN"):
        server_module.main(http=True)

    served, built = [], []
    monkeypatch.setenv("FLMCP_HTTP_TOKEN", TOKEN)
    monkeypatch.setattr(server_module, "build_app",
                        lambda **kwargs: built.append(kwargs) or object())
    monkeypatch.setattr(server_module, "_serve_http",
                        lambda app, host, port: served.append((host, port)))
    with pytest.raises(SystemExit, match="loopback"):
        server_module.main(http=True, host="0.0.0.0")
    server_module.main(http=True, host="127.0.0.1", port=8420)
    try:
        assert served == [("127.0.0.1", 8420)]
        assert built == [{"http": True}]  # the refused remote bind never reached build_app
        assert server_module._HTTP_BEARER_TOKEN == TOKEN
    finally:
        server_module._HTTP_BEARER_TOKEN = None


def test_transport_security_accepts_loopback_origins_and_rejects_remote_ones():
    """The SDK rejects every request that carries an Origin header unless it is
    allowlisted; loopback browser clients must pass, remote web origins must not."""
    from mcp.server.transport_security import TransportSecurityMiddleware

    loopback = TransportSecurityMiddleware(server_module._transport_security("127.0.0.1"))
    for host in ("127.0.0.1:8420", "localhost:8420", "[::1]:8420"):
        assert loopback._validate_host(host), host
    assert not loopback._validate_host("evil.example:8420")
    assert loopback._validate_origin(None)  # non-browser clients send no Origin
    for origin in ("http://localhost:6274", "http://127.0.0.1:6274", "http://127.0.0.1",
                   "http://localhost", "http://[::1]:5173", "https://127.0.0.1:8443"):
        assert loopback._validate_origin(origin), origin
    for origin in ("https://chatgpt.com", "http://evil.example:6274", "null", "http://localhost.evil.example"):
        assert not loopback._validate_origin(origin), origin

    remote = TransportSecurityMiddleware(server_module._transport_security("fl.example"))
    assert remote._validate_host("fl.example:443") and not remote._validate_host("other.example")
    assert remote._validate_origin("https://fl.example") and not remote._validate_origin("https://evil.example")


def test_serve_http_wraps_the_whole_asgi_app_with_the_static_token(monkeypatch):
    """Static-token mode wraps the whole ASGI app (keeping the stateless JSON
    composition and transport security); without a static token the app stays
    unwrapped and the SDK's OAuth middleware owns authentication."""
    import uvicorn

    configured = []

    class _FakeServer:
        def __init__(self, config):
            configured.append(config)

        def run(self):
            pass

    class _FakeApp:
        def streamable_http_app(self, **kwargs):
            return ("bare-asgi", kwargs)

    monkeypatch.setattr(uvicorn, "Server", _FakeServer)
    monkeypatch.setattr(uvicorn, "Config", lambda app, **kwargs: SimpleNamespace(app=app, **kwargs))

    server_module._HTTP_BEARER_TOKEN = "secret-token"
    try:
        server_module._serve_http(_FakeApp(), "127.0.0.1", 8420)
        server_module._HTTP_BEARER_TOKEN = None
        server_module._serve_http(_FakeApp(), "127.0.0.1", 8420)
    finally:
        server_module._HTTP_BEARER_TOKEN = None

    token_config, bare_config = configured
    assert [(c.host, c.port) for c in configured] == [("127.0.0.1", 8420)] * 2
    assert callable(token_config.app)  # wrapped only in static-token mode
    bare, composition = bare_config.app
    assert bare == "bare-asgi" and composition["json_response"] is True
    assert composition["stateless_http"] is True
    security = composition["transport_security"]
    assert "127.0.0.1:*" in security.allowed_hosts
    assert "http://localhost:*" in security.allowed_origins


def test_bearer_asgi_middleware_refuses_every_request_before_routing():
    from fl_studio_mcp.http_auth import bearer_asgi_middleware

    seen, sent = [], []

    async def app(scope, receive, send):
        seen.append(scope.get("path", scope["type"]))

    async def receive():
        return {"type": "http.request"}

    async def send(message):
        sent.append(message)

    def call(guarded, scope):
        sent.clear()
        anyio.run(guarded, scope, receive, send)

    guarded = bearer_asgi_middleware(app, lambda: "secret-token")
    token = (b"authorization", b"Bearer secret-token")
    for label, scope in [
        ("GET /mcp stream, no token", {"type": "http", "path": "/mcp", "headers": [(b"accept", b"text/event-stream")]}),
        ("POST, wrong token", {"type": "http", "path": "/mcp", "headers": [(b"authorization", b"Bearer nope")]}),
        ("Basic scheme", {"type": "http", "path": "/mcp", "headers": [(b"authorization", b"Basic secret-token")]}),
        ("non-ASCII token", {"type": "http", "path": "/mcp", "headers": [
            (b"authorization", "Bearer t\u00f6k\u00e9n".encode("utf-8"))]}),
        ("two Authorization headers", {"type": "http", "path": "/mcp", "headers": [token, token]}),
        ("GET well-known, no token", {"type": "http", "path": "/.well-known/oauth-protected-resource", "headers": []}),
    ]:
        call(guarded, scope)
        assert [message["type"] for message in sent] == ["http.response.start", "http.response.body"], label
        assert sent[0]["status"] == 401, label
        assert (b"www-authenticate", b"Bearer") in sent[0]["headers"], label
        assert b"-32000" in sent[1]["body"], label
    assert seen == [], "nothing may reach the application unauthenticated"

    call(guarded, {"type": "http", "path": "/mcp", "headers": [token]})
    assert seen == ["/mcp"] and sent == []  # the real app now owns the response
    call(guarded, {"type": "http", "path": "/mcp", "headers": [(b"authorization", b"bearer secret-token")]})
    assert seen == ["/mcp", "/mcp"] and sent == []  # the scheme is case-insensitive
    call(guarded, {"type": "lifespan"})  # non-HTTP scopes are never answered by the wrapper
    assert seen == ["/mcp", "/mcp", "lifespan"] and sent == []
    # OAuth mode (no static token configured): the wrapper is a pass-through.
    pass_through = bearer_asgi_middleware(app, lambda: None)
    call(pass_through, {"type": "http", "path": "/mcp", "headers": []})
    assert seen[-1] == "/mcp" and sent == []
