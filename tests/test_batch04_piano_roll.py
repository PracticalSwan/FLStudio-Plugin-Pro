"""Typed native note inputs and exact-tick readback."""
import copy

from anyio import run
from mcp.client import Client

from fl_studio_mcp.server import build_app
from fl_studio_mcp.tools import piano_roll


def test_note_arrays_validate_before_clear_or_dispatch(monkeypatch):
    calls = []
    monkeypatch.setenv("FLMCP_TOOLSETS", "all")
    monkeypatch.setattr(piano_roll, "stage_and_run",
                        lambda actions, **kw: calls.append((actions, kw)) or {"ok": True})

    async def exercise():
        async with Client(build_app()) as client:
            tools = {t.name: t for t in (await client.list_tools()).tools}
            props = tools["piano_roll_add_notes"].input_schema
            assert "PianoRollNote" in props["$defs"]
            for note in ({"midi": True}, {"midi": 60.5}, {"midi": "60"}, {"midi": 128},
                         {"midi": -1}, {"midi": 60, "duration_bars": 0},
                         {"midi": 60, "time_bars": -1}, {"midi": 60, "velocity": 1.01},
                         {"midi": 60, "color": 16}, {"midi": 60, "muted": 1},
                         {"midi": 60, "unknown_field": 1}, {"midi": 60, "time": 1, "time_bars": 2}):
                r = await client.call_tool("piano_roll_add_notes",
                                           {"notes": [{"midi": 60}, note], "clear_first": True, "channel": 0})
                assert r.is_error, note
                assert not calls
            r = await client.call_tool("piano_roll_add_notes", {
                "notes": [{"midi": 0, "time": 0, "duration": 0.25, "velocity": 0},
                          {"midi": 127, "time_bars": 1.5, "duration_bars": 1, "color": 15}],
                "channel": 0, "pattern": 1})
            assert not r.is_error, r.content
            assert len(calls) == 1
            actions, kw = calls[0]
            assert kw == {"channel": 0, "pattern": 1}
            assert actions == [{"action": "add_notes", "notes": [
                {"midi": 0, "time_bars": 0.0, "duration_bars": 0.25, "velocity": 0.0},
                {"midi": 127, "time_bars": 1.5, "duration_bars": 1.0, "color": 15}]}]
    run(exercise)


def test_exact_tick_readback_uses_native_ppq_without_rounding_invalid_data(monkeypatch):
    state = {"ppq": 96, "notes": [{"midi": 60, "time_quarters": 1/96,
                                  "duration_quarters": 95/96, "velocity": 0.8}],
             "noteCount": 1}
    original = copy.deepcopy(state)
    monkeypatch.setenv("FLMCP_TOOLSETS", "all")
    monkeypatch.setattr(piano_roll, "stage_and_run", lambda *a, **k: {
        "ok": True, "state": state, "target_selection_verified": True, "score_identity_verified": False})

    async def exercise():
        async with Client(build_app()) as client:
            r = await client.call_tool("piano_roll_read", {"channel": 0, "pattern": 1})
            assert not r.is_error and r.structured_content["state"] == original
            r = await client.call_tool("piano_roll_read",
                                       {"channel": 0, "pattern": 1, "include_ticks": True})
            assert not r.is_error, r.content
            note = r.structured_content["state"]["notes"][0]
            assert note["time_ticks"] == 1 and note["duration_ticks"] == 95
            assert note["velocity"] == 0.8
            assert r.structured_content["score_identity_verified"] is False
            assert state == original
            state["notes"][0]["time_quarters"] = 0.01
            r = await client.call_tool("piano_roll_read", {"include_ticks": True})
            assert r.is_error
            state["notes"][0]["time_quarters"] = 1/96
            state["ppq"] = 0
            r = await client.call_tool("piano_roll_read", {"include_ticks": True})
            assert r.is_error
    run(exercise)

def test_fractional_pitch_cannot_silently_clear_and_insert(monkeypatch):
    calls = []
    monkeypatch.setenv("FLMCP_TOOLSETS", "all")
    monkeypatch.setattr(piano_roll, "stage_and_run",
                        lambda actions, **kw: calls.append(actions) or {"ok": True})

    async def exercise():
        async with Client(build_app()) as client:
            result = await client.call_tool("piano_roll_add_notes", {
                "notes": [{"midi": 60.5}], "clear_first": True, "channel": 0})
            assert result.is_error
            assert not calls
    run(exercise)

