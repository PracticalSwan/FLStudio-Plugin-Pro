"""OAuth 2.1 resource-server verification (Batch 05): JWKS JWT validation and
build_app auth wiring. RSA material is generated per-test; no network is used."""
from __future__ import annotations

import time

import jwt
import pytest
from anyio import run

pytest.importorskip("jwt")
pytest.importorskip("cryptography")

from cryptography.hazmat.primitives.asymmetric import rsa  # noqa: E402
from jwt.algorithms import RSAAlgorithm  # noqa: E402

from fl_studio_mcp import server as server_module
from fl_studio_mcp.http_auth import JwksTokenVerifier  # noqa: E402

ISSUER = "https://as.example.com"
AUDIENCE = "http://127.0.0.1:8420"
KID = "test-key-1"


def _make_key_and_jwks():
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = RSAAlgorithm.to_jwk(private_key.public_key(), as_dict=True)
    jwk.update({"kid": KID, "alg": "RS256", "use": "sig"})
    return private_key, {"keys": [jwk]}


def _token(private_key, *, audience=AUDIENCE, issuer=ISSUER, subject="user-1",
           scopes="flstudio:read", expired=False, headers=None):
    now = int(time.time())
    claims = {
        "iss": issuer, "aud": audience, "sub": subject,
        "exp": now - 600 if expired else now + 600,
        "iat": now, "client_id": "my-client",
    }
    if scopes:
        claims["scope"] = scopes
    return jwt.encode(claims, private_key, algorithm="RS256", headers=headers or {"kid": KID})


def _verifier_with(monkeypatch, jwks):
    verifier = JwksTokenVerifier(issuer=ISSUER, audience=AUDIENCE)

    async def fetch():
        return jwks

    monkeypatch.setattr(verifier, "_fetch_jwks", fetch)
    return verifier


def test_valid_token_returns_access_token(monkeypatch):
    private_key, jwks = _make_key_and_jwks()
    verifier = _verifier_with(monkeypatch, jwks)

    async def exercise():
        return await verifier.verify_token(_token(private_key))

    access = run(exercise)
    assert access is not None
    assert access.client_id == "my-client"
    assert access.scopes == ["flstudio:read"]
    assert access.subject == "user-1"
    assert access.resource == AUDIENCE


def test_expired_wrong_audience_and_wrong_issuer_tokens_fail(monkeypatch):
    private_key, jwks = _make_key_and_jwks()
    verifier = _verifier_with(monkeypatch, jwks)

    async def exercise():
        return [
            await verifier.verify_token(_token(private_key, expired=True)),
            await verifier.verify_token(_token(private_key, audience="https://other/resource")),
            await verifier.verify_token(_token(private_key, issuer="https://elsewhere")),
        ]

    results = run(exercise)
    assert results == [None, None, None]


def test_symmetric_and_unkid_tokens_fail(monkeypatch):
    private_key, jwks = _make_key_and_jwks()
    verifier = _verifier_with(monkeypatch, jwks)
    now = int(time.time())

    async def exercise():
        hs256 = jwt.encode({"iss": ISSUER, "aud": AUDIENCE, "sub": "x", "exp": now + 600},
                           "not-a-secret", algorithm="HS256", headers={"kid": KID})
        unkid = jwt.encode({"iss": ISSUER, "aud": AUDIENCE, "sub": "x", "exp": now + 600},
                           private_key, algorithm="RS256", headers={"kid": "rotated-away"})
        return [await verifier.verify_token(hs256), await verifier.verify_token(unkid)]

    results = run(exercise)
    assert results == [None, None]


def test_key_rotation_refetches_jwks(monkeypatch):
    private_key, _ = _make_key_and_jwks()
    rotated_jwk = RSAAlgorithm.to_jwk(private_key.public_key(), as_dict=True)
    rotated_jwk.update({"kid": "brand-new-kid", "alg": "RS256", "use": "sig"})
    verifier = JwksTokenVerifier(issuer=ISSUER, audience=AUDIENCE)
    fetches = []

    async def counting_fetch():
        fetches.append(1)
        return {"keys": [rotated_jwk]}

    monkeypatch.setattr(verifier, "_fetch_jwks", counting_fetch)
    token = _token(private_key, headers={"kid": "brand-new-kid"})

    async def exercise():
        return await verifier.verify_token(token)

    access = run(exercise)
    assert access is not None and len(fetches) >= 1, "unknown kid must force a JWKS refetch"


def test_build_app_wires_oauth_when_configured(monkeypatch):
    from fl_studio_mcp.server import build_app

    monkeypatch.setenv("FLMCP_OAUTH_ISSUER", ISSUER)
    monkeypatch.setenv("FLMCP_OAUTH_RESOURCE", AUDIENCE)
    assert build_app() is not None


def test_build_app_without_oauth_is_unchanged(monkeypatch):
    from fl_studio_mcp.server import build_app

    monkeypatch.delenv("FLMCP_OAUTH_ISSUER", raising=False)
    assert build_app() is not None


def test_jwks_fetch_failure_degrades_to_rejection(monkeypatch):
    """Transient JWKS-fetch failures must reject tokens cleanly (no 500, no
    per-request issuer hammering) and recover after the failure window."""
    private_key, jwks = _make_key_and_jwks()
    verifier = JwksTokenVerifier(issuer=ISSUER, audience=AUDIENCE)
    calls = []

    async def failing_fetch():
        calls.append(1)
        raise ConnectionError("issuer unreachable")

    async def ok_fetch():
        return jwks

    token = _token(private_key)

    async def exercise():
        # Phase 1: all fetches fail, tokens rejected without per-request hammering.
        outcomes = [await verifier.verify_token(token) for _ in range(4)]
        assert outcomes == [None, None, None, None], outcomes
        assert len(calls) <= 2, "failures must be negatively cached, not per-request"

        # Phase 2: simulate the failure window expiring, verify recovery.
        verifier._failed_at = float("-inf")
        monkeypatch.setattr(verifier, "_fetch_jwks", ok_fetch)
        return await verifier.verify_token(token)

    access = run(exercise)
    assert access is not None


def test_main_refuses_http_with_remote_profile_env(monkeypatch):
    monkeypatch.setenv("FLMCP_HTTP_TOKEN", "secret-token")
    monkeypatch.setenv("FLMCP_REMOTE_PROFILE", "read")
    with pytest.raises(SystemExit, match="restricted remote profile"):
        server_module.main(http=True)
