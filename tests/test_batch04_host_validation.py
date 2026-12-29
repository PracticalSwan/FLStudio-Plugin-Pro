"""Regression checks for malformed native mutations before dispatch."""
from unittest.mock import Mock

import pytest
from anyio import run
from mcp.client import Client

from fl_studio_mcp.bridge_client import BridgeClient
from fl_studio_mcp.protocol import RPCError
from fl_studio_mcp.server import build_app
from fl_studio_mcp.tools import channels, meta, piano_roll

BAD = [
    ("channel_set_step_param", "channels.setStepParam", {"index": True, "step": 0, "param": "velocity", "value": 75}),
    ("channel_set_step_param", "channels.setStepParam", {"index": 0, "step": "1", "param": "velocity", "value": 75}),
    ("channel_set_step_param", "channels.setStepParam", {"index": 0, "step": 1, "param": "velocity", "value": "75"}),
    ("channel_set_step_param", "channels.setStepParam", {"index": 0, "step": 1, "param": "repeat", "value": 15}),
    ("channel_set_step_param", "channels.setStepParam", {"index": 0, "step": 512, "param": "pan", "value": 1}),
    ("channel_fill_steps", "channels.fillEachNSteps", {"index": 0, "interval": True}),
    ("channel_fill_steps", "channels.fillEachNSteps", {"index": 0, "interval": 513}),
    ("channel_set_grid_bit", "channels.setGridBit", {"index": 0, "position": 0, "value": "false"}),
    ("channel_set_step_sequence", "channels.setStepSequence", {"index": 0, "steps": [0, 2, -1, True, "1"]}),
    ("channel_set_step_sequence", "channels.setStepSequence", {"index": 0, "steps": [0, True]}),
    ("channel_set_step_sequence", "channels.setStepSequence", {"index": 0, "steps": []}),
    ("channel_set_step_sequence", "channels.setStepSequence", {"index": 0, "steps": [0] * 513}),
    ("channel_clear_step_sequence", "channels.clearStepSequence", {"index": 0, "pattern": True}),
    ("channel_clear_step_sequence", "channels.clearStepSequence", {"index": -1}),
    ("arrangement_set_selection_ticks", "arrangement.setSelection", {"start_tick": True, "end_tick": 2.5}),
    ("arrangement_set_selection_ticks", "arrangement.setSelection", {"start_tick": 0, "end_tick": 1, "start_bar": 1}),
]


@pytest.mark.parametrize("tool,action,args", BAD)
def test_raw_and_batch_reject_before_exchange(tmp_path, monkeypatch, tool, action, args):
    bridge = BridgeClient(bridge_dir=tmp_path)
    exchange = Mock(return_value={"result": {}, "results": []})
    monkeypatch.setattr(bridge, "_exchange", exchange)
    with pytest.raises(RPCError):
        bridge.call(action, **args)
    with pytest.raises(RPCError):
        bridge.call_batch([("meta.ping", {}), (action, args)])
    exchange.assert_not_called()


def test_typed_step_tools_reject_before_exchange(tmp_path, monkeypatch):
    bridge = BridgeClient(bridge_dir=tmp_path)
    exchange = Mock(return_value={"result": {}})
    monkeypatch.setattr(bridge, "_exchange", exchange)
    monkeypatch.setattr(channels, "get_client", lambda: bridge)
    monkeypatch.setattr(meta, "get_client", lambda: bridge)
    monkeypatch.setenv("FLMCP_TOOLSETS", "all")

    async def exercise():
        async with Client(build_app()) as client:
            for tool, action, args in BAD:
                if not tool.startswith("channel_"):
                    continue
                result = await client.call_tool(tool, args)
                assert result.is_error, (tool, args)
                exchange.assert_not_called()
            result = await client.call_tool("channel_set_step_sequence", {"index": 0, "steps": [0, 1]})
            assert not result.is_error
            exchange.assert_called_once()
    run(exercise)


def test_transforms_reject_before_staging(monkeypatch):
    stage = Mock(return_value={"ok": True})
    monkeypatch.setattr(piano_roll, "stage_and_run", stage)
    monkeypatch.setenv("FLMCP_TOOLSETS", "all")

    async def exercise():
        async with Client(build_app()) as client:
            for tool, args in [
                ("piano_roll_quantize", {"grid_bars": 0, "strength": 2}),
                ("piano_roll_transpose", {"semitones": True}),
                ("piano_roll_humanize", {"timing_jitter_bars": -.1, "velocity_jitter": 2}),
                ("piano_roll_duplicate", {"source_time_bars": 0, "length_bars": -1, "dest_time_bars": -1}),
                ("piano_roll_set_timeline_selection", {"start_bars": True, "end_bars": 2}),
            ]:
                result = await client.call_tool(tool, {"channel": 0, "pattern": 1, **args})
                assert result.is_error, (tool, args)
                stage.assert_not_called()
    run(exercise)


