"""OAuth 2.1 resource-server verification (Batch 05): JWKS JWT validation and
build_app auth wiring. RSA material is generated per-test; no network is used."""
from __future__ import annotations

import anyio
import json
import time

import jwt
import pytest
from anyio import run

pytest.importorskip("jwt")
pytest.importorskip("cryptography")

from cryptography.hazmat.primitives.asymmetric import rsa  # noqa: E402
from jwt.algorithms import RSAAlgorithm  # noqa: E402

from fl_studio_mcp import server as server_module
from fl_studio_mcp.http_auth import (  # noqa: E402
    _JWKS_CACHE_TTL, JwksTokenVerifier, _normalized_scopes)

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


def test_non_string_kid_is_rejected_instead_of_raising(monkeypatch):
    """A crafted JOSE header (kid as an object; PyJWT itself refuses to encode
    one) must yield a clean rejection, not an unauthenticated 500 from an
    unhashable lookup."""
    import base64

    private_key, jwks = _make_key_and_jwks()
    verifier = _verifier_with(monkeypatch, jwks)

    def segment(obj):
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).rstrip(b"=").decode("ascii")

    crafted = ".".join([
        segment({"alg": "RS256", "typ": "JWT", "kid": {"x": 1}}),
        segment({"iss": ISSUER, "aud": AUDIENCE, "sub": "x", "exp": int(time.time()) + 600}),
        segment({"not": "a signature"}),
    ])

    async def exercise():
        return await verifier.verify_token(crafted)

    assert run(exercise) is None


def test_unknown_kid_after_successful_refresh_is_negatively_cached(monkeypatch):
    """A refresh that succeeds but still lacks the requested kid is a failure
    too: sequential unknown-kid tokens must not force one issuer fetch each."""
    private_key, jwks = _make_key_and_jwks()
    verifier = JwksTokenVerifier(issuer=ISSUER, audience=AUDIENCE)
    fetches = []

    async def ok_fetch():
        fetches.append(1)
        return jwks

    monkeypatch.setattr(verifier, "_fetch_jwks", ok_fetch)
    token = _token(private_key, headers={"kid": "never-published"})

    async def exercise():
        outcomes = [await verifier.verify_token(token) for _ in range(5)]
        assert outcomes == [None] * 5
        assert len(fetches) == 1, "an absent kid must be negatively cached"
        # A known kid is still served from the cache during the failure window.
        return await verifier.verify_token(_token(private_key))

    assert run(exercise) is not None and len(fetches) == 1


def test_expired_cache_with_failed_refresh_fails_closed(monkeypatch):
    """A cached key past its TTL must not outlive a failed JWKS refresh: an
    issuer outage rejects tokens rather than accepting stale keys from the
    expired cache, and the bounded failure window does not refetch."""
    private_key, jwks = _make_key_and_jwks()
    verifier = JwksTokenVerifier(issuer=ISSUER, audience=AUDIENCE)
    calls = []
    token = _token(private_key)

    async def ok_fetch():
        calls.append("ok")
        return jwks

    async def failing_fetch():
        calls.append("fail")
        raise ConnectionError("issuer unreachable")

    monkeypatch.setattr(verifier, "_fetch_jwks", ok_fetch)

    async def exercise():
        assert await verifier.verify_token(token) is not None  # populates the cache
        verifier._fetched_at = time.monotonic() - (_JWKS_CACHE_TTL + 1)
        monkeypatch.setattr(verifier, "_fetch_jwks", failing_fetch)
        outcomes = [await verifier.verify_token(token) for _ in range(3)]
        assert outcomes == [None, None, None], outcomes
        assert len(calls) == 2, "one failed refresh, then the bounded failure window"

        # Recovery: when the issuer answers again, the key is re-fetched and
        # the same token is accepted.
        verifier._failed_at = float("-inf")
        monkeypatch.setattr(verifier, "_fetch_jwks", ok_fetch)
        return await verifier.verify_token(token)

    assert run(exercise) is not None


def test_revoked_key_is_rejected_when_refresh_drops_it(monkeypatch):
    """Revocation: once the cache is past its TTL, a refresh that no longer
    lists the kid rejects the once-cached key instead of serving it."""
    private_key, jwks = _make_key_and_jwks()
    verifier = JwksTokenVerifier(issuer=ISSUER, audience=AUDIENCE)
    fetches = []
    token = _token(private_key)

    async def counting_fetch():
        fetches.append(1)
        return {"keys": []} if len(fetches) > 1 else jwks

    monkeypatch.setattr(verifier, "_fetch_jwks", counting_fetch)

    async def exercise():
        assert await verifier.verify_token(token) is not None  # published key accepted
        verifier._fetched_at = time.monotonic() - (_JWKS_CACHE_TTL + 1)
        first = await verifier.verify_token(token)  # refresh drops the kid
        second = await verifier.verify_token(token)  # negative-cached, no fetch
        return first, second

    first, second = run(exercise)
    assert first is None and second is None
    assert len(fetches) == 2, "the dropped kid is negatively cached"


