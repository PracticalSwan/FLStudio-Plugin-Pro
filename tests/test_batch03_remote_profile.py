"""The dedicated remote profile is a policy boundary, not tool discovery."""
import json
from unittest.mock import Mock

import pytest
from anyio import run
from mcp.client import Client

from fl_studio_mcp import __version__ as BRIDGE_VERSION
from fl_studio_mcp.server import build_app


IDENTITY = {"controller": "123:test", "project": 3}


def test_prompts_get_is_invalid_params_on_restricted_profile(monkeypatch, tmp_path):
    """Restricted profiles expose no prompts; prompts/get answers -32602 on
    both protocol eras instead of the SDK's internal-error mapping."""
    from mcp.shared.exceptions import MCPError
    from mcp.types import INVALID_PARAMS

    monkeypatch.setenv("FLMCP_REMOTE_PROFILE", "read")
    monkeypatch.delenv("FLMCP_REMOTE_TARGET", raising=False)
    monkeypatch.setenv("FLMCP_TOOLSETS", "compact")
    monkeypatch.setenv("FLMCP_BRIDGE_DIR", str(tmp_path))

    async def exercise(mode):
        async with Client(build_app(), mode=mode) as app:
            try:
                await app.get_prompt("no_such_prompt", {})
                return "no-error"
            except MCPError as exc:
                return exc.code

    assert run(exercise, "2026-07-28") == INVALID_PARAMS
    assert run(exercise, "legacy") == INVALID_PARAMS


@pytest.mark.parametrize("profile, expected", [
    ("read", {"remote_health", "remote_project_metadata", "remote_transport_status"}),
    ("tempo", {"remote_health", "remote_project_metadata", "remote_transport_status", "remote_set_tempo"}),
])
def test_remote_discovery_cannot_escalate(monkeypatch, tmp_path, profile, expected):
    monkeypatch.setenv("FLMCP_REMOTE_PROFILE", profile)
    monkeypatch.setenv("FLMCP_REMOTE_TARGET", json.dumps(IDENTITY))
    monkeypatch.setenv("FLMCP_REMOTE_TEMPOS", "126,127")
    monkeypatch.setenv("FLMCP_TOOLSETS", "all,compact,unsupported")
    monkeypatch.setenv("FLMCP_BRIDGE_DIR", str(tmp_path))
    monkeypatch.setenv("FLMCP_DISABLE_TOOLS", "")
    from fl_studio_mcp import bridge_client
    dispatch = Mock(side_effect=AssertionError("prohibited dispatch"))
    monkeypatch.setattr(bridge_client.BridgeClient, "_exchange", dispatch)

    async def exercise():
        async with Client(build_app()) as app:
            assert {t.name for t in (await app.list_tools()).tools} == expected
            assert not (await app.list_resources()).resources
            assert not (await app.list_prompts()).prompts
            for name, args in [
                ("fl_enable_toolsets", {"enable":["all"]}),
                ("fl_call_raw", {"action":"transport.record"}),
                ("fl_batch", {"actions":[{"action":"transport.start"}]}),
                ("fl_audio", {"action":"capture_live"}),
                ("audio_capture_live", {}),
                ("voice_to_piano_roll", {}),
                ("project_inspect_flp", {"path":"private.flp"}),
                ("project_save", {}),
                ("fl_reconnect", {"acknowledge_request_id":"1"}),
                ("fl_rollback", {"dry_run":False}),
            ]:
                assert (await app.call_tool(name,args)).is_error, name
            assert {t.name for t in (await app.list_tools()).tools} == expected
            with pytest.raises(Exception):
                await app.read_resource("fl://playlist")
    run(exercise)
    dispatch.assert_not_called()


@pytest.mark.parametrize("profile", ["invalid", "tempo"])
def test_remote_invalid_config_fails_closed(monkeypatch, profile):
    monkeypatch.setenv("FLMCP_REMOTE_PROFILE", profile)
    monkeypatch.delenv("FLMCP_REMOTE_TARGET", raising=False)
    monkeypatch.delenv("FLMCP_REMOTE_TEMPOS", raising=False)
    with pytest.raises(ValueError):
        build_app()