@pytest.mark.parametrize("revision", [None, False, True, 0, 4])
def test_loaded_legacy_controller_rejects_guarded_write_before_publish(tmp_path, monkeypatch, revision):
    bridge = BridgeClient(bridge_dir=tmp_path)
    heartbeat = {"identity": {"controller": "1:fixture", "project": 0},
                 "project_state": "ready", "native_validation_revision": revision}
    monkeypatch.setattr(bridge, "_require_heartbeat", lambda *_: heartbeat)
    write = Mock()
    monkeypatch.setattr(bridge, "_write_command", write)
    with pytest.raises(RPCError, match="matching Batch 04"):
        bridge.call("channels.setGridBit", index=0, position=0, value=True)
    with pytest.raises(RPCError, match="matching Batch 04"):
        bridge.call_batch([("channels.setGridBit", {"index": 0, "position": 0, "value": True})])
    write.assert_not_called()
    assert not bridge.operation_file.exists()


@pytest.mark.parametrize("revision", [None, True, 0, 1, 4])
def test_pattern_length_requires_corrected_controller_before_publish(tmp_path, monkeypatch, revision):
    bridge = BridgeClient(bridge_dir=tmp_path)
    heartbeat = {"identity": {"controller": "1:fixture", "project": 0},
                 "project_state": "ready", "native_validation_revision": revision}
    monkeypatch.setattr(bridge, "_require_heartbeat", lambda *_: heartbeat)
    write = Mock(side_effect=AssertionError("legacy controller must not receive command"))
    monkeypatch.setattr(bridge, "_write_command", write)
    with pytest.raises(RPCError, match="matching Batch 04"):
        bridge.call("patterns.setLength", index=1, steps=12)
    with pytest.raises(RPCError, match="matching Batch 04"):
        bridge.call_batch([("meta.ping", {}), ("patterns.setLength", {"index": 1, "bars": 2})])
    write.assert_not_called()
    assert not bridge.operation_file.exists()


def test_exact_descriptor_schema_and_ambiguity_controls(monkeypatch):
    stage = Mock(return_value={"ok": True})
    monkeypatch.setattr(piano_roll, "stage_and_run", stage)
    monkeypatch.setenv("FLMCP_TOOLSETS", "all")

    async def exercise():
        async with Client(build_app()) as client:
            for note in ({"midi": 60}, {"midi": 60, "time_ticks": 1, "time_bars": 0},
                         {"midi": 60, "time_ticks": True}, {"midi": 60, "time_ticks": 1, "allow_multiple": 1}):
                result = await client.call_tool("piano_roll_delete_notes", {"channel": 0, "notes": [note]})
                assert result.is_error
                stage.assert_not_called()
            note = {"midi": 60, "time_ticks": 1, "duration_ticks": 4, "color": 2}
            result = await client.call_tool("piano_roll_delete_notes", {"channel": 0, "notes": [note]})
            assert not result.is_error
            stage.assert_called_once_with([{"action": "delete_notes", "notes": [note]}],
                                          channel=0, pattern=None)
    run(exercise)