def test_replace_notes_stages_one_rollback_capable_action(monkeypatch):
    calls = []
    monkeypatch.setenv("FLMCP_TOOLSETS", "all")
    monkeypatch.setattr(piano_roll, "stage_and_run",
                        lambda actions, **kw: calls.append((actions, kw)) or {"ok": True})

    async def exercise():
        async with Client(build_app()) as client:
            for field, value in (("channel", True), ("pattern", 1.5), ("channel", -1), ("pattern", 0)):
                args = {"notes": [{"midi": 60}], "clear_first": True, "channel": 0, "pattern": 1}
                args[field] = value
                r = await client.call_tool("piano_roll_add_notes", args)
                assert r.is_error
                assert not calls
            r = await client.call_tool("piano_roll_add_notes", {
                "notes": [{"midi": 60}], "clear_first": True, "channel": 0, "pattern": 1})
            assert not r.is_error
            assert calls == [([{"action": "import_notes", "clear_first": True,
                                "notes": [{"midi": 60, "time_bars": 0.0, "duration_bars": 1.0}]}],
                              {"channel": 0, "pattern": 1})]
    run(exercise)


def test_other_note_edits_reject_coercion_and_invalid_ranges_before_staging(monkeypatch):
    calls = []
    monkeypatch.setenv("FLMCP_TOOLSETS", "all")
    monkeypatch.setattr(piano_roll, "stage_and_run",
                        lambda actions, **kw: calls.append((actions, kw)) or {"ok": True})

    async def exercise():
        async with Client(build_app()) as client:
            invalid = [
                ("piano_roll_delete_notes", {"notes": [{"midi": 60.5, "time_bars": 0}]}),
                ("piano_roll_delete_notes", {"notes": [{"midi": True, "time_bars": 0}]}),
                ("piano_roll_delete_notes", {"notes": [{"midi": 60, "time_bars": -1}]}),
                ("piano_roll_edit_notes", {"updates": {"velocity": .5}, "filters": {"midi": True}}),
                ("piano_roll_edit_notes", {"updates": {"duration_bars": 0}}),
                ("piano_roll_edit_notes", {"updates": {"velocity": .5}, "filters": {"midi_min": 80, "midi_max": 60}}),
                ("piano_roll_edit_notes", {"updates": {"velocity": .5}, "filters": {"start_bars": 2, "end_bars": 1}}),
                ("piano_roll_add_chord", {"midi_notes": [60, True]}),
                ("piano_roll_add_arpeggio", {"midi_notes": [60, 128]}),
                ("piano_roll_add_arpeggio", {"midi_notes": [60], "repeats": 0}),
                ("piano_roll_clear", {"pattern": True}),
            ]
            for tool, args in invalid:
                r = await client.call_tool(tool, {"channel": 0, "pattern": 1, **args})
                assert r.is_error, (tool, args)
                assert not calls
            r = await client.call_tool("piano_roll_delete_notes",
                                       {"notes": [{"midi": 60, "time_bars": .25}], "channel": 0, "pattern": 1})
            assert not r.is_error
            assert calls == [([{"action": "delete_notes", "notes": [{"midi": 60, "time_bars": .25}]}],
                              {"channel": 0, "pattern": 1})]
    run(exercise)


def test_route_uses_strict_indices_and_optional_native_name_guard(monkeypatch, tmp_path):
    from unittest.mock import Mock
    from fl_studio_mcp.tools import channels, meta
    from fl_studio_mcp.bridge_client import BridgeClient

    monkeypatch.setenv("FLMCP_BRIDGE_DIR", str(tmp_path))
    monkeypatch.setenv("FLMCP_JOURNAL_PERSIST", "0")
    bridge = BridgeClient(bridge_dir=tmp_path)
    exchange = Mock(return_value={"result": {"index": 0, "mixer_track": 1}})
    monkeypatch.setattr(bridge, "_exchange", exchange)
    monkeypatch.setattr(channels, "get_client", lambda: bridge)
    monkeypatch.setattr(meta, "get_client", lambda: bridge)
    monkeypatch.setenv("FLMCP_TOOLSETS", "all")

    async def exercise():
        async with Client(build_app()) as client:
            for args in ({"index": True, "mixer_track": 1},
                         {"index": 0, "mixer_track": 1.5},
                         {"index": -1, "mixer_track": 1}):
                result = await client.call_tool("channel_route_to_mixer", args)
                assert result.is_error
                result = await client.call_tool("fl_call_raw", {"action": "channels.routeToMixer", "params": args})
                assert result.is_error
            exchange.assert_not_called()
            result = await client.call_tool("channel_route_to_mixer",
                                            {"index": 0, "mixer_track": 1, "expected_name": "Test channel"})
            assert not result.is_error
            exchange.assert_called_once_with("channels.routeToMixer", {
                "action": "channels.routeToMixer",
                "params": {"index": 0, "mixer_track": 1, "expected_name": "Test channel"}})
    run(exercise)