def test_dedicated_stdio_entrypoint_defaults_to_full(monkeypatch,tmp_path):
    """Operator decision 2026-12-26: with no profile configured, the dedicated
    tunnel entrypoint serves the complete local surface (full default), not the
    reduced read profile."""
    import sys
    from mcp import StdioServerParameters
    monkeypatch.delenv("FLMCP_REMOTE_PROFILE",raising=False)
    monkeypatch.delenv("FLMCP_REMOTE_TARGET",raising=False)
    monkeypatch.delenv("FLMCP_REMOTE_OPERATOR_BOUND", raising=False)
    params=StdioServerParameters(command=sys.executable,
        args=["-m","fl_studio_mcp.remote_profile"],
        env={"FLMCP_BRIDGE_DIR":str(tmp_path/"absent"),
             "FLMCP_TIMEOUT":"0.2","PYTHONUTF8":"1"})
    async def exercise():
        async with Client(params,read_timeout_seconds=20) as app:
            names={t.name for t in (await app.list_tools()).tools}
            # Full local surface: discovery routers and write tools are present.
            assert "fl_ping" in names and "fl_compose" in names
            assert any(n.startswith(("piano_roll_","mixer_","gen_")) for n in names)
            assert "remote_set_tempo" not in names  # restricted-app tool is not served
            # And the restricted refusal class is gone: a read tool that the
            # read profile serves under a different name works normally here.
            assert (await app.call_tool("fl_ping",{})).is_error is False
    run(exercise)


def test_full_profile_lifts_the_remote_policy_exclusions(monkeypatch,tmp_path):
    """Fail-to-pass for the lifted restriction: through the full-profile app, a
    Piano-roll reservation must reach the bridge client instead of dying with
    "Piano Roll excluded from remote profile"."""
    monkeypatch.setenv("FLMCP_REMOTE_PROFILE","full")
    monkeypatch.setenv("FLMCP_TOOLSETS","all")
    monkeypatch.setenv("FLMCP_BRIDGE_DIR",str(tmp_path/"absent"))
    monkeypatch.setenv("FLMCP_BRIDGE_DIR",str(tmp_path/"absent"))
    async def exercise():
        async with Client(build_app()) as app:
            # A mutating native action: the restricted profiles refuse it with
            # "Native action excluded from remote profile"; under full the call
            # passes the policy gate and fails downstream on the (absent) bridge.
            result=await app.call_tool("fl_call_raw",{"action":"mixer.setVolume",
                                                      "params":{"track":1,"volume":0.7}})
            text=str(result.content)
            assert "excluded from remote profile" not in text, text
            assert "bridge unavailable" in text, text
    run(exercise)


def test_read_profile_still_excludes_native_writes(monkeypatch,tmp_path):
    """Control for the lifted restriction: the read profile keeps refusing."""
    monkeypatch.setenv("FLMCP_REMOTE_PROFILE","read")
    monkeypatch.setenv("FLMCP_TOOLSETS","all,compact,unsupported")
    monkeypatch.setenv("FLMCP_BRIDGE_DIR",str(tmp_path/"absent"))
    async def exercise():
        async with Client(build_app()) as app:
            result=await app.call_tool("fl_call_raw",{"action":"mixer.setVolume",
                                                      "params":{"track":1,"volume":0.7}})
            assert "excluded from remote profile" in str(result.content)
    run(exercise)


METADATA = {"title": "t", "channel_count": 1, "pattern_count": 2, "mixer_tracks": 3,
            "ppq": 96, "tempo": 126.0, "selected_pattern": 1}


def _fake_exchange_factory(identity, metadata=METADATA):
    """A plain function (not bound-method compatible) for use with Mock(side_effect=...)."""
    def fake(action, payload):
        if action == "meta.ping":
            return {"protocol": 3, "id": 1, "identity": identity, "ok": True,
                    "result": {"bridge_version": BRIDGE_VERSION, "protocol": 3,
                               "identity": identity, "project_state": "ready",
                               "project_binding_verified": False}}
        if action == "project.metadata":
            return {"protocol": 3, "id": 2, "identity": identity, "ok": True,
                    "result": dict(metadata)}
        raise AssertionError("unexpected: " + action)
    return fake


def _bind_operator(monkeypatch, tmp_path):
    from fl_studio_mcp.remote_profile import project_state

    monkeypatch.setenv("FLMCP_REMOTE_PROFILE", "read")
    monkeypatch.setenv("FLMCP_REMOTE_TARGET", json.dumps(IDENTITY))
    monkeypatch.setenv("FLMCP_REMOTE_OPERATOR_BOUND", "1")
    monkeypatch.setenv("FLMCP_REMOTE_OPERATOR_FINGERPRINT", json.dumps(project_state(METADATA)))
    monkeypatch.setenv("FLMCP_TOOLSETS", "all,compact,unsupported")
    monkeypatch.setenv("FLMCP_DISABLE_TOOLS", "")
    monkeypatch.setenv("FLMCP_BRIDGE_DIR", str(tmp_path))


def _call(name, args):
    async def exercise():
        async with Client(build_app()) as app:
            return await app.call_tool(name, args)
    return run(exercise)


