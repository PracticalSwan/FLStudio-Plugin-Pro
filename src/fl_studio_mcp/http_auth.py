"""JWKS-backed bearer verification for the Streamable HTTP entry point (Batch 05).

Minimal OAuth 2.1 resource-server support per the MCP authorization spec: tokens
are JWTs issued by a separate authorization server; this module only validates
them against the issuer's published JWKS and never issues, proxies, or stores
tokens. The SDK serves the RFC 9728 protected-resource metadata document and the
WWW-Authenticate challenges when `auth=` is configured on the MCPServer.

Configuration (read by build_app, not here): FLMCP_OAUTH_ISSUER, FLMCP_OAUTH_RESOURCE,
FLMCP_OAUTH_SCOPES, FLMCP_OAUTH_JWKS_URI.
"""
from __future__ import annotations

import time
from typing import Any

import jwt
from httpx2 import AsyncClient
from mcp.server.auth.provider import AccessToken, TokenVerifier

_JWKS_CACHE_TTL = 300.0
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
        try:
            claims = jwt.decode(
                token, self._keys[kid], algorithms=list(_ALGORITHMS),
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
        stale = time.monotonic() - self._fetched_at > _JWKS_CACHE_TTL
        if kid in self._keys and not stale:
            return True
        # Unknown key or stale cache: the issuer may have rotated keys.
        await self._refresh_keys()
        return kid in self._keys

    async def _refresh_keys(self) -> None:
        data = await self._fetch_jwks()
        self._keys = {entry["kid"]: jwt.PyJWK(entry).key
                      for entry in data.get("keys", []) if entry.get("kid")}
        self._fetched_at = time.monotonic()

    async def _fetch_jwks(self) -> dict[str, Any]:
        async with AsyncClient(timeout=_JWKS_FETCH_TIMEOUT) as client:
            response = await client.get(self.jwks_uri)
            response.raise_for_status()
            return response.json()
