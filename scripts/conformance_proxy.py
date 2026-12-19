"""Token-injecting reverse proxy for the official MCP conformance suite (test harness only).

Why this exists: the official conformance suite v0.2.0 has no credential mechanism for
server testing (`conformance server --url <url>` sends no Authorization header), while
this server must never run unauthenticated - static-token mode refuses every
unauthenticated HTTP request with 401 at the ASGI layer. This proxy is part of the TEST
HARNESS ONLY, never production code: it sits on loopback between the suite and the
server and injects `Authorization: Bearer <token>` on every forwarded request.

The token comes ONLY from the environment variable FLMCP_CONFORMANCE_TOKEN (never from
argv, never logged, never echoed). The proxy refuses to start without it.

Behavior: forwards every request (method, path, query) to the upstream endpoint,
replaces Host with the upstream host, drops hop-by-hop headers, preserves every other
end-to-end header unchanged, and streams responses (status, headers, body) chunk by
chunk without buffering - including `text/event-stream` bodies. Every response is
delimited with `Connection: close`; Content-Length is sent only when the upstream
length is exact.

Usage:
    python -I scripts/conformance_proxy.py --listen 127.0.0.1:0 --upstream http://127.0.0.1:8977/mcp

The chosen listening port is printed on stdout as the first line.
"""
from __future__ import annotations

import argparse
import http.client
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

HOP_BY_HOP = {
    "connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
    "proxy-connection", "te", "trailer", "transfer-encoding", "upgrade",
}

TOKEN = ""

# Test-only utility: it exists to inject a credential on loopback between the
# suite and this project's server, so both ends are pinned to loopback literals
# and request bodies are bounded. Anything else is misuse, not qualification.
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_MAX_BODY_BYTES = 10 * 1024 * 1024


def _is_hop_by_hop(name: str, connection_tokens: set[str]) -> bool:
    lowered = name.lower()
    return (
        lowered in HOP_BY_HOP
        or lowered.startswith("proxy-")
        or lowered in connection_tokens
        or lowered == "authorization"
    )


def _connection_tokens(value: str | None) -> set[str]:
    return {token.strip().lower() for token in value.split(",") if token.strip()} if value else set()


def _read_chunked(rfile) -> bytes | None:
    """Read a chunked body, or None when it exceeds the bounded size; a
    malformed or negative chunk size raises ValueError (answered with 400)."""
    body = b""
    while True:
        size = int(rfile.readline().split(b";")[0].strip() or b"0", 16)
        if size < 0:
            raise ValueError("negative chunk size")
        if size == 0:
            rfile.readline()
            return body
        if len(body) + size > _MAX_BODY_BYTES:
            return None
        body += rfile.read(size)
        rfile.readline()


class ProxyHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    upstream: urlsplit

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        pass  # stay silent: the request path is the only thing we would have to log

    def _proxy(self) -> None:
        connection_tokens = _connection_tokens(self.headers.get("Connection"))
        length = self.headers.get("Content-Length")
        try:
            declared = int(length) if length is not None else None
        except ValueError:
            self.send_error(400, "invalid Content-Length")
            self.close_connection = True
            return
        if declared is not None and (declared < 0 or declared > _MAX_BODY_BYTES):
            self.send_error(400 if declared < 0 else 413,
                            "invalid Content-Length" if declared < 0
                            else "request body exceeds the test-harness bound")
            self.close_connection = True
            return
        try:
            if length is not None:
                body = self.rfile.read(declared)
            elif "chunked" in (self.headers.get("Transfer-Encoding") or "").lower():
                body = _read_chunked(self.rfile)
                if body is None:
                    self.send_error(413, "request body exceeds the test-harness bound")
                    self.close_connection = True
                    return
            else:
                body = None
        except ValueError:
            # Malformed chunk framing (including a negative chunk size).
            self.send_error(400, "malformed request body framing")
            self.close_connection = True
            return
        request_path = self.upstream.path + (
            f"?{self.path.split('?', 1)[1]}" if "?" in self.path else "")
        conn = http.client.HTTPConnection(self.upstream.hostname, self.upstream.port)
        try:
            conn.putrequest(
                self.command, request_path, skip_host=True, skip_accept_encoding=True)
            for name, value in self.headers.items():
                lowered = name.lower()
                # host and content-length are replaced below (single exact values);
                # forwarding both old and new would duplicate them.
                if not _is_hop_by_hop(name, connection_tokens) \
                        and lowered not in ("host", "content-length"):
                    conn.putheader(name, value)
            conn.putheader("Host", self.upstream.netloc)
            conn.putheader("Authorization", f"Bearer {TOKEN}")
            conn.putheader("Connection", "close")
            if body is not None:
                conn.putheader("Content-Length", str(len(body)))
                conn.endheaders()
                conn.send(body)
            else:
                conn.endheaders()
            response = conn.getresponse()
            response_connection = response.getheader("Connection")
            self.send_response_only(response.status, response.reason)
            exact_length = response.length
            for name, value in response.getheaders():
                if not _is_hop_by_hop(name, _connection_tokens(response_connection)) \
                        and name.lower() != "content-length":
                    self.send_header(name, value)
            if exact_length is not None:
                self.send_header("Content-Length", str(exact_length))
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            if self.command != "HEAD":
                while True:
                    chunk = response.read(65536)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    self.wfile.flush()
        except OSError:
            self.send_error(502, "upstream unreachable")
            self.close_connection = True
        finally:
            conn.close()

    do_GET = _proxy
    do_POST = _proxy
    do_PUT = _proxy
    do_PATCH = _proxy
    do_DELETE = _proxy
    do_OPTIONS = _proxy
    do_HEAD = _proxy


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--listen", default="127.0.0.1:0", help="host:port; port 0 = choose")
    parser.add_argument("--upstream", required=True, help="upstream endpoint URL")
    args = parser.parse_args()

    global TOKEN
    TOKEN = os.environ.get("FLMCP_CONFORMANCE_TOKEN", "")
    if not TOKEN:
        print("FLMCP_CONFORMANCE_TOKEN is not set: refusing to start", file=sys.stderr)
        return 2

    listen_host, _, listen_port = args.listen.rpartition(":")
    listen_host = listen_host or "127.0.0.1"
    upstream = urlsplit(args.upstream)
    if listen_host not in _LOOPBACK_HOSTS:
        print(f"--listen must be a loopback host {sorted(_LOOPBACK_HOSTS)}: this "
              "token-injecting proxy is test-harness-only", file=sys.stderr)
        return 2
    if upstream.scheme != "http" or not upstream.hostname or not upstream.port:
        print("--upstream must be an http://host:port/... URL", file=sys.stderr)
        return 2
    if upstream.hostname not in _LOOPBACK_HOSTS:
        print(f"--upstream must be a loopback host {sorted(_LOOPBACK_HOSTS)}: the proxy "
              "would inject its bearer credential into any other destination", file=sys.stderr)
        return 2
    ProxyHandler.upstream = upstream
    server = ThreadingHTTPServer((listen_host, int(listen_port)), ProxyHandler)
    server.daemon_threads = True
    print(server.server_address[1], flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
