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
"""
from __future__ import annotations

import time
from typing import Any

import anyio
import jwt
from httpx2 import AsyncClient
from mcp.server.auth.provider import AccessToken, TokenVerifier

_JWKS_CACHE_TTL = 300.0
_JWKS_FAILURE_TTL = 5.0
_JWKS_FETCH_TIMEOUT = 10.0
_LEEWAY = 30.0
_ALGORITHMS = ("RS256", "ES256")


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
        scope_claim = claims.get("scope") or claims.get("scp") or ""
        resource = claims.get("resource")
        return AccessToken(
            token=token,
            client_id=str(claims.get("client_id") or claims.get("azp") or claims.get("sub", "")),
            scopes=[s for s in str(scope_claim).split() if s],
            expires_at=int(claims["exp"]),
            resource=resource if isinstance(resource, str) else self.audience,
            subject=claims.get("sub"),
            claims=claims,
        )

    async def _ensure_key(self, kid: object) -> bool:
        if not kid:
            return False
        now = time.monotonic()
        if kid in self._keys and now - self._fetched_at <= _JWKS_CACHE_TTL:
            return True
        if now - self._failed_at <= _JWKS_FAILURE_TTL:
            # A recent fetch attempt failed (or the key was not present): do not
            # hammer the issuer per request. Fail closed for this token.
            return kid in self._keys
        async with self._refresh_lock:
            now = time.monotonic()
            if kid in self._keys and now - self._fetched_at <= _JWKS_CACHE_TTL:
                return True
            if now - self._failed_at <= _JWKS_FAILURE_TTL:
                return kid in self._keys
            try:
                await self._refresh_keys()
                return kid in self._keys
            except Exception:
                # Network down, issuer 5xx, malformed JWKS: degrade to rejection
                # for a short window instead of surfacing a 500 per request.
                self._failed_at = now
                return kid in self._keys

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
