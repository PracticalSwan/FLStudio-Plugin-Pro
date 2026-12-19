"""JWKS-backed bearer verification for the Streamable HTTP entry point (Batch 05).

Minimal OAuth 2.1 resource-server support per the MCP authorization spec: tokens
are JWTs issued by a separate authorization server; this module only validates
them against the issuer's published JWKS and never issues, proxies, or stores
tokens. The SDK serves the RFC 9728 protected-resource metadata document and the
WWW-Authenticate challenges when `auth=` is configured on the MCPServer.

Configuration (read by build_app, not here): FLMCP_OAUTH_ISSUER, FLMCP_OAUTH_RESOURCE,
FLMCP_OAUTH_SCOPES, FLMCP_OAUTH_JWKS_URI.

Failure posture: transient JWKS-fetch failures and malformed JWKS content degrade
to token rejection (None) instead of 500s; concurrent unknown-kid refreshes are
coalesced behind a lock so a request flood cannot amplify into one outbound fetch
per request.

Both HTTP surfaces (the full local server and the restricted remote profile) take
their authentication from this module: `oauth_kwargs()` wires the SDK's auth
middleware (RFC 9728 metadata, 401 challenges, scope enforcement) and
`require_bearer()` adds the loopback static token. Neither is installed for stdio.
"""
from __future__ import annotations

import hmac
import os
import time
from collections.abc import Callable
from typing import Any

import anyio
import jwt
from httpx2 import AsyncClient
from mcp.server.auth.provider import AccessToken, TokenVerifier
from mcp.shared.exceptions import MCPError

_JWKS_CACHE_TTL = 300.0
_JWKS_FAILURE_TTL = 5.0
_JWKS_FETCH_TIMEOUT = 10.0
_LEEWAY = 30.0
_ALGORITHMS = ("RS256", "ES256")


def _normalized_scopes(claims: dict[str, Any]) -> list[str]:
    """Normalize the token's scope claim for AccessToken.scopes.

    OAuth 2.0 defines `scope` as a space-separated string; some issuers instead
    send an RFC 8707-style array (commonly `scp`). Accept either: a string is
    split on whitespace, and every string item of an array is split too, so
    both `["read", "write"]` and `["read write"]` normalize identically. Any
    other claim shape is malformed and yields no scopes, so SDK scope
    enforcement fails closed.
    """
    claim = claims.get("scope") or claims.get("scp")
    if isinstance(claim, str):
        return [s for s in claim.split() if s]
    if isinstance(claim, (list, tuple)):
        items: list[str] = []
        for entry in claim:
            if isinstance(entry, str):
                items.extend(s for s in entry.split() if s)
        return items
    return []


def oauth_kwargs() -> dict[str, Any]:
    """MCPServer auth kwargs when FLMCP_OAUTH_ISSUER is configured.

    The SDK serves the RFC 9728 protected-resource metadata document and proper
    401 `WWW-Authenticate` challenges; JwksTokenVerifier validates issued JWTs
    against the issuer's JWKS. An authorization server is always external: this
    project never issues, proxies, or stores tokens.
    """
    issuer = os.environ.get("FLMCP_OAUTH_ISSUER")
    if not issuer:
        return {}
    from mcp.server.auth.settings import AuthSettings

    resource = os.environ.get("FLMCP_OAUTH_RESOURCE") or "http://127.0.0.1:8420"
    scopes = [s.strip() for s in os.environ.get("FLMCP_OAUTH_SCOPES", "").split(",") if s.strip()]
    auth = AuthSettings(
        issuer_url=issuer,
        resource_server_url=resource,
        required_scopes=scopes or None,
        validate_token_resource=False,
    )
    verifier = JwksTokenVerifier(
        issuer=issuer, audience=resource,
        jwks_uri=os.environ.get("FLMCP_OAUTH_JWKS_URI") or None,
    )
    return {"auth": auth, "token_verifier": verifier}


def bearer_error(ctx: Any, token: str | None) -> str | None:
    """Return an error message when an HTTP-transport request lacks the static
    `token`. Stdio requests carry no HTTP request object and always pass."""
    if token is None:
        return None
    request = getattr(ctx, "request", None)
    if request is None:
        return None
    headers = getattr(request, "headers", None)
    authorization = headers.get("authorization") if headers is not None else None
    # RFC 7235: the auth-scheme is case-insensitive; the token comparison is exact.
    if (authorization and authorization[:7].lower() == "bearer "
            and _same(authorization[7:], token)):
        return None
    return "Unauthorized: missing or invalid bearer token"


def _same(presented: str, secret: str) -> bool:
    """Constant-time comparison; bytes because compare_digest rejects non-ASCII str."""
    return hmac.compare_digest(presented.encode("utf-8"), secret.encode("utf-8"))


def require_bearer(token: Callable[[], str | None]) -> Callable[[Any, Any], Any]:
    """MCPServer middleware guarding every HTTP method behind the static token.

    `token` is read per request, so the middleware can be built before the value
    is assigned; each request is judged against whatever is configured then.
    """
    async def middleware(ctx: Any, call_next: Callable[[Any], Any]) -> Any:
        error = bearer_error(ctx, token())
        if error is not None:
            raise MCPError(code=-32000, message=error)
        return await call_next(ctx)
    return middleware


_UNAUTHORIZED = (b'{"jsonrpc":"2.0","id":null,"error":{"code":-32000,'
                 b'"message":"Unauthorized: missing or invalid bearer token"}}')


