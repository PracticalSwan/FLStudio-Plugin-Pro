"""Streamable HTTP entry point guard rails (Batch 05); no real sockets bound."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from fl_studio_mcp import server as server_module


def _ctx(http_request):
    """A minimal stand-in for the SDK request context."""
    return SimpleNamespace(method="tools/call", request=http_request)


class _FakeRequest:
    def __init__(self, authorization=None):
        self.headers = {"authorization": authorization} if authorization else {}


def test_stdio_requests_pass_without_token(monkeypatch):
    monkeypatch.delenv("FLMCP_HTTP_TOKEN", raising=False)
    server_module._HTTP_BEARER_TOKEN = None
    assert server_module._http_bearer_error(_ctx(None)) is None


def test_http_request_without_token_fails_closed(monkeypatch):
    monkeypatch.setenv("FLMCP_HTTP_TOKEN", "secret-token")
    server_module._HTTP_BEARER_TOKEN = "secret-token"
    try:
        assert server_module._http_bearer_error(_ctx(_FakeRequest())) is not None
        assert server_module._http_bearer_error(_ctx(_FakeRequest("Bearer wrong"))) is not None
        assert server_module._http_bearer_error(_ctx(_FakeRequest("Bearer secret-token"))) is None
    finally:
        server_module._HTTP_BEARER_TOKEN = None


def test_main_refuses_http_without_token(monkeypatch):
    monkeypatch.delenv("FLMCP_HTTP_TOKEN", raising=False)
    with pytest.raises(SystemExit, match="FLMCP_HTTP_TOKEN"):
        server_module.main(http=True)


def test_main_refuses_non_loopback_without_opt_in(monkeypatch):
    monkeypatch.setenv("FLMCP_HTTP_TOKEN", "secret-token")
    monkeypatch.delenv("FLMCP_HTTP_ALLOW_REMOTE", raising=False)
    monkeypatch.setattr(server_module, "build_app", lambda: object())
    with pytest.raises(SystemExit, match="loopback"):
        server_module.main(http=True, host="0.0.0.0")


def test_main_starts_loopback_http_with_token(monkeypatch):
    monkeypatch.setenv("FLMCP_HTTP_TOKEN", "secret-token")
    started = []

    class _FakeApp:
        def run(self, **kwargs):
            started.append(kwargs)

    monkeypatch.setattr(server_module, "build_app", lambda: _FakeApp())
    server_module.main(http=True, host="127.0.0.1", port=8420)
    assert started and started[0]["transport"] == "streamable-http"
    assert started[0]["host"] == "127.0.0.1" and started[0]["port"] == 8420
    assert started[0]["stateless_http"] is True and started[0]["json_response"] is True
    assert server_module._HTTP_BEARER_TOKEN == "secret-token"
    server_module._HTTP_BEARER_TOKEN = None
