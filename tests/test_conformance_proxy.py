"""Conformance-proxy guardrails (audit A04): loopback-only ends, bounded bodies.

`scripts/conformance_proxy.py` is test-harness-only, but it holds a bearer
credential: its listen and upstream ends must be pinned to loopback literals
(a non-loopback upstream would inject the credential into a third-party host),
request bodies are bounded, and forwarding still injects the header upstream.
"""
from __future__ import annotations

import http.client
import io
import json
import socket
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import conformance_proxy  # noqa: E402

TOKEN = "proxy-test-token-not-a-secret-0123456789"


def _refused(monkeypatch, argv, token=TOKEN):
    monkeypatch.setenv("FLMCP_CONFORMANCE_TOKEN", token)
    monkeypatch.setattr("sys.argv", ["conformance_proxy", *argv])
    return conformance_proxy.main()


def test_refuses_non_loopback_listen(monkeypatch):
    code = _refused(monkeypatch, ["--listen", "0.0.0.0:0",
                                  "--upstream", "http://127.0.0.1:8977/mcp"])
    assert code == 2


def test_refuses_non_loopback_upstream(monkeypatch):
    code = _refused(monkeypatch, ["--upstream", "http://203.0.113.5:8977/mcp"])
    assert code == 2


def test_refuses_missing_token(monkeypatch):
    monkeypatch.delenv("FLMCP_CONFORMANCE_TOKEN", raising=False)
    monkeypatch.setattr("sys.argv", ["conformance_proxy",
                                     "--upstream", "http://127.0.0.1:8977/mcp"])
    assert conformance_proxy.main() == 2


@pytest.fixture
def proxied_upstream(monkeypatch):
    """A loopback stub upstream plus the live proxy in front of it; yields a
    starter that returns the proxy port, and the authorization headers the
    upstream received."""
    seen = []
    servers = []

    class Upstream(conformance_proxy.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):
            pass

        def do_POST(self):
            int(self.headers.get("Content-Length", "0"))
            seen.append(self.headers.get("Authorization"))
            body = json.dumps({"ok": True}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    def start(body_limit=None):
        if body_limit is not None:
            monkeypatch.setattr(conformance_proxy, "_MAX_BODY_BYTES", body_limit)
        monkeypatch.setattr(conformance_proxy, "TOKEN", TOKEN)
        upstream = conformance_proxy.ThreadingHTTPServer(("127.0.0.1", 0), Upstream)
        threading.Thread(target=upstream.serve_forever, daemon=True).start()
        monkeypatch.setattr(
            conformance_proxy.ProxyHandler, "upstream",
            conformance_proxy.urlsplit(f"http://127.0.0.1:{upstream.server_address[1]}/mcp"),
            raising=False)  # the class only annotates `upstream`; main() assigns it
        proxy = conformance_proxy.ThreadingHTTPServer(("127.0.0.1", 0),
                                                      conformance_proxy.ProxyHandler)
        threading.Thread(target=proxy.serve_forever, daemon=True).start()
        servers.extend([upstream, proxy])
        return proxy.server_address[1]

    yield start, seen
    for server in servers:
        server.shutdown()
        server.server_close()


def test_forwarding_injects_bearer_upstream(proxied_upstream):
    start, seen = proxied_upstream
    port = start()
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    payload = json.dumps({"jsonrpc": "2.0", "method": "ping", "id": 1}).encode()
    conn.request("POST", "/mcp", body=payload,
                 headers={"Content-Type": "application/json"})
    response = conn.getresponse()
    assert response.status == 200
    assert json.loads(response.read()) == {"ok": True}
    assert seen == [f"Bearer {TOKEN}"], "the credential must reach only the loopback upstream"


def test_oversized_declared_body_is_refused(proxied_upstream):
    start, seen = proxied_upstream
    port = start()
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    conn.request("POST", "/mcp", body=b"",
                 headers={"Content-Length": str(conformance_proxy._MAX_BODY_BYTES + 1)})
    response = conn.getresponse()
    assert response.status == 413
    assert seen == [], "the oversized body must be refused before any upstream contact"


def test_invalid_content_length_is_refused(proxied_upstream):
    start, seen = proxied_upstream
    port = start()
    raw = (b"POST /mcp HTTP/1.1\r\nHost: 127.0.0.1\r\n"
           b"Content-Length: definitely-not-a-number\r\n\r\n")
    with socket.create_connection(("127.0.0.1", port), timeout=10) as sock:
        sock.sendall(raw)
        first_line = sock.recv(4096).split(b"\r\n", 1)[0]
    assert first_line.split(b" ")[1] == b"400"
    assert seen == []


def test_negative_content_length_is_refused(proxied_upstream):
    start, seen = proxied_upstream
    port = start()
    raw = (b"POST /mcp HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Length: -5\r\n\r\n")
    with socket.create_connection(("127.0.0.1", port), timeout=10) as sock:
        sock.sendall(raw)
        first_line = sock.recv(4096).split(b"\r\n", 1)[0]
    assert first_line.split(b" ")[1] == b"400"
    assert seen == []


def test_malformed_chunk_framing_is_refused(proxied_upstream):
    start, seen = proxied_upstream
    port = start()
    raw = (b"POST /mcp HTTP/1.1\r\nHost: 127.0.0.1\r\nTransfer-Encoding: chunked\r\n\r\n"
           b"zz\r\n")
    with socket.create_connection(("127.0.0.1", port), timeout=10) as sock:
        sock.sendall(raw)
        first_line = sock.recv(4096).split(b"\r\n", 1)[0]
    assert first_line.split(b" ")[1] == b"400"
    assert seen == []


def test_chunked_body_bound_is_enforced(monkeypatch):
    """The chunked reader stops at the bounded size instead of buffering an
    unbounded stream (bound shrunk for the test)."""
    monkeypatch.setattr(conformance_proxy, "_MAX_BODY_BYTES", 8)
    body = b"5\r\nhello\r\n5\r\nworld\r\n0\r\n\r\n"
    assert conformance_proxy._read_chunked(io.BytesIO(body)) is None
    small = b"5\r\nhello\r\n0\r\n\r\n"
    assert conformance_proxy._read_chunked(io.BytesIO(small)) == b"hello"