def _carries_token(scope: dict[str, Any], secret: str) -> bool:
    """Exactly one Authorization header, and it carries the static token."""
    presented = [value for name, value in scope.get("headers") or () if name == b"authorization"]
    return (len(presented) == 1 and presented[0][:7].lower() == b"bearer "
            and hmac.compare_digest(presented[0][7:], secret.encode("utf-8")))


def bearer_asgi_middleware(app: Callable[..., Any], token: Callable[[], str | None]) -> Callable[..., Any]:
    """Pure ASGI wrapper in front of the whole HTTP app for static-token mode.

    The per-request middleware above only sees JSON-RPC requests inside a POST;
    the standalone SSE `GET /mcp` (and any other method or path) never reaches
    it. This wrapper refuses every unauthenticated request with 401 before any
    routing, session or stream is created. It logs nothing itself; the ASGI
    server's access log still records method, path and status.
    """
    async def guarded(scope: dict[str, Any], receive: Callable[[], Any],
                      send: Callable[[Any], Any]) -> None:
        secret = token()
        if scope.get("type") == "http" and secret is not None and not _carries_token(scope, secret):
            await send({"type": "http.response.start", "status": 401, "headers": [
                (b"content-type", b"application/json"),
                (b"www-authenticate", b"Bearer"),
                (b"content-length", str(len(_UNAUTHORIZED)).encode("ascii"))]})
            await send({"type": "http.response.body", "body": _UNAUTHORIZED})
            return
        await app(scope, receive, send)
    return guarded


class JwksTokenVerifier(TokenVerifier):
    """Validate RS256/ES256 JWTs against the authorization server's JWKS.

    The token must carry `aud` == `audience` (RFC 8707 resource indicator), a
    matching `iss`, a non-expired `exp`, and a `sub`. Scope enforcement is left
    to the SDK when `required_scopes` is configured on AuthSettings; the scope
    claim is surfaced on the AccessToken either way.
    """

    def __init__(self, issuer: str, audience: str, jwks_uri: str | None = None,
                 leeway: float = _LEEWAY):
        self.issuer = issuer
        self.audience = audience
        self.jwks_uri = jwks_uri or issuer.rstrip("/") + "/.well-known/jwks.json"
        self.leeway = leeway
        self._keys: dict[str, Any] = {}
        self._fetched_at = float("-inf")
        self._failed_at = float("-inf")
        self._refresh_lock = anyio.Lock()

    async def verify_token(self, token: str) -> AccessToken | None:
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError:
            return None
        if header.get("alg") not in _ALGORITHMS:
            return None
        kid = header.get("kid")
        if not await self._ensure_key(kid):
            return None
        key = self._keys.get(kid)
        if key is None:
            return None
        try:
            claims = jwt.decode(
                token, key, algorithms=list(_ALGORITHMS),
                audience=self.audience, issuer=self.issuer, leeway=self.leeway,
                options={"require": ["exp", "iss", "aud", "sub"]},
            )
        except jwt.PyJWTError:
            return None
        resource = claims.get("resource")
        return AccessToken(
            token=token,
            client_id=str(claims.get("client_id") or claims.get("azp") or claims.get("sub", "")),
            scopes=_normalized_scopes(claims),
            expires_at=int(claims["exp"]),
            resource=resource if isinstance(resource, str) else self.audience,
            subject=claims.get("sub"),
            claims=claims,
        )

    async def _ensure_key(self, kid: object) -> bool:
        if not isinstance(kid, str) or not kid:
            return False
        now = time.monotonic()
        if kid in self._keys and now - self._fetched_at <= _JWKS_CACHE_TTL:
            return True
        if now - self._failed_at <= _JWKS_FAILURE_TTL:
            # A recent fetch attempt failed (or the key was not present): do not
            # hammer the issuer per request, and never resurrect a key that is
            # past its cache TTL or was not fetched at all — fail closed. The
            # bounded window also delays a legitimately rotated key by at most
            # _JWKS_FAILURE_TTL after someone forced a fetch that lacked it.
            return False
        async with self._refresh_lock:
            now = time.monotonic()
            if kid in self._keys and now - self._fetched_at <= _JWKS_CACHE_TTL:
                return True
            if now - self._failed_at <= _JWKS_FAILURE_TTL:
                return False
            try:
                await self._refresh_keys()
            except Exception:
                # Network down, issuer 5xx, malformed JWKS: fail closed for a
                # short bounded window instead of surfacing a 500 per request
                # or accepting cached keys beyond the cache TTL.
                self._failed_at = now
                return False
            if kid not in self._keys:
                # A refresh that still lacks the kid is a failure too: without
                # this, each sequential unknown-kid token would force one fetch.
                self._failed_at = now
                return False
            return True

    async def _refresh_keys(self) -> None:
        data = await self._fetch_jwks()
        keys: dict[str, Any] = {}
        if isinstance(data, dict):
            for entry in data.get("keys", []) if isinstance(data.get("keys"), list) else []:
                if not isinstance(entry, dict) or not entry.get("kid"):
                    continue
                try:
                    keys[entry["kid"]] = jwt.PyJWK(entry).key
                except (jwt.PyJWTError, ValueError, TypeError):
                    continue  # skip malformed or unsupported single entries
        self._keys = keys
        self._fetched_at = time.monotonic()

    async def _fetch_jwks(self) -> dict[str, Any]:
        async with AsyncClient(timeout=_JWKS_FETCH_TIMEOUT) as client:
            response = await client.get(self.jwks_uri)
            response.raise_for_status()
            return response.json()