def test_concurrent_refresh_performs_a_single_fetch(monkeypatch):
    """Parallel verifications share one refresh behind the lock and all serve
    the refreshed key."""
    private_key, jwks = _make_key_and_jwks()
    verifier = JwksTokenVerifier(issuer=ISSUER, audience=AUDIENCE)
    fetches = []
    token = _token(private_key)

    async def counting_fetch():
        fetches.append(1)
        await anyio.sleep(0.05)  # widen the overlap window
        return jwks

    monkeypatch.setattr(verifier, "_fetch_jwks", counting_fetch)

    async def exercise():
        assert await verifier.verify_token(token) is not None
        verifier._fetched_at = time.monotonic() - (_JWKS_CACHE_TTL + 1)
        results = []

        async def one():
            results.append(await verifier.verify_token(token))

        async with anyio.create_task_group() as group:
            for _ in range(4):
                group.start_soon(one)
        return results

    results = run(exercise)
    assert all(r is not None for r in results)
    assert len(fetches) == 2, "initial fill plus exactly one shared refresh"


def test_scope_claim_normalization():
    """`scope` and array-valued `scp` normalize to the same list; malformed
    claim shapes yield no scopes (fail closed), never a stringified repr."""
    assert _normalized_scopes({"scope": "flstudio:read flstudio:write"}) == [
        "flstudio:read", "flstudio:write"]
    assert _normalized_scopes({"scp": ["flstudio:read", "flstudio:write"]}) == [
        "flstudio:read", "flstudio:write"]
    assert _normalized_scopes({"scp": ["read write"]}) == ["read", "write"]
    assert _normalized_scopes({"scope": "a", "scp": ["b"]}) == ["a"]
    assert _normalized_scopes({"scp": [1, None, "x"]}) == ["x"]
    assert _normalized_scopes({"scope": 42}) == []
    assert _normalized_scopes({}) == []


def test_array_scp_token_gets_normalized_scopes(monkeypatch):
    """End to end: an array `scp` claim arrives as real scopes, not a
    stringified Python list split on whitespace."""
    private_key, jwks = _make_key_and_jwks()
    verifier = _verifier_with(monkeypatch, jwks)
    now = int(time.time())
    claims = {"iss": ISSUER, "aud": AUDIENCE, "sub": "user-1", "exp": now + 600,
              "client_id": "my-client", "scp": ["flstudio:read", "flstudio:write"]}
    token = jwt.encode(claims, private_key, algorithm="RS256", headers={"kid": KID})

    async def exercise():
        return await verifier.verify_token(token)

    access = run(exercise)
    assert access is not None
    assert access.scopes == ["flstudio:read", "flstudio:write"]


def test_main_refuses_restricted_profile_http_without_authentication(monkeypatch):
    """Over HTTP the restricted remote profile needs OAuth or a token like the
    full server; stdio (the dedicated tunnel) is unchanged."""
    monkeypatch.delenv("FLMCP_HTTP_TOKEN", raising=False)
    monkeypatch.delenv("FLMCP_OAUTH_ISSUER", raising=False)
    monkeypatch.setenv("FLMCP_REMOTE_PROFILE", "read")
    with pytest.raises(SystemExit, match="FLMCP_HTTP_TOKEN"):
        server_module.main(http=True)


def test_main_refuses_full_surface_on_non_loopback(monkeypatch):
    """The unrestricted local surface stays local-only: a non-loopback bind must
    select a restricted remote profile, whatever the authentication. Pre-fix,
    this call reached the (stubbed) serve with the full surface and a bearer
    token installed."""
    monkeypatch.setenv("FLMCP_HTTP_TOKEN", "x" * 40)
    monkeypatch.setenv("FLMCP_HTTP_ALLOW_REMOTE", "1")
    monkeypatch.delenv("FLMCP_REMOTE_PROFILE", raising=False)
    monkeypatch.delenv("FLMCP_OAUTH_ISSUER", raising=False)
    monkeypatch.setattr(server_module, "_serve_http", lambda *args, **kwargs: None)
    with pytest.raises(SystemExit, match="non-loopback"):
        server_module.main(http=True, host="192.0.2.1", port=8420)
    assert server_module._HTTP_BEARER_TOKEN is None, "refusal must precede any auth wiring"


def test_restricted_profile_http_without_auth_fails_at_build(monkeypatch, tmp_path):
    """Even a caller that skips main() cannot obtain an unauthenticated HTTP app."""
    from fl_studio_mcp.server import build_app

    monkeypatch.setenv("FLMCP_REMOTE_PROFILE", "read")
    monkeypatch.delenv("FLMCP_REMOTE_TARGET", raising=False)
    monkeypatch.delenv("FLMCP_OAUTH_ISSUER", raising=False)
    monkeypatch.setenv("FLMCP_BRIDGE_DIR", str(tmp_path))
    with pytest.raises(ValueError, match="requires OAuth or a static token"):
        build_app(http=True)
    monkeypatch.setenv("FLMCP_OAUTH_ISSUER", ISSUER)
    monkeypatch.setenv("FLMCP_OAUTH_RESOURCE", AUDIENCE)
    assert build_app(http=True) is not None  # OAuth authenticates the HTTP surface
    monkeypatch.delenv("FLMCP_OAUTH_ISSUER")
    server_module._HTTP_BEARER_TOKEN = "loopback-token"
    try:
        assert build_app(http=True) is not None  # loopback static token authenticates
    finally:
        server_module._HTTP_BEARER_TOKEN = None
