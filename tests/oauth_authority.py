"""Loopback OAuth 2.1 authorization-server fixture for MCP end-to-end tests.

Implements the pieces of RFC 6749/7591/7636/8707 that the MCP SDK client
exercises against a separate authorization server: RFC 8414/9728-style
discovery documents, dynamic client registration for public clients,
authorization-code + PKCE (S256) issuance answered with a 302 redirect (never
HTML), and RS256 JWT access tokens whose `aud` is bound to the RFC 8707
`resource` request parameter. Runs a ThreadingHTTPServer on 127.0.0.1:0 in a
daemon thread; test-scoped, never exposed beyond loopback.

`LocalAuthority.requests` records a structured, secret-free traffic trace for
assertions (codes, PKCE verifiers and refresh tokens are deliberately not
logged). `issue_token()` mints tokens directly for negative tests (wrong
audience, expired, missing scope, rogue signing key), and `token_overrides`
lets a test make the /token endpoint itself issue unusable tokens so the SDK
client flow can be driven into a 401 retry path.
"""
from __future__ import annotations

import base64
import hashlib
import json
import secrets
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm

_CODE_TTL = 120
_TOKEN_TTL = 600


class LocalAuthority:
    """Single-tenant OAuth 2.1 authorization server for one test module."""

    def __init__(self, *, scopes_supported=("flstudio:read",), default_audience: str | None = None):
        self._lock = threading.Lock()
        self._signing_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self._rogue_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)  # never published
        self.kid = f"local-{uuid.uuid4().hex[:10]}"
        jwk = RSAAlgorithm.to_jwk(self._signing_key.public_key(), as_dict=True)
        jwk.update({"kid": self.kid, "alg": "RS256", "use": "sig"})
        self._jwk = jwk
        self.scopes_supported = list(scopes_supported)
        self.subject = "e2e-operator"
        self.issuer = ""
        self.jwks_uri = ""
        self.default_audience = default_audience  # falls back to "<issuer>/api" in start()
        self.requests: list[dict[str, Any]] = []  # secret-free traffic log
        self.clients: dict[str, dict[str, Any]] = {}  # client_id -> registered metadata
        self.codes: dict[str, dict[str, str]] = {}  # code -> binding; popped on first redemption
        self.refresh_tokens: dict[str, dict[str, str]] = {}
        self.token_overrides: dict[str, Any] = {}  # claims overrides applied at /token (negative flows)
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    # lifecycle -----------------------------------------------------------------
    def start(self) -> None:
        if self._server is not None:
            return
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), _make_handler(self))
        self._server.daemon_threads = True
        port = self._server.server_address[1]
        self.issuer = f"http://127.0.0.1:{port}"
        self.jwks_uri = f"{self.issuer}/.well-known/jwks.json"
        self.default_audience = self.default_audience or f"{self.issuer}/api"
        self._thread = threading.Thread(target=self._server.serve_forever, name="oauth-authority", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=10)
            self._thread = None

    def __enter__(self) -> "LocalAuthority":
        self.start()
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.stop()

    # metadata ------------------------------------------------------------------
    def metadata(self) -> dict[str, Any]:
        base = self.issuer
        return {
            "issuer": base,
            "authorization_endpoint": f"{base}/authorize",
            "token_endpoint": f"{base}/token",
            "registration_endpoint": f"{base}/register",
            "jwks_uri": self.jwks_uri,
            "response_types_supported": ["code"],
            "grant_types_supported": ["authorization_code", "refresh_token"],
            "code_challenge_methods_supported": ["S256"],
            "token_endpoint_auth_methods_supported": ["none"],
            "scopes_supported": self.scopes_supported,
        }

    # direct token minting (negative tests; no HTTP involved) -------------------
    def _mint_claims(self, *, audience: str, scopes: str, client_id: str, lifetime: int = _TOKEN_TTL) -> dict:
        now = int(time.time())
        return {
            "iss": self.issuer,
            "sub": self.subject,
            "aud": audience,
            "exp": now + lifetime,
            "iat": now,
            "client_id": client_id,
            "scope": scopes,
            "jti": uuid.uuid4().hex,
        }

    def _sign(self, claims: dict, *, rogue_key: bool = False) -> str:
        key = self._rogue_key if rogue_key else self._signing_key
        # The rogue key keeps the published `kid`: the server finds the JWKS key
        # but the RS256 signature must fail, which is the negative path wanted.
        return str(jwt.encode(claims, key, algorithm="RS256", headers={"kid": self.kid}))

    def issue_token(self, *, audience: str | None = None, scopes: str = "flstudio:read",
                    subject: str | None = None, client_id: str = "direct-client",
                    lifetime: int = _TOKEN_TTL, expired: bool = False,
                    rogue_key: bool = False) -> str:
        claims = self._mint_claims(
            audience=audience or self.default_audience, scopes=scopes, client_id=client_id, lifetime=lifetime)
        if subject:
            claims["sub"] = subject
        if expired:
            claims["exp"] = int(time.time()) - 600
        return self._sign(claims, rogue_key=rogue_key)

    def _issue_for_grant(self, *, client_id: str, scope: str, audience: str) -> dict:
        claims = self._mint_claims(audience=audience, scopes=scope, client_id=client_id)
        claims.update(self.token_overrides)
        return claims

    def _log(self, entry: dict[str, Any]) -> None:
        with self._lock:
            self.requests.append(entry)