@pytest.mark.parametrize("args", [
    {"index": True, "steps": 16},
    {"index": "1", "steps": 16},
    {"index": 1.0, "steps": 16},
    {"index": 0, "steps": 16},
    {"index": 1, "steps": True},
    {"index": 1, "steps": "16"},
    {"index": 1, "steps": 16.0},
    {"index": 1, "steps": 0},
    {"index": 1, "steps": 2**20 + 1},
    {"index": 1, "beats": 2**20 // 4 + 1},
    {"index": 1, "beats": 0.01},
    {"index": 1, "bars": "1"},
    {"index": 1, "bars": False},
    {"index": 1, "beats": -1},
    {"index": 1, "steps": 16, "bars": 1},
    {"index": 1},
])
def test_pattern_length_invalid_arguments_do_not_dispatch(tmp_path, monkeypatch, args):
    from fl_studio_mcp.tools import patterns

    bridge = BridgeClient(bridge_dir=tmp_path)
    exchange = Mock(return_value={"result": {}, "results": []})
    monkeypatch.setattr(bridge, "_exchange", exchange)
    monkeypatch.setattr(patterns, "get_client", lambda: bridge)
    monkeypatch.setenv("FLMCP_TOOLSETS", "all")

    async def exercise():
        async with Client(build_app()) as client:
            result = await client.call_tool("pattern_set_length", args)
            assert result.is_error, args
            exchange.assert_not_called()

    with pytest.raises(RPCError):
        bridge.call("patterns.setLength", **args)
    with pytest.raises(RPCError):
        bridge.call_batch([("meta.ping", {}), ("patterns.setLength", args)])
    run(exercise)
    exchange.assert_not_called()


def test_pattern_length_native_clamp_is_refused_with_guidance(tmp_path, monkeypatch):
    """b20 live probe: FL's native setPatternLength silently CLAMPS above 512
    steps (a 768-step request left the pattern at 512 and was caught by the
    readback gate). The layers therefore refuse >512 pre-dispatch with the
    guidance to use multiple patterns, and the readback gate still refuses a
    native clamp if one ever slips through."""
    from fl_studio_mcp.bridge_client import _check_pattern_length_result
    from fl_studio_mcp.tools import patterns

    bridge = BridgeClient(bridge_dir=tmp_path)
    exchange = Mock(return_value={"result": {}, "results": []})
    monkeypatch.setattr(bridge, "_exchange", exchange)
    monkeypatch.setattr(patterns, "get_client", lambda: bridge)
    monkeypatch.setenv("FLMCP_TOOLSETS", "all")

    async def exercise():
        async with Client(build_app()) as client:
            for args in ({"index": 1, "steps": 513}, {"index": 1, "beats": 129}):
                result = await client.call_tool("pattern_set_length", args)
                assert result.is_error, result
                exchange.assert_not_called()

    run(exercise)

    # 512 steps (32 bars in 4/4) remains valid at every layer.
    assert _check_pattern_length_result(
        {"index": 1, "bars": 32}, {"ok": True, "index": 1, "requested_steps": 512,
                                   "length_steps": 512, "steps_per_bar": 16})["ok"] is True
    # A native clamp (requested 768, observed 512) is refused as unverified.
    clamped = {"ok": True, "index": 1, "requested_steps": 768, "length_steps": 512,
               "steps_per_bar": 16}
    assert _check_pattern_length_result({"index": 1, "bars": 48}, clamped)["ok"] is False



@pytest.mark.parametrize("args", [
    {"index": 1, "steps": 16},
    {"index": 1, "bars": 1},
    {"index": 1, "bars": 40},
    {"index": 1, "bars": 42},
    {"index": 1, "bars": 64},
    {"index": 2, "beats": 2.5},
])
def test_pattern_length_valid_arguments_reach_dispatch(tmp_path, monkeypatch, args):
    bridge = BridgeClient(bridge_dir=tmp_path)
    exchange = Mock(return_value={"result": {}})
    monkeypatch.setattr(bridge, "_exchange", exchange)
    bridge.call("patterns.setLength", **args)
    exchange.assert_called_once()


@pytest.mark.parametrize("args", [
    {"metronome": "false"}, {"countdown": 1}, {"wait_for_input": 0},
    {"loop_record": "true"}, {"step_edit": 1}, {"toggle_overdub": None},
    {"toggle_overdub": "false"},
])
def test_recording_options_reject_nonboolean_at_all_interfaces(tmp_path, monkeypatch, args):
    from fl_studio_mcp.tools import transport

    bridge = BridgeClient(bridge_dir=tmp_path)
    exchange = Mock(return_value={"result": {}, "results": []})
    monkeypatch.setattr(bridge, "_exchange", exchange)
    monkeypatch.setattr(transport, "get_client", lambda: bridge)
    monkeypatch.setattr(meta, "get_client", lambda: bridge)
    monkeypatch.setenv("FLMCP_TOOLSETS", "all,compact,meta")

    async def exercise():
        async with Client(build_app()) as client:
            for tool, payload in [
                ("transport_set_recording_options", args),
                ("fl_transport", {"action": "set_recording_options", "args": args}),
                ("fl_call_raw", {"action": "transport.setRecordingOptions", "params": args}),
                ("fl_batch", {"actions": [
                    {"action": "meta.ping"},
                    {"action": "transport.setRecordingOptions", "params": args}]}),
            ]:
                assert (await client.call_tool(tool, payload)).is_error, tool
                exchange.assert_not_called()
    run(exercise)


@pytest.mark.parametrize("revision", [None, False, True, 0, 1, 2, 4])
def test_recording_options_require_matching_controller_before_publish(tmp_path, monkeypatch, revision):
    bridge = BridgeClient(bridge_dir=tmp_path)
    heartbeat = {"identity": {"controller": "1:fixture", "project": 0},
                 "project_state": "ready", "native_validation_revision": revision}
    monkeypatch.setattr(bridge, "_require_heartbeat", lambda *_: heartbeat)
    write = Mock()
    monkeypatch.setattr(bridge, "_write_command", write)
    with pytest.raises(RPCError, match="matching Batch 04"):
        bridge.call("transport.setRecordingOptions", metronome=True)
    with pytest.raises(RPCError, match="matching Batch 04"):
        bridge.call_batch([("meta.ping", {}), ("transport.setRecordingOptions", {"metronome": True})])
    write.assert_not_called()
    assert not bridge.operation_file.exists()
