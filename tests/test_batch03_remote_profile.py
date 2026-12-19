"""The dedicated remote profile is a policy boundary, not tool discovery."""
import json
from unittest.mock import Mock

import pytest
from anyio import run
from mcp.client import Client

from fl_studio_mcp.server import build_app


IDENTITY = {"controller": "123:test", "project": 3}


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


def test_dedicated_stdio_entrypoint_defaults_to_restricted_read(monkeypatch,tmp_path):
    import sys
    from mcp import StdioServerParameters
    monkeypatch.delenv("FLMCP_REMOTE_PROFILE",raising=False)
    monkeypatch.delenv("FLMCP_REMOTE_TARGET",raising=False)
    monkeypatch.delenv("FLMCP_REMOTE_OPERATOR_BOUND", raising=False)
    params=StdioServerParameters(command=sys.executable,
        args=["-m","fl_studio_mcp.remote_profile"],
        env={"FLMCP_TOOLSETS":"all,compact,unsupported","FLMCP_BRIDGE_DIR":str(tmp_path/"absent"),
             "FLMCP_TIMEOUT":"0.2","PYTHONUTF8":"1"})
    async def exercise():
        async with Client(params,read_timeout_seconds=15) as app:
            assert {t.name for t in (await app.list_tools()).tools}=={
                "remote_health","remote_project_metadata","remote_transport_status"}
            assert not (await app.list_resources()).resources
            assert not (await app.list_prompts()).prompts
            assert (await app.call_tool("remote_set_tempo",{"bpm":127,"expected_bpm":126})).is_error
            result=await app.call_tool("remote_health",{})
            assert result.is_error and str(tmp_path) not in str(result.content)
    run(exercise)


def _fake_exchange_factory(identity, ready=True):
    """A plain function (not bound-method compatible) for use with Mock(side_effect=...)."""
    def fake(action, payload):
        if action == "meta.ping":
            return {"protocol": 3, "id": 1, "identity": identity, "ok": True,
                    "result": {"bridge_version": "1.0.0+batch02.4", "protocol": 3,
                               "identity": identity, "project_state": "ready",
                               "project_binding_verified": False}}
        if action == "project.metadata":
            return {"protocol": 3, "id": 2, "identity": identity, "ok": True,
                    "result": {"title": "t", "channel_count": 1, "pattern_count": 2,
                               "mixer_tracks": 3, "tempo": 126000}}
        raise AssertionError("unexpected: " + action)
    return fake


def test_operator_bound_target_passes_gate_drift_still_refuses(monkeypatch, tmp_path):
    """Operator-mediated binding satisfies the target gate without the absent
    native flag; any identity drift still refuses (fail-closed preserved)."""
    from fl_studio_mcp import bridge_client

    run = __import__("anyio").run

    monkeypatch.setenv("FLMCP_REMOTE_PROFILE", "read")
    monkeypatch.setenv("FLMCP_REMOTE_TARGET", json.dumps(IDENTITY))
    monkeypatch.setenv("FLMCP_REMOTE_OPERATOR_BOUND", "1")
    monkeypatch.setenv("FLMCP_TOOLSETS", "all,compact,unsupported")
    monkeypatch.setenv("FLMCP_DISABLE_TOOLS", "")

    drift_identity = dict(IDENTITY, controller="999:drift")
    fake = _fake_exchange_factory(IDENTITY)
    mock_exchange = Mock(side_effect=fake)
    monkeypatch.setattr(bridge_client.BridgeClient, "_exchange", mock_exchange)

    async def exercise():
        async with Client(build_app()) as app:
            tools = {t.name for t in (await app.list_tools()).tools}
            assert "remote_project_metadata" in tools
            # Gate passes: operator bound, identity matches.
            result = await app.call_tool("remote_project_metadata", {})
            assert not result.is_error, str(result.content)[:200]

    run(exercise)
    # The stub must have been called for meta.ping (health) and project.metadata.
    assert mock_exchange.call_count >= 2

    # Drift scenario: identity mismatch still refuses despite operator binding.
    drift_fake = _fake_exchange_factory(drift_identity)
    drift_mock = Mock(side_effect=drift_fake)
    monkeypatch.setattr(bridge_client.BridgeClient, "_exchange", drift_mock)

    async def drift_exercise():
        async with Client(build_app()) as app:
            return await app.call_tool("remote_project_metadata", {})

    refused = run(drift_exercise)
    assert refused.is_error