def _make_handler(authority: LocalAuthority) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args: object) -> None:  # keep pytest output clean
            pass

        def _send(self, status: int, body: bytes = b"", headers: dict[str, str] | None = None) -> None:
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            for name, value in (headers or {}).items():
                self.send_header(name, value)
            self.end_headers()
            if body:
                self.wfile.write(body)

        def _json(self, status: int, payload: dict, headers: dict[str, str] | None = None) -> None:
            self._send(status, json.dumps(payload).encode(), headers)

        def do_GET(self) -> None:  # noqa: N802 (http.server naming)
            path = urlsplit(self.path).path
            if path in ("/.well-known/oauth-authorization-server", "/.well-known/openid-configuration"):
                authority._log({"endpoint": path})
                self._json(200, authority.metadata())
            elif path == "/.well-known/jwks.json":
                authority._log({"endpoint": path})
                self._json(200, {"keys": [authority._jwk]})
            elif path == "/authorize":
                self._authorize()
            else:
                self._json(404, {"error": "not_found"})

        def _authorize(self) -> None:
            query = parse_qs(urlsplit(self.path).query)
            field = lambda name: query.get(name, [""])[0]  # noqa: E731
            client = authority.clients.get(field("client_id"))
            redirect_uri = field("redirect_uri")
            if client is None or redirect_uri not in client.get("redirect_uris", []):
                self._json(400, {"error": "invalid_request",
                                 "error_description": "unknown client_id or unregistered redirect_uri"})
                return
            if field("response_type") != "code":
                self._json(400, {"error": "unsupported_response_type"})
                return
            method = field("code_challenge_method") or "plain"
            if not field("code_challenge") or method not in ("S256", "plain"):
                self._json(400, {"error": "invalid_request",
                                 "error_description": "code_challenge with S256 (or plain) required"})
                return
            if not field("state"):
                self._json(400, {"error": "invalid_request", "error_description": "state required"})
                return
            code = secrets.token_urlsafe(32)
            with authority._lock:
                authority.codes[code] = {
                    "client_id": field("client_id"), "redirect_uri": redirect_uri,
                    "challenge": field("code_challenge"), "method": method,
                    "scope": field("scope"), "resource": field("resource"),
                    "exp": time.monotonic() + _CODE_TTL,
                }
            authority._log({"endpoint": "/authorize", "client_id": field("client_id"),
                            "scope": field("scope"), "resource": field("resource") or None,
                            "redirect_uri": redirect_uri})
            # RFC 6749 4.1.2: success is a redirect with code+state; errors use
            # the query on the redirect_uri. This endpoint never renders HTML.
            separator = "&" if "?" in redirect_uri else "?"
            self._send(302, headers={"Location": redirect_uri + separator + urlencode(
                {"code": code, "state": field("state")})})

        def do_POST(self) -> None:  # noqa: N802 (http.server naming)
            path = urlsplit(self.path).path
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length) if length else b""
            if path == "/register":
                self._register(body)
            elif path == "/token":
                self._token(body)
            else:
                self._json(404, {"error": "not_found"})

        def _register(self, body: bytes) -> None:
            try:
                request = json.loads(body or b"{}")
            except ValueError:
                request = None
            if not isinstance(request, dict) or not request.get("redirect_uris"):
                self._json(400, {"error": "invalid_client_metadata", "error_description": "redirect_uris required"})
                return
            record = dict(request)
            record["client_id"] = f"client-{uuid.uuid4().hex[:8]}"
            record["client_id_issued_at"] = int(time.time())
            record.setdefault("token_endpoint_auth_method", "none")  # public client (RFC 7591)
            authority.clients[record["client_id"]] = record
            authority._log({"endpoint": "/register", "client_name": record.get("client_name"),
                            "redirect_uris": record.get("redirect_uris")})
            self._json(200, record)

        def _token(self, body: bytes) -> None:
            form = parse_qs(body.decode())
            field = lambda name: form.get(name, [""])[0]  # noqa: E731
            grant_type = field("grant_type")
            client = authority.clients.get(field("client_id"))
            if client is None:
                self._json(401, {"error": "invalid_client"})
                return
            if grant_type == "authorization_code":
                with authority._lock:
                    binding = authority.codes.pop(field("code"), None)  # single-use, even on later failure
                if binding is None or binding["client_id"] != field("client_id") \
                        or binding["exp"] < time.monotonic() \
                        or binding["redirect_uri"] != field("redirect_uri"):
                    self._json(400, {"error": "invalid_grant"})
                    return
                if not self._pkce_ok(binding, field("code_verifier")):
                    self._json(400, {"error": "invalid_grant", "error_description": "PKCE verification failed"})
                    return
                # RFC 8707: token audience is the `resource` parameter when present,
                # else the code-bound resource, else the configured default audience.
                audience = field("resource") or binding["resource"] or authority.default_audience
                scope = binding["scope"]
                refresh = secrets.token_urlsafe(32)
                with authority._lock:
                    authority.refresh_tokens[refresh] = {"client_id": field("client_id"),
                                                         "scope": scope, "audience": audience}
            elif grant_type == "refresh_token":
                with authority._lock:
                    binding = authority.refresh_tokens.get(field("refresh_token"))
                if binding is None or binding["client_id"] != field("client_id"):
                    self._json(400, {"error": "invalid_grant"})
                    return
                audience, scope = binding["audience"], binding["scope"]
                refresh = field("refresh_token")  # no rotation: same refresh token stays valid
            else:
                self._json(400, {"error": "unsupported_grant_type"})
                return
            claims = authority._issue_for_grant(client_id=field("client_id"), scope=scope, audience=audience)
            token = authority._sign(claims)
            # `aud` is logged after token_overrides so tests can assert the
            # audience the minted token actually carries.
            authority._log({"endpoint": "/token", "grant_type": grant_type,
                            "client_id": field("client_id"), "scope": scope, "aud": claims["aud"],
                            "resource_param": field("resource") or None})
            self._json(200, {"access_token": token, "token_type": "Bearer", "expires_in": _TOKEN_TTL,
                             "scope": scope, "refresh_token": refresh})

        def _pkce_ok(self, binding: dict[str, str], verifier: str) -> bool:
            if not verifier:
                return False
            if binding["method"] == "S256":
                digest = hashlib.sha256(verifier.encode()).digest()
                expected = base64.urlsafe_b64encode(digest).decode().rstrip("=")
            else:  # plain
                expected = binding["challenge"]
            return secrets.compare_digest(expected, binding["challenge"])

    return Handler