def test_operator_bound_target_passes_gate_identity_drift_still_refuses(monkeypatch, tmp_path):
    """Operator-mediated binding satisfies the target gate without the absent
    native flag; any identity drift still refuses (fail-closed preserved)."""
    from fl_studio_mcp import bridge_client

    _bind_operator(monkeypatch, tmp_path)
    exchange = Mock(side_effect=_fake_exchange_factory(IDENTITY))
    monkeypatch.setattr(bridge_client.BridgeClient, "_exchange", exchange)

    assert not _call("remote_project_metadata", {}).is_error
    # Gate + fingerprint reads: ping and metadata, in that order.
    assert [c.args[0] for c in exchange.call_args_list] == ["meta.ping", "project.metadata", "project.metadata"]

    drift = Mock(side_effect=_fake_exchange_factory(dict(IDENTITY, controller="999:drift")))
    monkeypatch.setattr(bridge_client.BridgeClient, "_exchange", drift)
    refused = _call("remote_project_metadata", {})
    assert refused.is_error and "approved ready generation" in str(refused.content)
    assert [c.args[0] for c in drift.call_args_list] == ["meta.ping"]


@pytest.mark.parametrize("replaced", [
    {"title": "Other project"},            # File > Open
    {"title": "", "channel_count": 1, "pattern_count": 1, "mixer_tracks": 2, "ppq": 345},  # File > New
    {"channel_count": 7}, {"pattern_count": 9}, {"mixer_tracks": 125}, {"ppq": 345},
])
def test_operator_bound_fingerprint_drift_refuses_every_bound_tool(monkeypatch, tmp_path, replaced):
    """A same-process transition keeps the controller generation on API 45, so
    identity still matches; the approved fingerprint must catch the new project."""
    from fl_studio_mcp import bridge_client

    _bind_operator(monkeypatch, tmp_path)
    monkeypatch.setattr(bridge_client.BridgeClient, "_exchange", Mock(side_effect=_fake_exchange_factory(IDENTITY)))
    assert not _call("remote_project_metadata", {}).is_error
    health = _call("remote_health", {}).structured_content
    assert health["approval_state_matches"] is True

    exchange = Mock(side_effect=_fake_exchange_factory(IDENTITY, {**METADATA, **replaced}))
    monkeypatch.setattr(bridge_client.BridgeClient, "_exchange", exchange)
    for name in ("remote_project_metadata", "remote_transport_status"):
        refused = _call(name, {})
        assert refused.is_error and "re-approval" in str(refused.content), (replaced, name)
    # The gate stops every dispatch beyond its own ping + fingerprint reads.
    assert {c.args[0] for c in exchange.call_args_list} == {"meta.ping", "project.metadata"}
    # remote_health stays available so the remote side can diagnose the refusal.
    health = _call("remote_health", {})
    assert not health.is_error and health.structured_content["operator_bound"] is True
    assert health.structured_content["target_matches"] is True
    assert health.structured_content["approval_state_matches"] is False


@pytest.mark.parametrize("fingerprint", [
    None, "", "{}", "not json", '{"title":"t"}',
    '{"title":"t","channel_count":1,"pattern_count":2,"mixer_tracks":3,"ppq":null}',
    '{"title":null,"channel_count":1,"pattern_count":2,"mixer_tracks":3,"ppq":96}',
    '{"title":"t","channel_count":true,"pattern_count":2,"mixer_tracks":3,"ppq":96}',
])
def test_operator_flag_without_complete_fingerprint_fails_closed(monkeypatch, fingerprint):
    """The marker alone (or with a partial/weak record) can never satisfy the gate."""
    monkeypatch.setenv("FLMCP_REMOTE_PROFILE", "read")
    monkeypatch.setenv("FLMCP_REMOTE_TARGET", json.dumps(IDENTITY))
    monkeypatch.setenv("FLMCP_REMOTE_OPERATOR_BOUND", "1")
    if fingerprint is None:
        monkeypatch.delenv("FLMCP_REMOTE_OPERATOR_FINGERPRINT", raising=False)
    else:
        monkeypatch.setenv("FLMCP_REMOTE_OPERATOR_FINGERPRINT", fingerprint)
    with pytest.raises(ValueError, match="Operator binding"):
        build_app()


def test_operator_binding_without_target_fails_closed(monkeypatch):
    from fl_studio_mcp.remote_profile import project_state

    monkeypatch.setenv("FLMCP_REMOTE_PROFILE", "read")
    monkeypatch.delenv("FLMCP_REMOTE_TARGET", raising=False)
    monkeypatch.setenv("FLMCP_REMOTE_OPERATOR_BOUND", "1")
    monkeypatch.setenv("FLMCP_REMOTE_OPERATOR_FINGERPRINT", json.dumps(project_state(METADATA)))
    with pytest.raises(ValueError, match="Operator binding"):
        build_app()


def test_build_app_never_serves_remote_profile_unauthenticated_http(monkeypatch):
    monkeypatch.setenv("FLMCP_REMOTE_PROFILE", "read")
    monkeypatch.delenv("FLMCP_REMOTE_TARGET", raising=False)
    monkeypatch.delenv("FLMCP_OAUTH_ISSUER", raising=False)
    with pytest.raises(ValueError, match="requires OAuth or a static token"):
        build_app(http=True)
