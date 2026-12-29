"""Exercise the FL-side bridge handlers against the official API stubs.

When `fl-studio-api-stubs` is installed (it is part of the `dev` extra), the
bridge's FL-only imports resolve to the stub modules, so we can call its
handlers end-to-end offline. The stubs return default values, so this is a
*signature / arity* smoke test — it is exactly what catches mistakes like
`quickQuantize()` (missing required arg) or passing `useGlobalIndex` into a
`pickupMode` slot, which compile fine but fail at runtime in FL.

If the stubs are not installed, the whole module is skipped.
"""

from __future__ import annotations

import importlib.util
import pathlib
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

pytest.importorskip("channels", reason="fl-studio-api-stubs not installed")


def _load_bridge():
    p = pathlib.Path(__file__).resolve().parents[1] / "fl_bridge" / "device_FLStudioMCP.py"
    spec = importlib.util.spec_from_file_location("flmcp_device_bridge_handlers", p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


bridge = _load_bridge()


@pytest.mark.parametrize("params", [
    {}, {"bpm": True}, {"bpm": "127"}, {"bpm": None}, {"bpm": []},
    {"bpm": float("nan")}, {"bpm": float("inf")}, {"bpm": 0},
    {"bpm": 9.999}, {"bpm": 522.001}, {"bpm": 1000},
])
def test_tempo_invalid_input_rejected_before_dispatch(monkeypatch, params):
    setter = Mock()
    monkeypatch.setattr(bridge.general, "processRECEvent", setter)
    reply = bridge._action_response({"action": "transport.setTempo", "params": params})
    assert reply["ok"] is False and reply["status"] == "rejected"
    setter.assert_not_called()


@pytest.mark.parametrize("bpm,applied,ok", [(10,10000,True), (522,522000,True),
    (127.1234,127123,True), (127,126000,False)])
def test_ordinary_tempo_checks_native_readback(monkeypatch, bpm, applied, ok):
    setter = Mock()
    monkeypatch.setattr(bridge.general, "processRECEvent", setter)
    monkeypatch.setattr(bridge.mixer, "getCurrentTempo", Mock(side_effect=[126000,applied]))
    result = bridge._execute("transport.setTempo", {"bpm": bpm})
    assert result.get("ok", True) is ok
    if not ok:
        assert result["status"] == "unknown"
    setter.assert_called_once_with(bridge.midi.REC_Tempo, round(bpm*1000),
                                   bridge.midi.REC_Control | bridge.midi.REC_UpdateControl)


@pytest.mark.parametrize("action,armed,playing,params,allowed", [
    ("transport.start", 1, 0, {}, False),
    ("transport.start", 1, 0, {"allow_audio_recording": "true"}, False),
    ("transport.start", 1, 0, {"allow_audio_recording": True}, True),
    ("transport.start", 0, 0, {}, True),
    ("transport.start", 1, 1, {}, True),
    ("transport.record", 0, 0, {}, False),
    ("transport.record", 0, 1, {"allow_audio_recording": 1}, False),
    ("transport.record", 0, 0, {"allow_audio_recording": True}, True),
    ("transport.record", 1, 0, {}, True),
])
def test_transport_recording_intent_boundary(monkeypatch, action, armed, playing, params, allowed):
    fake = Mock()
    fake.isRecording.return_value = armed
    fake.isPlaying.return_value = playing
    monkeypatch.setattr(bridge, "transport", fake)
    monkeypatch.setattr(bridge, "_song_transport", lambda: None)
    reply = bridge._action_response({"action": action, "params": params})
    assert reply["ok"] is allowed
    if not allowed:
        assert reply["status"] == "rejected"
        fake.start.assert_not_called()
        fake.record.assert_not_called()


@pytest.mark.parametrize(("native_tempo", "playing", "recording"), [
    (128000, False, False), (127000, True, False), (127000, False, True),
])
def test_guarded_tempo_rejects_different_value_or_active_transport(monkeypatch, native_tempo, playing, recording):
    setter = Mock()
    monkeypatch.setattr(bridge.mixer, "getCurrentTempo", lambda: native_tempo)
    monkeypatch.setattr(bridge.transport, "isPlaying", lambda: playing)
    monkeypatch.setattr(bridge.transport, "isRecording", lambda: recording)
    monkeypatch.setattr(bridge.general, "processRECEvent", setter)
    reply = bridge._action_response({"action": "transport.setTempo",
                                     "params": {"bpm": 126, "expected_tempo_milli": 127000}})
    assert reply["ok"] is False and reply["status"] == "rejected"
    setter.assert_not_called()


@pytest.mark.parametrize(("target", "suffix", "index"), [
    ("loop", "Loop", -1), ("steps", "Steps", 2), ("sample", "Sample", 0),
])
def test_loop_starter_reroll_dispatch_and_version_gate(monkeypatch, target, suffix, index):
    channels = SimpleNamespace(channelCount=Mock(return_value=3))
    monkeypatch.setattr(bridge, "channels", channels)
    params = {"index": index, "target": target}
    action = "channels.rerollLoopStarter"
    result = bridge._execute(action, params)
    assert not result["ok"] and result["hint"] and suffix in result["hint"]
    reroll = Mock()
    setattr(channels, "rerollLoopStarter" + suffix, reroll)
    assert bridge._execute(action, params) == {"ok": True, **params}
    reroll.assert_called_once_with(index, True)
    with pytest.raises(ValueError, match="global channel"):
        bridge._execute(action, {**params, "index": 3})
    with pytest.raises(ValueError, match="target"):
        bridge._execute(action, {**params, "target": "other"})


def test_playlist_select_tool_ids_and_version_gate(monkeypatch):
    playlist = SimpleNamespace()
    monkeypatch.setattr(bridge, "playlist", playlist)
    action = "playlist.selectTool"
    result = bridge._execute(action, {"tool": "pencil"})
    assert not result["ok"] and "2025.2.4" in result["hint"]
    playlist.selectTool = Mock()
    for tool_id, name in enumerate(("pencil", "brush", "delete", "interpolate", "select",
                                    "zoom", "slice", "playback", "slip", "mute", "step")):
        assert bridge._execute(action, {"tool": name}) == {"ok": True, "tool": name, "tool_id": tool_id}
        playlist.selectTool.assert_called_with(tool_id)
    monkeypatch.setattr(bridge, "midi", SimpleNamespace(EETool_Pencil=50))
    assert bridge._execute(action, {"tool": "pencil"})["tool_id"] == 50
    with pytest.raises(ValueError, match="Unknown Playlist tool"):
        bridge._execute(action, {"tool": "select_notes"})


# (action, params) pairs covering every handler touched in the 0.2.0 fixes.
CASES = [
    ("meta.ping", {}),
    ("transport.status", {}),
    ("transport.setTempo", {"bpm": 128}),
    ("channels.setVolume", {"index": 0, "volume": 0.8}),
    ("channels.setPan", {"index": 0, "pan": 0.2}),
    ("channels.setPitch", {"index": 0, "semitones": 12}),
    ("channels.mute", {"index": 0, "muted": True}),
    ("channels.mute", {"index": 0}),                       # toggle path
    ("channels.solo", {"index": 0, "solo": True}),
    ("channels.solo", {"index": 0}),                       # toggle path
    ("channels.info", {"index": 0}),
    ("channels.all", {}),
    ("channels.getGridBit", {"index": 0, "position": 0}),
    ("channels.setGridBit", {"index": 0, "position": 0, "value": True}),
    ("channels.getStepSequence", {"index": 0}),
    ("channels.setStepSequence", {"index": 0, "steps": [1, 0, 1, 0]}),
    ("channels.clearStepSequence", {"index": 0}),
    ("channels.quickQuantize", {"index": 0}),
    ("mixer.arm", {"track": 1, "armed": True}),
    ("mixer.arm", {"track": 1}),                            # toggle path
    ("mixer.setVolume", {"track": 1, "volume": 0.8}),
    ("mixer.trackInfo", {"track": 1}),
    ("mixer.allTracks", {}),
    ("mixer.getEQ", {"track": 1}),
    ("mixer.setEQBand", {"track": 1, "band": 0, "gain": 0.5, "frequency": 0.3}),
    ("mixer.fxSlots", {"track": 1}),
    ("mixer.setSlotsEnabled", {"track": 1, "enabled": False}),
    ("mixer.peaks", {}),
    ("mixer.peaks", {"track": 0}),
    ("mixer.snapshot", {}),
    ("transport.recordingOptions", {}),
    ("transport.setRecordingOptions", {"metronome": True, "toggle_overdub": True}),
    ("playlist.muteTrack", {"track": 0, "muted": True}),
    ("playlist.soloTrack", {"track": 0, "solo": True}),
    ("playlist.trackInfo", {"track": 0}),
    ("playlist.allTracks", {}),
    ("playlist.refresh", {}),
    ("plugins.setParam", {"index": 0, "param": 0, "value": 0.5}),
    ("plugins.getParam", {"index": 0, "param": 0}),
    ("plugins.params", {"index": 0}),
    ("plugins.setPreset", {"index": 0, "preset": 1}),
    ("plugins.showEditor", {"index": 0, "show": True}),
    ("ui.focusedWindow", {}),
    ("project.metadata", {}),
    ("project.snapshot", {}),
    ("mixer.checkpointTrack", {"track": 1}),
    ("project.version", {}),
    ("automation.recordTempo", {"points": [{"time_bars": 0, "bpm": 120}]}),
    ("automation.recordChannelVolume", {"channel": 0, "points": [{"time_bars": 0, "value": 0.5}]}),
    ("automation.recordChannelPan", {"channel": 0, "points": [{"time_bars": 0, "value": 0.0}]}),
    ("automation.recordMixerVolume", {"track": 1, "points": [{"time_bars": 0, "value": 0.5}]}),
    ("automation.recordPluginParam", {"channel": 0, "param": 0, "points": [{"time_bars": 0, "value": 0.5}]}),
]


@pytest.mark.parametrize("action,params", CASES, ids=[c[0] for c in CASES])
def test_handler_runs_without_error(monkeypatch, action, params):
    # Stub modules have no real project. Supply a valid target for arity checks.
    if action.startswith("channels."):
        monkeypatch.setattr(bridge.channels, "channelCount", lambda *args: 1)
        monkeypatch.setattr(bridge.patterns, "patternNumber", lambda: 1)
        monkeypatch.setattr(bridge.patterns, "getPatternLength", lambda _: 16)
    if action == "channels.quickQuantize":
        # No native write is permitted without authoritative score readback.
        quantize = Mock()
        monkeypatch.setattr(bridge.channels, "quickQuantize", quantize)
        result = bridge._action_response({"action": action, "params": params})
        assert result["ok"] is False and result["status"] == "rejected"
        quantize.assert_not_called()
        return
    # Test scheduler handlers with stubs independently of the live privacy gate.
    result = bridge._HANDLERS[action](params) if action.startswith("automation.") else bridge._execute(action, params)
    assert isinstance(result, dict)


def test_channel_info_reports_normalized_volume_field():
    info = bridge._execute("channels.info", {"index": 0})
    # volume must be the normalized field (0..1), with dB reported separately.
    assert "volume" in info and "volume_db" in info
    assert "pitch_semitones" in info and "pitch_cents" in info


def test_set_preset_degrades_when_unavailable():
    # Stubs (and real FL) have no plugins.setPreset -> structured error, no crash.
    r = bridge._execute("plugins.setPreset", {"index": 0, "preset": 2})
    assert isinstance(r, dict)
    if not hasattr(bridge.plugins, "setPreset"):
        assert r.get("ok") is False


def test_automation_is_async_non_blocking(fake_automation):
    r = bridge.h_automation_record_tempo(
        {"points": [{"time_bars": 0, "bpm": 120}, {"time_bars": 4, "bpm": 130}]},
    )
    assert r.get("mode") == "async"
    assert r.get("scheduled") == 2
    # Draining the scheduler must not raise.
    bridge._process_automation()


@pytest.mark.parametrize("action", [
    "automation.recordTempo", "automation.recordChannelVolume", "automation.recordChannelPan",
    "automation.recordMixerVolume", "automation.recordPluginParam",
])
def test_automation_rpc_rejects_unverified_recording_filter(fake_automation, action):
    transport, applied, _, tick = fake_automation
    request = {"action": action, "params": {"points": [{"time_bars": 0, "bpm": 125}]}}
    response = bridge._action_response(request)
    assert response["ok"] is False and response["status"] == "rejected"
    assert "recording filter" in response["error"]
    tick(1)
    assert not transport.calls and not applied


class FakeTransport:
    """Record/play toggles that report their state, like FL's transport module."""

    def __init__(self):
        self.playing = 0
        self.recording = 0
        self.calls = []

    def isPlaying(self):
        return self.playing

    def isRecording(self):
        return self.recording

    def start(self):
        self.calls.append("start")
        self.playing ^= 1

    def stop(self):
        self.calls.append("stop")
        self.playing = 0

    def record(self):
        self.calls.append("record")
        self.recording ^= 1


@pytest.fixture
def fake_automation(monkeypatch, tmp_path):
    fake = FakeTransport()
    clock = {"t": 1000.0}
    applied = []
    prompt = {"open": False}
    monkeypatch.setattr(bridge, "LOG_FILE", tmp_path / "fLMCP_log.txt")
    monkeypatch.setattr(bridge, "transport", fake)
    monkeypatch.setattr(bridge.time, "monotonic", lambda: clock["t"])
    monkeypatch.setattr(bridge, "_rec_tempo", lambda bpm: applied.append(bpm))
    monkeypatch.setattr(bridge, "_song_transport", lambda: None)
    monkeypatch.setattr(bridge, "_record_prompt_open", lambda: prompt["open"])
    monkeypatch.setattr(bridge, "_seconds_per_bar", lambda: 2.0)
    bridge._auto_jobs.clear()
    bridge._set_auto_state(None)

    def tick(dt=0.0):
        clock["t"] += dt
        bridge._process_automation()

    yield fake, applied, prompt, tick
    bridge._auto_jobs.clear()
    bridge._set_auto_state(None)


def _record_tempo(points):
    r = bridge.h_automation_record_tempo({"points": points})
    bridge._process_automation()   # the command's own tick
    return r


def test_automation_starts_playback_after_arming_and_times_from_there(fake_automation):
    fake, applied, _, tick = fake_automation
    r = _record_tempo([{"time_bars": 0, "bpm": 100}, {"time_bars": 1, "bpm": 140}])
    assert r["mode"] == "async" and r["start_timeout_sec"] > 0
    # Armed, but starting in the same callback would cancel the arm in FL.
    assert fake.calls == ["record"] and applied == []
    tick(bridge.AUTO_ARM_SETTLE + 0.01)
    assert fake.calls == ["record", "start"]
    tick(0.02)                      # playback confirmed: time 0 starts here
    assert applied == [100]
    tick(1.0)
    assert applied == [100]
    tick(1.0)                       # 1 bar = 2 s
    assert applied == [100, 140]
    assert fake.calls == ["record", "start", "stop", "record"]
    assert (fake.playing, fake.recording) == (0, 0)
    assert bridge._auto_state is None


@pytest.mark.parametrize("phase", ["arm", "start", "starting", "roll", "finish"])
def test_project_load_invalidates_automation_without_touching_transport(
        fake_automation, monkeypatch, phase):
    fake, applied, _, tick = fake_automation
    monkeypatch.setattr(bridge, "_write_heartbeat", lambda **kwargs: None)
    _record_tempo([{"time_bars": 4, "bpm": 123}])
    bridge._set_auto_state(phase)
    before = list(fake.calls)
    bridge.OnProjectLoad(0)
    bridge.OnProjectLoad(100)
    tick(12)
    assert fake.calls == before and applied == []
    assert not bridge._auto_jobs and bridge._auto_state is None


@pytest.mark.parametrize("points", [
    [{"time_bars": -1, "bpm": 120}], [{"time_bars": 0, "bpm": float("inf")}],
    [{"time_bars": True, "bpm": 120}], [{"time_bars": 0, "bpm": True}],
    [{"time_bars": 5000, "bpm": 120}], [{"time_bars": 0, "bpm": 0}],
])
def test_automation_rejects_invalid_points_before_recording(fake_automation, points):
    fake, _, _, _ = fake_automation
    result = _record_tempo(points)
    assert result["ok"] is False and fake.calls == [] and not bridge._auto_jobs


def test_automation_waits_for_record_prompt(fake_automation):
    fake, applied, prompt, tick = fake_automation
    _record_tempo([{"time_bars": 0, "bpm": 100}])
    prompt["open"] = True           # FL asks "What would you like to record?"
    tick(1.0)
    tick(1.0)
    assert fake.calls == ["record"]    # start() now would close the prompt and cancel
    prompt["open"] = False          # answered
    tick(0.02)
    tick(0.02)
    assert applied == [100]


def test_automation_aborts_when_prompt_is_cancelled(fake_automation):
    fake, applied, _, tick = fake_automation
    _record_tempo([{"time_bars": 0, "bpm": 100}])
    fake.recording = 0              # prompt closed with X: Record never armed
    tick(bridge.AUTO_ARM_SETTLE + 0.01)
    assert applied == [] and "start" not in fake.calls
    assert bridge._auto_state is None
    assert fake.calls == ["record"]    # never toggles Record back on


def test_automation_retries_unsafe_point(fake_automation, monkeypatch):
    fake, applied, _, tick = fake_automation
    busy = {"n": 2}

    def apply(bpm):
        if busy["n"]:
            busy["n"] -= 1
            raise RuntimeError("Operation unsafe at current time")
        applied.append(bpm)

    monkeypatch.setattr(bridge, "_rec_tempo", apply)
    _record_tempo([{"time_bars": 0, "bpm": 100}])
    tick(bridge.AUTO_ARM_SETTLE + 0.01)
    tick(0.02)
    tick(0.02)
    tick(0.02)
    assert applied == [100]


def test_automation_refuses_to_take_over_active_transport(fake_automation):
    fake, _, _, tick = fake_automation
    fake.recording = 1
    fake.playing = 1
    _record_tempo([{"time_bars": 0, "bpm": 100}])
    tick(bridge.AUTO_ARM_SETTLE + 0.01)
    tick(0.02)
    assert fake.calls == []
    assert (fake.playing, fake.recording) == (1, 1)


def test_transport_refocuses_song_when_plugin_has_focus(monkeypatch):
    focus = {"plugin": True}
    calls = []
    plugin_wids = {getattr(bridge.midi, n) for n in ("widPlugin", "widPluginEffect", "widPluginGenerator")
                   if hasattr(bridge.midi, n)}
    monkeypatch.setattr(bridge.ui, "getFocused", lambda wid: int(focus["plugin"] and wid in plugin_wids))
    monkeypatch.setattr(bridge.ui, "getFocusedPluginName", lambda: "Edison")

    def set_focused(wid):
        calls.append(("focus", wid))
        focus["plugin"] = False

    monkeypatch.setattr(bridge.ui, "setFocused", set_focused)
    monkeypatch.setattr(bridge.transport, "stop", lambda: calls.append("stop"))
    r = bridge._execute("transport.stop", {})
    assert r == {"stopped": True, "refocused_from": "Edison"}
    assert calls == [("focus", bridge.midi.widPlaylist), "stop"]
    # Nothing focused: no refocus, no extra key.
    calls.clear()
    assert bridge._execute("transport.stop", {}) == {"stopped": True}
    assert calls == ["stop"]


# ---- FL 2026 (API 39+) features: gated on hasattr, faked here ---------------

def _fake_patterns(monkeypatch, used, current=1, top=999):
    """Make `used` (1-based) the patterns with content; the stubs say all are default."""
    monkeypatch.setattr(bridge.patterns, "patternMax", lambda: top)
    monkeypatch.setattr(bridge.patterns, "patternCount", lambda: 0)  # FL's count is no index bound
    monkeypatch.setattr(bridge.patterns, "isPatternDefault", lambda i: i not in used)
    monkeypatch.setattr(bridge.patterns, "getPatternName", lambda i: "Pattern %d" % i)
    monkeypatch.setattr(bridge.patterns, "patternNumber", lambda: current)


def test_pattern_indices_use_pattern_max_not_count(monkeypatch):
    _fake_patterns(monkeypatch, used={1, 2, 5}, current=7, top=10)
    assert bridge._execute("patterns.count", {}) == {"count": 3, "last_index": 5}
    listed = [p["index"] for p in bridge._execute("patterns.list", {})["patterns"]]
    assert listed == [1, 2, 5, 7]
    named = []
    monkeypatch.setattr(bridge.patterns, "setPatternName", lambda i, n: named.append((i, n)))
    assert bridge._execute("patterns.create", {"name": "Drums"})["index"] == 6
    assert named == [(6, "Drums")]
    bridge._execute("patterns.rename", {"index": 9, "name": "x"})  # empty but valid
    with pytest.raises(ValueError):
        bridge._execute("patterns.select", {"index": 11})


def test_pattern_clone_reads_new_index_and_gates_destination(monkeypatch):
    _fake_patterns(monkeypatch, used={1, 2})
    state = {"current": 1}
    monkeypatch.setattr(bridge.patterns, "patternNumber", lambda: state["current"])
    calls = []

    def clone(*args):
        calls.append(args)
        state["current"] = args[1] if len(args) > 1 else 3

    monkeypatch.setattr(bridge.patterns, "clonePattern", clone)
    r = bridge._execute("patterns.clone", {"index": 1})
    assert calls == [(1,)] and r["new_index"] == 3
    monkeypatch.setattr(bridge.general, "getVersion", lambda: 40)
    assert bridge._execute("patterns.clone", {"index": 1, "dest_index": 8})["ok"] is False
    monkeypatch.setattr(bridge.general, "getVersion", lambda: 45)
    assert bridge._execute("patterns.clone", {"index": 1, "dest_index": 8})["new_index"] == 8
    assert calls[-1] == (1, 8)


def test_pattern_length_uses_steps_and_degrades(monkeypatch):
    _fake_patterns(monkeypatch, used={1})
    monkeypatch.delattr(bridge.patterns, "setPatternLength", raising=False)
    r = bridge._execute("patterns.setLength", {"index": 2, "bars": 2})
    assert r["ok"] is False and "2026" in r["hint"]

    calls = []
    monkeypatch.setattr(bridge.patterns, "setPatternLength",
                        lambda i, steps: calls.append((i, steps)), raising=False)
    monkeypatch.setattr(bridge.patterns, "getPatternLength", lambda i: 48, raising=False)
    monkeypatch.setattr(bridge.general, "getRecPPQ", lambda: 96)
    monkeypatch.setattr(bridge.general, "getRecPPB", lambda: 96 * 3, raising=False)  # 3/4
    r = bridge._execute("patterns.setLength", {"index": 2, "bars": 4})
    assert calls == [(2, 48)]
    assert r == {"ok": True, "index": 2, "requested_steps": 48, "length_steps": 48,
                 "length_beats": 12.0, "length_bars": 4.0, "steps_per_bar": 12}
    bridge._execute("patterns.setLength", {"index": 1, "beats": 7})
    assert calls[-1] == (1, 28)
    bridge._execute("patterns.setLength", {"index": 1, "steps": 5})
    assert calls[-1] == (1, 5)
    with pytest.raises(ValueError):
        bridge._execute("patterns.setLength", {"index": 1000, "bars": 1})


@pytest.mark.parametrize("params,ppq,ppb,safe", [
    ({"index": 1, "steps": 2**20 + 1}, 192, 576, True),
    ({"index": 1, "beats": 2**20 // 4 + 1}, 192, 576, True),
    ({"index": 1, "bars": 87382}, 192, 576, True),  # 87382 * 12 steps = 1,048,584 > 2**20
    ({"index": 1, "bars": 0.01}, 192, 576, True),
    ({"index": True, "steps": 12}, 192, 576, True),
    ({"index": 1, "steps": 12, "bars": 1}, 192, 576, True),
    ({"index": 1, "bars": 2}, 0, 576, True),
    ({"index": 1, "bars": 2}, 192, None, True),
    ({"index": 1, "bars": 2}, 192, 576, False),
    ({"index": 1, "bars": 2}, 192, 576, None),
])
def test_pattern_length_preflight_rejects_without_setter(monkeypatch, params, ppq, ppb, safe):
    _fake_patterns(monkeypatch, used={1})
    setter = Mock()
    monkeypatch.setattr(bridge.patterns, "setPatternLength", setter, raising=False)
    monkeypatch.setattr(bridge.patterns, "getPatternLength", lambda i: 12, raising=False)
    monkeypatch.setattr(bridge.general, "getRecPPQ", lambda: ppq)
    monkeypatch.setattr(bridge.general, "getRecPPB", lambda: ppb, raising=False)
    monkeypatch.setattr(bridge.general, "safeToEdit", lambda: safe, raising=False)
    response = bridge._action_response({"action": "patterns.setLength", "params": params})
    assert response["ok"] is False and response["status"] == "rejected"
    setter.assert_not_called()


@pytest.mark.parametrize("safe", [True, 1])
def test_pattern_length_preflight_does_not_mask_native_setter_failure(monkeypatch, safe):
    _fake_patterns(monkeypatch, used={1})
    setter = Mock(side_effect=RuntimeError("Operation unsafe at current time"))
    monkeypatch.setattr(bridge.patterns, "setPatternLength", setter, raising=False)
    monkeypatch.setattr(bridge.general, "getRecPPQ", lambda: 192)
    monkeypatch.setattr(bridge.general, "getRecPPB", lambda: 576, raising=False)
    monkeypatch.setattr(bridge.general, "safeToEdit", lambda: safe, raising=False)
    response = bridge._action_response({"action": "patterns.setLength", "params": {"index": 1, "bars": 2}})
    assert response["ok"] is False and response["status"] == "unknown"
    setter.assert_called_once_with(1, 24)


def test_pattern_clear_and_picker(monkeypatch):
    _fake_patterns(monkeypatch, used={1, 2})
    cleared, shown = [], []
    monkeypatch.setattr(bridge.patterns, "clearPattern", cleared.append, raising=False)
    monkeypatch.setattr(bridge.ui, "showPicker", lambda m, c: shown.append((m, c)), raising=False)
    assert bridge._execute("patterns.clear", {"index": 2})["ok"] is True
    assert cleared == [2]
    assert bridge._execute("ui.showPicker", {"mode": "project"})["shown"] == "project"
    assert shown == [(1, -1)]
    with pytest.raises(ValueError):
        bridge._execute("ui.showPicker", {"mode": "browser"})


def test_channel_rack_swing_clamps_and_degrades(monkeypatch):
    monkeypatch.delattr(bridge.channels, "getSwing", raising=False)
    monkeypatch.delattr(bridge.channels, "setSwing", raising=False)
    assert bridge._execute("channels.getSwing", {})["ok"] is False
    state = {"swing": 0.0}
    monkeypatch.setattr(bridge.channels, "getSwing", lambda: state["swing"], raising=False)
    monkeypatch.setattr(bridge.channels, "setSwing", lambda v: state.update(swing=v), raising=False)
    assert bridge._execute("channels.setSwing", {"amount": 1.7}) == {"ok": True, "swing": 1.0}
    assert bridge._execute("channels.getSwing", {}) == {"ok": True, "swing": 1.0}


def test_metadata_includes_project_info_when_available(monkeypatch):
    monkeypatch.setattr(bridge.general, "getProjectTitle", lambda: "Night Drive", raising=False)
    monkeypatch.setattr(bridge.mixer, "getTrackCount", lambda: 125, raising=False)
    assert bridge._execute("project.metadata", {})["title"] == "Night Drive"
    assert bridge._execute("mixer.count", {})["insert_count"] == 125


def _fl_2026_value_string(param, index, slot=-1, use_global=False):
    """FL 26.1.7's getParamValueString: at most 4 arguments, unlike the stubs."""
    return "%d/%d/%d/%s" % (param, index, slot, use_global)


def test_plugin_value_string_falls_back_to_four_arguments(monkeypatch):
    monkeypatch.setattr(bridge.plugins, "isValid", lambda *a: True)
    monkeypatch.setattr(bridge.plugins, "getParamCount", lambda *a: 2)
    monkeypatch.setattr(bridge.plugins, "getParamName", lambda i, *a: "p%d" % i)
    monkeypatch.setattr(bridge.plugins, "getParamValue", lambda *a: 0.5)
    monkeypatch.setattr(bridge.plugins, "getParamValueString", _fl_2026_value_string)
    r = bridge._execute("plugins.params", {"index": 4})
    assert [p["value_string"] for p in r["params"]] == ["0/4/-1/True", "1/4/-1/True"]
    r = bridge._execute("plugins.getParam", {"index": 0, "slot": 9, "location": "mixer", "param": 1})
    assert r["value_string"] == "1/0/9/False"


def test_plugin_params_reports_failing_parameter(monkeypatch):
    def broken(*_a):
        raise RuntimeError("boom")
    monkeypatch.setattr(bridge.plugins, "isValid", lambda *a: True)
    monkeypatch.setattr(bridge.plugins, "getParamCount", lambda *a: 1)
    monkeypatch.setattr(bridge.plugins, "getParamName", broken)
    r = bridge._execute("plugins.params", {"index": 4})
    assert r["params"] == [{"idx": 0, "error": "RuntimeError: boom"}]


def test_plugin_tools_explain_missing_plugin(monkeypatch):
    monkeypatch.setattr(bridge.plugins, "isValid", lambda *a: False)
    for action, params in [("plugins.name", {"index": 0}),
                           ("plugins.setParam", {"index": 0, "param": 0, "value": 0.5}),
                           ("plugins.params", {"index": 1, "slot": 3, "location": "mixer"})]:
        r = bridge._execute(action, params)
        assert r["ok"] is False and r["error"].startswith("no plugin at") and r["hint"]
    assert "mixer track 1 slot 3" in r["error"]


def test_list_markers_stops_at_first_empty_name(monkeypatch):
    names = ["Intro", "Drop", "Auto"]
    monkeypatch.setattr(bridge.arrangement, "getMarkerName",
                        lambda i: names[i] if i < len(names) else "")
    r = bridge._execute("playlist.listMarkers", {})
    assert r["ok"] is True
    assert r["markers"] == [{"index": i, "name": n} for i, n in enumerate(names)]


def test_mixer_handlers_reject_tracks_beyond_this_projects_inserts(monkeypatch):
    # An FL 2026 project with 16 inserts: trackCount() = Master + 16 + "Current".
    monkeypatch.setattr(bridge.mixer, "trackCount", lambda: 18)
    calls = []
    monkeypatch.setattr(bridge.channels, "setTargetFxTrack", lambda *a: calls.append(a))
    for action, params in [
        ("mixer.setVolume", {"track": 17, "volume": 0.5}),
        ("mixer.route", {"src_track": 1, "dst_track": 17}),
        ("channels.routeToMixer", {"index": 0, "mixer_track": 101}),
    ]:
        with pytest.raises(ValueError, match="1-16 are the inserts"):
            bridge._HANDLERS[action](params)
    assert calls == []  # FL would have clamped 101 to 16 silently
    monkeypatch.setattr(bridge.channels, "channelCount", lambda _: 1)
    monkeypatch.setattr(bridge.channels, "getTargetFxTrack", lambda *_: 16)
    bridge._HANDLERS["channels.routeToMixer"]({"index": 0, "mixer_track": 16})
    assert calls == [(0, 16, True)]


@pytest.mark.parametrize("old_arity", [False, True])
def test_channel_routing_uses_global_index_in_filtered_rack(monkeypatch, old_arity):
    group = [1, 3, 4]
    routes = {channel: 0 for channel in range(5)}
    calls = []

    def set_target(index, track, *args):
        if old_arity and args:
            raise TypeError("expected two arguments")
        calls.append((index, track, *args))
        global_index = index if args == (True,) else group[index]
        routes[global_index] = track

    monkeypatch.setattr(bridge.channels, "channelCount", lambda global_index=False: 5 if global_index else len(group))
    monkeypatch.setattr(bridge.channels, "getChannelIndex", group.__getitem__)
    monkeypatch.setattr(bridge.channels, "getTargetFxTrack", lambda idx, ug: routes[idx if ug else group[idx]])
    monkeypatch.setattr(bridge.channels, "setTargetFxTrack", set_target)
    result = bridge._execute("channels.routeToMixer", {"index": 1, "mixer_track": 2})
    assert result == {"index": 1, "mixer_track": 2}
    assert routes[3] == 0 and routes[1] == 2  # Relative channel 1 is global channel 3.
    assert calls == ([(0, 2)] if old_arity else [(1, 2, True)])
    if old_arity:
        with pytest.raises(ValueError, match="group containing the target"):
            bridge._execute("channels.routeToMixer", {"index": 2, "mixer_track": 3})


def test_named_color_reaches_fl_as_rrggbb(monkeypatch):
    calls = []
    monkeypatch.setattr(bridge.mixer, "setTrackColor", lambda *args: calls.append(args))
    bridge._execute("mixer.setColor", {"track": 1, "color": "CYAN"})
    assert calls == [(1, 0x00FFFF)]
    assert bridge._execute("mixer.colorValue", {"color": "cyan"}) == {"color": "#00FFFF"}


@pytest.mark.parametrize("action,module,setter,params", [
    ("channels.setColor", "channels", "setChannelColor", {"index": 0}),
    ("patterns.setColor", "patterns", "setPatternColor", {"index": 1}),
    ("mixer.setColor", "mixer", "setTrackColor", {"track": 1}),
    ("playlist.setTrackColor", "playlist", "setTrackColor", {"track": 1}),
])
def test_malformed_write_colors_never_call_fl_setter(monkeypatch, action, module, setter, params):
    calls = []
    monkeypatch.setattr(getattr(bridge, module), setter, lambda *args: calls.append(args))
    monkeypatch.setattr(bridge, "_check_pattern_index", lambda index: index)
    for color in ("unknown", "#-12345", "#0000X0", "rgb(0,0,256)", "rgb(1.1,2,3)",
                  [1, 2, 3, 4], -1, 0x1000000, True):
        with pytest.raises(ValueError, match="Invalid color"):
            bridge._execute(action, {**params, "color": color})
    assert calls == []


def test_mixer_layout_omits_current_and_flags_custom_eq(monkeypatch):
    monkeypatch.setattr(bridge.mixer, "trackCount", lambda: 4)
    monkeypatch.setattr(bridge.mixer, "getTrackName", lambda i: ["Master", "Insert 1", "Insert 2"][i])
    monkeypatch.setattr(bridge.mixer, "getTrackColor", lambda i: 0x636C71)
    monkeypatch.setattr(bridge.mixer, "getTrackVolume", lambda i, *args: 0.8 if not args else 0)
    monkeypatch.setattr(bridge.mixer, "getTrackPan", lambda i: 0)
    monkeypatch.setattr(bridge.mixer, "getTrackStereoSep", lambda i: 0)
    monkeypatch.setattr(bridge.mixer, "isTrackArmed", lambda i: False)
    monkeypatch.setattr(bridge.mixer, "isTrackSlotsEnabled", lambda i: True)
    monkeypatch.setattr(bridge, "_slot_names", lambda i: {})
    for fn in ("isTrackRevPolarity", "isTrackSwapChannels", "isTrackMuteLock"):
        monkeypatch.setattr(bridge.mixer, fn, lambda i: False, raising=False)
    monkeypatch.setattr(bridge.mixer, "getRouteSendActive", lambda src, dst: dst == 0)
    monkeypatch.setattr(bridge.mixer, "getRouteToLevel", lambda src, dst: 0.8)
    monkeypatch.setattr(bridge.mixer, "getEqBandCount", lambda: 3)
    monkeypatch.setattr(bridge.mixer, "getEqGain", lambda tr, b, mode=0: 0 if mode else .5)
    monkeypatch.setattr(bridge.mixer, "getEqBandwidth", lambda tr, b: .267)
    monkeypatch.setattr(bridge.mixer, "getEqFrequency",
                        lambda tr, b, mode=0: ((90, 1500, 8000)[b] + (tr == 2) * 90) if mode else .5)
    layout = bridge._execute("mixer.allTracks", {"include_empty": True, "layout": True})
    assert [t["index"] for t in layout["tracks"]] == [0, 1, 2]
    assert layout["tracks"][1]["master_send_level"] == .8
    assert layout["tracks"][1]["customized"] is False
    assert layout["tracks"][2]["customized"] is True
    assert layout["routing_known"] is True

    def unreadable_send(src, dst):
        if (src, dst) == (2, 1):
            raise RuntimeError("unreadable incoming send")
        return dst == 0

    monkeypatch.setattr(bridge.mixer, "getRouteSendActive", unreadable_send)
    layout = bridge._execute("mixer.allTracks", {"include_empty": True, "layout": True})
    assert layout["routing_known"] is False
    assert layout["tracks"][2]["sends"] is None
    assert layout["tracks"][1]["sends"] == [0] and not layout["tracks"][1]["customized"]
    from fl_studio_mcp.tools.mixer import _organize_plan

    channels = [{"index": 0, "name": "Kick", "fx_track": 0, "type": 0}]
    prep, connects, disconnects, assignments, buses, notes = _organize_plan(
        channels, layout, True, True, False, True)
    assert not (prep or connects or disconnects or assignments or buses)
    assert "cannot verify insert routing" in notes[0]


def test_snapshot_eq_summary_uses_real_units_and_tolerates_older_api(monkeypatch):
    monkeypatch.setattr(bridge.mixer, "trackCount", lambda: 4)
    monkeypatch.setattr(bridge.mixer, "getEqGain", lambda tr, b, mode: b + 0.5)
    monkeypatch.setattr(bridge.mixer, "getEqFrequency", lambda tr, b, mode: (90, 1500, 8000)[b])
    track = bridge._execute("mixer.snapshot", {})["tracks"][1]
    assert track["eq"] == [{"band": b, "gain_db": b + 0.5, "freq_hz": f}
                           for b, f in enumerate((90, 1500, 8000))]
    monkeypatch.delattr(bridge.mixer, "getEqFrequency")
    assert "eq" not in bridge._execute("mixer.snapshot", {})["tracks"][1]


def test_readback_verifies_fruity_limiter_compressor_ratio(monkeypatch):
    monkeypatch.setattr(bridge.plugins, "isValid", lambda *a: True)
    value = [0.5]
    monkeypatch.setattr(bridge.plugins, "setParamValue", lambda v, *a: value.__setitem__(0, v))
    monkeypatch.setattr(bridge.plugins, "getParamValue", lambda *a: value[0])

    def display(*args):
        return "1:2.0" if value[0] == 0 else f"{value[0] * 4:.1f}:1"

    monkeypatch.setattr(bridge, "_param_value_string", display)
    loc = {"index": 1, "slot": 0, "location": "mixer", "param": 9, "target": "2.5 ratio"}
    assert bridge._execute("plugins.setParamValue", loc)["verified"]
    assert bridge._execute("plugins.getParam", loc)["verified"]
    assert bridge._param_amount("1:2.0", "ratio") == .5


def test_channel_unsolo_unmutes_every_channel(monkeypatch):
    # FL 26.1.7's soloChannel() can solo but not unsolo; the bridge unmutes all.
    muted = {0: 0, 1: 1, 2: 1}
    monkeypatch.setattr(bridge.channels, "channelCount", lambda *a: 3)
    monkeypatch.setattr(bridge.channels, "isChannelMuted", lambda i, *a: muted[i])
    monkeypatch.setattr(bridge.channels, "isChannelSolo",
                        lambda i, *a: int(not muted[i] and all(muted[j] for j in muted if j != i)))
    monkeypatch.setattr(bridge.channels, "soloChannel", lambda *a: None)  # no-op, as in FL

    def mute(i, value=-1, use_global=False):
        assert use_global is True
        muted[i] = (1 - muted[i]) if value == -1 else value

    monkeypatch.setattr(bridge.channels, "muteChannel", mute)
    assert bridge._HANDLERS["channels.solo"]({"index": 0, "solo": False}) == {"index": 0, "is_solo": False}
    assert muted == {0: 0, 1: 0, 2: 0}


def test_channel_unsolo_single_channel_rack_marks_unchanged(monkeypatch):
    # Live FL 26.2.1 evidence: with a single channel, isChannelSolo reads as
    # derived — the sole unmuted channel always reports soloed — so the
    # unmute-restore pass cannot clear solo. The handler must mark the missed
    # requested state ("unchanged") instead of returning a bare state echo,
    # which the receipt classifier would record as an acknowledged mutation.
    monkeypatch.setattr(bridge.channels, "channelCount", lambda *a: 1)
    monkeypatch.setattr(bridge.channels, "isChannelMuted", lambda i, *a: 0)
    monkeypatch.setattr(bridge.channels, "isChannelSolo", lambda i, *a: 1)
    mutes = []
    monkeypatch.setattr(bridge.channels, "muteChannel",
                        lambda i, value, use_global=False: mutes.append((i, value)))
    bridge._SOLO_MUTE_SNAPSHOT.clear()
    r = bridge._HANDLERS["channels.solo"]({"index": 0, "solo": False})
    assert r["is_solo"] is True
    assert r["unchanged"] is True
    assert "soloed" in r["note"]
    assert mutes == [(0, 0)]  # the unsolo pass still ran before the honest miss


def test_channel_unsolo_skips_stale_snapshot_after_rack_change(monkeypatch):
    """A channel deleted mid-solo shifts rack indices; restoring by the stale
    snapshot would mute whatever now sits at those indices. A count mismatch
    must skip the index-based restore (audit round 2 advisory guard)."""
    rack = {"count": 3, "muted": [False, True, False]}

    def mute(i, value=-1, use_global=False):
        if value == 0:
            rack["muted"][i] = False
        elif value == 1:
            rack["muted"][i] = True

    monkeypatch.setattr(bridge.channels, "channelCount", lambda *a: rack["count"])
    monkeypatch.setattr(bridge.channels, "isChannelMuted",
                        lambda i, *a: rack["muted"][i])
    monkeypatch.setattr(bridge.channels, "isChannelSolo",
                        lambda i, *a: int(not rack["muted"][i]
                                          and all(rack["muted"][j]
                                                  for j in range(rack["count"]) if j != i)))
    monkeypatch.setattr(bridge.channels, "soloChannel",
                        lambda index, use_global=False: None)
    monkeypatch.setattr(bridge.channels, "muteChannel", mute)

    bridge._execute("channels.solo", {"index": 0, "solo": True})
    assert rack["muted"] == [False, True, False]  # FL's solo mutes the others
    rack["count"] = 2            # channel 2 was deleted while the solo was armed
    rack["muted"] = [False, True]  # channel 1's pre-solo mute survives the deletion
    bridge._execute("channels.solo", {"index": 0, "solo": False})
    assert rack["muted"] == [False, False]  # unmute-all only; no stale-index mute


def test_channel_unsolo_skips_reordered_rack_same_count(monkeypatch):
    """A same-count reorder also invalidates the index-keyed restore: matching
    counts alone would mute whatever now sits at the stale indices, so the
    snapshot rides with channel names too. The user's Snare is muted before
    the solo, so a stale restore would re-mute the wrong channel."""
    rack = {"count": 3, "muted": [False, True, False], "names": ["Kick", "Snare", "Hat"]}

    def mute(i, value=-1, use_global=False):
        if value == 0:
            rack["muted"][i] = False
        elif value == 1:
            rack["muted"][i] = True

    def solo(index, use_global=False):
        rack["muted"] = [i != index for i in range(rack["count"])]

    monkeypatch.setattr(bridge.channels, "channelCount", lambda *a: rack["count"])
    monkeypatch.setattr(bridge.channels, "getChannelName",
                        lambda i, use_global=True: rack["names"][i])
    monkeypatch.setattr(bridge.channels, "isChannelMuted",
                        lambda i, *a: rack["muted"][i])
    monkeypatch.setattr(bridge.channels, "isChannelSolo",
                        lambda i, *a: int(not rack["muted"][i]
                                          and all(rack["muted"][j]
                                                  for j in range(rack["count"]) if j != i)))
    monkeypatch.setattr(bridge.channels, "soloChannel", solo)
    monkeypatch.setattr(bridge.channels, "muteChannel", mute)

    bridge._execute("channels.solo", {"index": 0, "solo": True})
    assert rack["muted"] == [False, True, True]
    rack["names"] = ["Snare", "Kick", "Hat"]  # reordered mid-solo, count unchanged
    bridge._execute("channels.solo", {"index": 0, "solo": False})
    assert rack["muted"] == [False, False, False]  # unmute-all only; no stale-index mute


def test_mixer_set_slot_sets_mix_and_switch(monkeypatch):
    monkeypatch.setattr(bridge.plugins, "isValid", lambda *a: True)
    monkeypatch.setattr(bridge.mixer, "getTrackPluginId", lambda tr, slot: 1000 * tr + slot * 100)
    events = []
    monkeypatch.setattr(bridge.general, "processRECEvent", lambda *a: events.append(a))
    monkeypatch.delattr(bridge.mixer, "setPluginMixLevel", raising=False)
    monkeypatch.setattr(bridge.midi, "REC_Plug_Mute", 0x70001F00, raising=False)  # as in FL's midi.py
    monkeypatch.setattr(bridge.midi, "REC_Plug_MixLevel", 0x70001F01, raising=False)
    r = bridge._execute("mixer.setSlot", {"track": 2, "slot": 3, "enabled": False, "mix": 1.5})
    assert r["slot"] == 3
    mute_event = 2300 + 0x70001F00
    mix_event = 2300 + 0x70001F01
    assert [(e[0], e[1]) for e in events] == [(mute_event, 0), (mix_event, bridge.midi.FromMIDI_Max)]


def test_mixer_set_slot_rejects_empty_slots(monkeypatch):
    monkeypatch.setattr(bridge.plugins, "isValid", lambda *a: False)
    with pytest.raises(ValueError, match="is empty"):
        bridge._HANDLERS["mixer.setSlot"]({"track": 1, "slot": 0, "mix": 0.5})
    with pytest.raises(ValueError, match="slot must be 0-9"):
        bridge._HANDLERS["mixer.setSlot"]({"track": 1, "slot": 10})


def test_mixer_load_effect_uses_the_audio_editor_launcher(monkeypatch, tmp_path):
    monkeypatch.setattr(bridge.midi, "__file__", str(tmp_path / "stubs" / "midi.py"), raising=False)
    fl_dir = tmp_path / "FL Studio 2026"
    preset = tmp_path / "Plugin database" / "Effects" / "Fruity Limiter.fst"
    names = {}
    monkeypatch.setattr(bridge.plugins, "isValid", lambda tr, s, *a: s in names)
    monkeypatch.setattr(bridge.plugins, "getPluginName", lambda tr, s, *a: names[s])
    launched = []

    def launch(reuse, filename, index, rel, guid):
        launched.append((index, rel))
        names[len(names)] = "Fruity Limiter"
        return 1

    monkeypatch.setattr(bridge.ui, "launchAudioEditor", launch)
    r = bridge._execute("mixer.loadEffect", {"track": 1, "preset": str(preset), "fl_dir": str(fl_dir)})
    assert r["ok"] is True and r["loaded"] == [{"slot": 0, "name": "Fruity Limiter"}]
    import os
    assert launched == [(1, os.path.relpath(str(preset), str(fl_dir / "Data" / "System")))]
    with pytest.raises(ValueError, match="absolute path"):
        bridge._HANDLERS["mixer.loadEffect"]({"track": 1, "preset": "Fruity Limiter"})


def test_mixer_load_effect_reports_a_preset_fl_ignored(monkeypatch, tmp_path):
    monkeypatch.setattr(bridge.plugins, "isValid", lambda *a: False)
    monkeypatch.setattr(bridge.ui, "launchAudioEditor", lambda *a: 0)
    r = bridge._execute("mixer.loadEffect", {"track": 1, "preset": str(tmp_path / "x.fst"),
                                             "fl_dir": str(tmp_path)})
    assert r["ok"] is False


def test_fl_data_system_dir_from_midi_module_path(monkeypatch):
    monkeypatch.setattr(bridge.midi, "__file__",
                        r"C:\Program Files\Image-Line\FL Studio 2026\Shared\Python\Lib\midi.py", raising=False)
    got = bridge._fl_data_system_dir({}).replace("\\", "/")
    assert got.endswith("FL Studio 2026/Data/System")


def test_set_recording_options_only_toggles_what_differs(monkeypatch):
    state = {"isMetronomeEnabled": True, "isLoopRecEnabled": False}
    for name in ("isMetronomeEnabled", "isLoopRecEnabled"):
        monkeypatch.setattr(bridge.ui, name, lambda n=name: state[n])
    toggled = []
    monkeypatch.setattr(bridge.transport, "globalTransport", lambda cmd, value, *a: toggled.append(cmd))
    r = bridge._execute("transport.setRecordingOptions", {"metronome": True, "loop_record": True})
    assert r["changed"] == ["loop_record"]
    assert r["options"]["loop_record"] is True and r["options"]["metronome"] is True
    assert toggled == [bridge.midi.FPT_LoopRecord]


def test_mixer_load_effect_reports_another_drive(monkeypatch, tmp_path):
    monkeypatch.setattr(bridge.plugins, "isValid", lambda *a: False)
    monkeypatch.setattr(bridge.os.path, "relpath", lambda *a: (_ for _ in ()).throw(ValueError("drives")))
    launched = []
    monkeypatch.setattr(bridge.ui, "launchAudioEditor", lambda *a: launched.append(a))
    preset = str(tmp_path / "Fruity Limiter.fst")
    r = bridge._execute("mixer.loadEffect", {"track": 1, "preset": preset, "fl_dir": str(tmp_path)})
    assert r["ok"] is False and r["other_drive"] is True and launched == []
    assert r["unchanged"] is True, "zero-action refusals must carry the non-blocking marker"


def test_plugins_set_preset_refusal_carries_unchanged_marker(monkeypatch):
    monkeypatch.delattr(bridge.plugins, "setPreset", raising=False)
    r = bridge._execute("plugins.setPreset", {"index": 0, "slot": -1, "preset": 0})
    assert r["ok"] is False and r["unchanged"] is True
    assert "plugin_next_preset" in r["error"]


def test_fl_data_system_dir_prefers_the_running_fl(monkeypatch):
    monkeypatch.setattr(bridge.midi, "__file__",
                        r"D:\FL Studio 2026\Shared\Python\Lib\midi.py", raising=False)
    got = bridge._fl_data_system_dir({"fl_dir": r"C:\Program Files\Image-Line\FL Studio 2024"})
    assert got.replace("\\", "/").endswith("FL Studio 2026/Data/System")


def test_parse_amount_handles_units_and_infinity():
    parse = bridge._parse_amount
    assert parse("-6.0 dB") == (-6.0, "db")
    assert parse("2.5 kHz") == (2500.0, "hz")
    assert parse("440Hz") == (440.0, "hz")
    assert parse("120 ms")[1] == "s" and abs(parse("120 ms")[0] - 0.12) < 1e-9
    assert parse("30%") == (30.0, "%")
    assert parse("-inf dB") == (float("-inf"), "db")
    assert parse("Off") is None


def _fake_param(monkeypatch, display):
    state = {"v": 0.5}
    monkeypatch.setattr(bridge.plugins, "isValid", lambda *a: True)
    monkeypatch.setattr(bridge.plugins, "getParamValue", lambda *a: state["v"])
    monkeypatch.setattr(bridge.plugins, "setParamValue", lambda v, *a: state.update(v=v))
    monkeypatch.setattr(bridge, "_param_value_string", lambda *a: display(state["v"]))
    return state


def test_set_param_value_finds_the_display_value(monkeypatch):
    # A descending, non-linear dB curve with -inf at the bottom.
    def display(v):
        return "-inf dB" if v >= 0.999 else "%.2f dB" % (12 - 60 * v ** 2)
    state = _fake_param(monkeypatch, display)
    r = bridge._HANDLERS["plugins.setParamValue"]({"index": 0, "param": 3, "target": "-6 dB"})
    assert r["verified"] is True and r["clamped"] is False
    assert abs((12 - 60 * state["v"] ** 2) + 6) < 0.05
    r = bridge._HANDLERS["plugins.setParamValue"]({"index": 0, "param": 3, "target": "+20 dB"})
    assert r["clamped"] is True and state["v"] == 0.0


def test_set_param_value_restores_non_numeric_parameters(monkeypatch):
    state = _fake_param(monkeypatch, lambda v: "Sine" if v < 0.5 else "Saw")
    r = bridge._HANDLERS["plugins.setParamValue"]({"index": 0, "param": 1, "target": "50%"})
    assert r["ok"] is False and state["v"] == 0.5
    with pytest.raises(ValueError, match="target must be a number"):
        bridge._HANDLERS["plugins.setParamValue"]({"index": 0, "param": 1, "target": "loud"})


def test_set_param_value_rejects_other_units(monkeypatch):
    state = _fake_param(monkeypatch, lambda v: "%.0f Hz" % (20 + 19980 * v))
    r = bridge._HANDLERS["plugins.setParamValue"]({"index": 0, "param": 1, "target": "-3 dB"})
    assert r["ok"] is False and state["v"] == 0.5
    r = bridge._HANDLERS["plugins.setParamValue"]({"index": 0, "param": 1, "target": "1.2 kHz"})
    assert r["verified"] is True


@pytest.mark.parametrize(("name", "target", "display", "position"), [
    ("Attack (ms)", "12 ms", lambda v: f"{v * 24:g}", .5),
    ("Frequency (kHz)", "1500 Hz", lambda v: f"{v * 6:g}", .25),
    ("Ratio", "3 ratio", lambda v: f"{1 + v * 8:g}", .25),
])
def test_bare_display_uses_parameter_name_unit(monkeypatch, name, target, display, position):
    state = _fake_param(monkeypatch, display)
    monkeypatch.setattr(bridge.plugins, "getParamName", lambda *a: name)
    loc = {"index": 0, "param": 1, "target": target}
    assert bridge._execute("plugins.setParamValue", loc)["verified"]
    assert state["v"] == pytest.approx(position, abs=1e-5)
    assert bridge._execute("plugins.getParam", loc)["verified"]


@pytest.mark.parametrize(("name", "target"), [("Time", "12 ms"), ("Frequency", "12 Hz")])
def test_calibrated_write_declines_ambiguous_bare_display_before_probing(monkeypatch, name, target):
    _fake_param(monkeypatch, lambda v: f"{v * 24:g}")
    monkeypatch.setattr(bridge.plugins, "getParamName", lambda *a: name)
    calls = []
    monkeypatch.setattr(bridge.plugins, "setParamValue", lambda *a: calls.append(a))
    loc = {"index": 0, "param": 1, "target": target}
    result = bridge._execute("plugins.setParamValue", loc)
    assert not result["ok"] and "no compatible unit" in result["error"]
    assert not bridge._execute("plugins.getParam", loc)["verified"] and calls == []


def test_fader_law_matches_fl():
    # Measured on FL 26.1.7: position -> dB shown by FL.
    for v, db in [(0.05, -35.827), (0.25, -19.050), (0.5, -9.179), (0.8, 0.0), (1.0, 5.590)]:
        assert abs(bridge._fader_db(v) - db) < 0.002
        assert abs(bridge._fader_position(db) - v) < 1e-4


def test_mixer_set_volume_db_uses_the_fader_law(monkeypatch):
    set_to = []
    monkeypatch.setattr(bridge.mixer, "setTrackVolume", lambda tr, v, *a: set_to.append(v))
    r = bridge._HANDLERS["mixer.setVolumeDb"]({"track": 1, "db": -6})
    assert abs(r["expected_db"] + 6) < 0.01 and r["clamped"] is False
    r = bridge._HANDLERS["mixer.setVolumeDb"]({"track": 1, "db": 12})
    assert r["volume"] == 1.0 and r["clamped"] is True
    r = bridge._HANDLERS["mixer.setVolumeDb"]({"track": 1, "db": float("-inf")})
    assert r["volume"] == 0.0 and r["expected_db"] is None
    assert set_to[-1] == 0.0


def test_playlist_selection_units_and_version_gate(monkeypatch):
    from types import SimpleNamespace
    bounds = [-1, -1]
    def choose(start, end, select_notes, loop, scroll):
        assert (select_notes, loop, scroll) == (False, True, False)
        bounds[:] = [start, end]
    a = SimpleNamespace(selectionStart=lambda: bounds[0], selectionEnd=lambda: bounds[1],
                        selectionIsActive=lambda: bounds[0] >= 0, selectionSet=choose,
                        selectionClear=lambda: bounds.__setitem__(slice(None), [-1, -1]))
    monkeypatch.setattr(bridge, "arrangement", a)
    monkeypatch.setattr(bridge.general, "getRecPPB", lambda: 384)
    assert bridge._execute("arrangement.setSelection", {"start_bar": 1.5, "end_bar": 3})["active"]
    assert bounds == [192, 768]
    with pytest.raises(ValueError):
        bridge._execute("arrangement.setSelection", {"start_bar": 3, "end_bar": 2})
    assert not bridge._execute("arrangement.clearSelection", {})["active"]
    del a.selectionSet, a.selectionClear, a.selectionIsActive
    assert not bridge._execute("arrangement.selectionStatus", {})["can_set"]
    assert not bridge._execute("arrangement.setSelection", {})["ok"]
    assert not bridge._execute("arrangement.clearSelection", {})["ok"]


def test_project_snapshot_reports_active_default_named_inserts(monkeypatch):
    def track(i):
        return {"index": i, "name": f"Insert {i}", "volume": .8, "volume_db": 0,
                "pan": 0, "stereo_separation": 0, "is_muted": False, "is_solo": False,
                "is_armed": False, "peak": 0, "slots": [], "sends": [0]}
    tracks = [track(i) for i in range(5)]
    tracks[1]["sends"] = [2]
    tracks[4].update(volume=0, volume_db=float("-inf"))
    monkeypatch.setattr(bridge, "h_mixer_snapshot", lambda _: {"tracks": tracks, "channels": [{"fx_track": 1}]})
    snapshot = bridge._execute("project.snapshot", {})
    assert [t["index"] for t in snapshot["mixer_tracks"]] == [0, 1, 2, 4]
    assert snapshot["mixer_tracks"][-1]["volume_db"] is None
    assert {"transport", "patterns", "metadata", "channels"} <= snapshot.keys()


@pytest.mark.parametrize("action,module,attribute", [
    ("channels.getStepParams", bridge.channels, "getCurrentStepParam"),
    ("channels.setStepParam", bridge.channels, "setStepParameterByIndex"),
    ("channels.fillEachNSteps", bridge.channels, "fillEachNSteps"),
    ("patterns.move", bridge.patterns, "movePattern"),
    ("patterns.duplicateData", bridge.patterns, "duplicatePatternData"),
    ("plugins.fpcPads", bridge.plugins, "getPadInfo"),
    ("mixer.getEQ", bridge.mixer, "getEqFrequency"),
    ("mixer.setEQBand", bridge.mixer, "setEqBandwidth"),
])
def test_wave2_api_gates(monkeypatch, action, module, attribute):
    monkeypatch.delattr(module, attribute, raising=False)
    monkeypatch.setattr(bridge.channels, "channelCount", lambda _: 2)
    args = {"index": 1, "track": 0, "band": 0, "bandwidth": .5}
    if action == "channels.getStepParams":
        args = {"index": 1, "step": 0}
    elif action == "channels.setStepParam":
        args = {"index": 1, "step": 0, "param": "velocity", "value": 75}
    elif action == "channels.fillEachNSteps":
        args = {"index": 1, "interval": 4}
    r = bridge._execute(action, args)
    assert r["ok"] is False and r["hint"]


def test_step_velocity_contour_writes_active_steps_and_verifies(monkeypatch):
    ch, pat = bridge.channels, bridge.patterns
    monkeypatch.setattr(ch, "channelCount", lambda use_global: 4)
    monkeypatch.setattr(pat, "getPatternLength", lambda p: 16 if p == 2 else 0)
    monkeypatch.setattr(pat, "patternNumber", lambda: 2)
    monkeypatch.setattr(bridge.general, "getRecPPQ", lambda: 96)
    monkeypatch.setattr(bridge.midi, "pVelocity", 5, raising=False)
    active = {0: True, 4: True, 8: True, 12: True}
    monkeypatch.setattr(ch, "getGridBit", lambda i, pos: active.get(pos, False))
    saved = {}

    def put(index, pattern, step, param, value, use_global):
        assert (index, pattern, use_global) == (1, 2, True)
        saved[step] = value

    monkeypatch.setattr(ch, "setStepParameterByIndex", put, raising=False)
    monkeypatch.setattr(ch, "getCurrentStepParam", lambda i, s, p, g: saved.get(s, -1),
                        raising=False)
    velocities = [112, -1, -1, -1, 104, -1, -1, -1, 112, -1, -1, -1, 104, -1, -1, -1]
    r = bridge._execute("channels.setStepVelocityContour",
                        {"index": 1, "pattern": 2, "velocities": velocities})
    assert r["verified"] is True and r["written"] == 4
    assert saved == {0: 112, 4: 104, 8: 112, 12: 104}


def test_step_velocity_contour_rejects_bad_values(monkeypatch):
    ch, pat = bridge.channels, bridge.patterns
    monkeypatch.setattr(ch, "channelCount", lambda use_global: 4)
    monkeypatch.setattr(pat, "getPatternLength", lambda p: 16)
    monkeypatch.setattr(pat, "patternNumber", lambda: 2)
    for bad in ({"index": 1, "pattern": 2, "velocities": [128]},
                {"index": 1, "pattern": 2, "velocities": ["loud"]},
                {"index": 1, "pattern": 2, "velocities": []},
                {"index": 1, "pattern": 2, "velocities": [-1] * 17},
                {"index": 1, "pattern": 2, "velocities": [0.9]},
                {"index": 1, "pattern": 2}):
        with pytest.raises(bridge._RejectedBeforeDispatch):
            bridge._execute("channels.setStepVelocityContour", bad)


def test_step_velocity_contour_readback_mismatch_is_unknown(monkeypatch):
    ch, pat = bridge.channels, bridge.patterns
    monkeypatch.setattr(ch, "channelCount", lambda use_global: 4)
    monkeypatch.setattr(pat, "getPatternLength", lambda p: 16 if p == 2 else 0)
    monkeypatch.setattr(pat, "patternNumber", lambda: 2)
    monkeypatch.setattr(bridge.general, "getRecPPQ", lambda: 96)
    monkeypatch.setattr(bridge.midi, "pVelocity", 5, raising=False)
    monkeypatch.setattr(ch, "getGridBit", lambda i, pos: pos in (0, 4))
    monkeypatch.setattr(ch, "setStepParameterByIndex", lambda *a: None, raising=False)
    monkeypatch.setattr(ch, "getCurrentStepParam", lambda i, s, p, g: -1, raising=False)
    r = bridge._execute("channels.setStepVelocityContour",
                        {"index": 1, "pattern": 2, "velocities": [112, -1, -1, -1, 104]})
    assert r["ok"] is False and r["status"] == "unknown"
    assert r["requested"] == [112, -1, -1, -1, 104]


def test_step_velocity_contour_needs_the_native_step_param_apis(monkeypatch):
    ch, pat = bridge.channels, bridge.patterns
    monkeypatch.delattr(ch, "setStepParameterByIndex", raising=False)
    monkeypatch.setattr(ch, "channelCount", lambda use_global: 4)
    monkeypatch.setattr(pat, "getPatternLength", lambda p: 16)
    monkeypatch.setattr(pat, "patternNumber", lambda: 2)
    r = bridge._execute("channels.setStepVelocityContour",
                        {"index": 1, "pattern": 2, "velocities": [100]})
    assert r["ok"] is False and r["hint"]


def test_step_graph_and_fill_use_global_channel_and_selected_pattern(monkeypatch):
    ch, pat = bridge.channels, bridge.patterns
    monkeypatch.setattr(ch, "channelCount", lambda use_global: 4 if use_global else 0)
    monkeypatch.setattr(pat, "getPatternLength", lambda p: 16 if p == 2 else 0)
    monkeypatch.setattr(pat, "patternNumber", lambda: 2)
    monkeypatch.setattr(bridge.general, "getRecPPQ", lambda: 96)
    saved = {}
    for number, attr in enumerate(bridge._STEP_PARAMS.values()):
        monkeypatch.setattr(bridge.midi, attr, number, raising=False)
    def put(index, pattern, step, param, value, use_global):
        assert (index, pattern, step, use_global) == (3, 2, 6, True)
        saved[param] = value
    monkeypatch.setattr(ch, "setStepParameterByIndex", put, raising=False)
    monkeypatch.setattr(ch, "getCurrentStepParam", lambda i, s, p, g: saved.get(p, 0),
                        raising=False)
    for key, value in (("repeat", 14), ("velocity", 75), ("shift", 24)):
        bridge._execute("channels.setStepParam", {"index": 3, "step": 6, "param": key, "value": value})
        assert bridge._execute("channels.getStepParams", {"index": 3, "step": 6})["params"][key] == value
    for params in ({"step": 16}, {"index": 4}, {"param": "repeat", "value": 15},
                   {"param": "shift", "value": 25}, {"param": "unknown"}):
        with pytest.raises(ValueError):
            bridge._execute("channels.setStepParam", {"index": 3, "step": 6, "param": "pan",
                                                      "value": 50, **params})
    calls = []
    monkeypatch.setattr(ch, "fillEachNSteps", lambda i, n, *, useGlobalIndex: calls.append((i, n, useGlobalIndex)),
                        raising=False)
    monkeypatch.setattr(ch, "getGridBit", lambda i, step, g: step % 4 == 0)
    assert bridge._execute("channels.fillEachNSteps", {"index": 3, "interval": 4})["steps"] == [1, 0, 0, 0] * 4
    assert calls == [(3, 4, True)]


def test_pattern_move_and_double(monkeypatch):
    calls = []
    monkeypatch.setattr(bridge.patterns, "movePattern", calls.append, raising=False)
    monkeypatch.setattr(bridge.patterns, "patternNumber", lambda: 3)
    monkeypatch.setattr(bridge.patterns, "getPatternName", lambda n: "Verse")
    monkeypatch.setattr(bridge.patterns, "duplicatePatternData", calls.append, raising=False)
    monkeypatch.setattr(bridge.patterns, "getPatternLength", lambda n: 32)
    assert bridge._execute("patterns.move", {"direction": -1}) == {"index": 3, "name": "Verse"}
    assert bridge._execute("patterns.duplicateData", {"index": 3})["length_steps"] == 32
    assert calls == [-1, 3]
    with pytest.raises(ValueError):
        bridge._execute("patterns.move", {"direction": 0})


def test_fpc_pads_and_non_fpc(monkeypatch):
    monkeypatch.setattr(bridge.channels, "channelCount", lambda _: 3)
    for i, name in enumerate(("Count", "Semitone", "Color", "Empty", "Muted")):
        monkeypatch.setattr(bridge.midi, "PAD_" + name, i, raising=False)
    monkeypatch.setattr(bridge.plugins, "isValid", lambda i, slot, g: i != 0)
    def read(index, slot, option, pad, use_global):
        assert index != 0 and slot == -1 and use_global
        if index == 1:
            raise RuntimeError("Plugin not valid")
        return (2, 36 + pad, 0x102030, pad, 0)[option]
    monkeypatch.setattr(bridge.plugins, "getPadInfo", read, raising=False)
    for index in (0, 1):
        assert bridge._execute("plugins.fpcPads", {"index": index})["ok"] is False
    r = bridge._execute("plugins.fpcPads", {"index": 2})
    assert r["count"] == 2 and r["pads"][1] == {
        "pad": 1, "semitone": 37, "color": "#102030", "empty": True, "muted": False}


def test_eq_real_units_readback_and_normalized_compatibility(monkeypatch):
    m = bridge.mixer
    state = {"gain": .5, "frequency": .5, "bandwidth": .5}
    for suffix, key in (("Gain", "gain"), ("Frequency", "frequency"), ("Bandwidth", "bandwidth")):
        monkeypatch.setattr(m, "setEq" + suffix, lambda t, b, v, key=key: state.update({key: v}),
                            raising=False)
    monkeypatch.setattr(m, "getEqBandCount", lambda: 3)
    monkeypatch.setattr(m, "getEqGain", lambda t, b, mode=0: state["gain"] * 36 - 18 if mode else state["gain"])
    monkeypatch.setattr(m, "getEqFrequency", lambda t, b, mode=0: 10 * 1600 ** state["frequency"]
                        if mode else state["frequency"])
    monkeypatch.setattr(m, "getEqBandwidth", lambda t, b: state["bandwidth"])
    def set_band(**changes):
        return bridge._execute("mixer.setEQBand", {"track": 0, "band": 2, **changes})["bands"][2]
    r = set_band(gain_db=-3, freq_hz=880, bandwidth=.62)
    assert r["gain_db"] == pytest.approx(-3)
    assert r["freq_hz"] == pytest.approx(880, abs=.1) and r["bandwidth"] == .62
    assert set_band(gain=-.2, frequency=.3)["gain"] == -.2
    before = dict(state)
    with pytest.raises(ValueError):
        set_band(gain_db=3, frequency=.5, freq_hz=123)
    with pytest.raises(ValueError):
        set_band(freq_hz=0)
    with pytest.raises(ValueError):
        set_band(gain_db=float("nan"))
    assert state == before
    # Older FL without mode-1 Hz readback restores the original frequency cleanly.
    monkeypatch.setattr(m, "getEqFrequency", lambda t, b: state["frequency"])
    r = bridge._execute("mixer.setEQBand", {"track": 0, "band": 2, "freq_hz": 440})
    assert r["ok"] is False and state == before


def test_time_signature_uses_native_setters(monkeypatch):
    calls = []
    for key in ("setNumerator", "setDenominator"):
        monkeypatch.setattr(bridge.general, key, calls.append, raising=False)
    bridge._execute("transport.setTimeSignature", {"numerator": 7, "denominator": 8})
    assert calls == [7, 8]
    with pytest.raises(ValueError):
        bridge._execute("transport.setTimeSignature", {"denominator": 3})


def test_slot_count_falls_back_to_legacy_ten_without_api(monkeypatch, tmp_path):
    monkeypatch.delattr(bridge.mixer, "getSlotCount", raising=False)
    loaded = {i: f"FX {i}" for i in range(10)}
    loaded[10] = "Hidden Slot 10"
    monkeypatch.setattr(bridge.plugins, "isValid", lambda tr, s, *a: s in loaded)
    monkeypatch.setattr(bridge.plugins, "getPluginName", lambda tr, s, *a: loaded[s])
    monkeypatch.setattr(bridge.plugins, "getParamCount", lambda tr, s, *a: 4)
    monkeypatch.setattr(bridge.mixer, "getTrackPluginId", lambda tr, s: 100 * tr + s)
    monkeypatch.setattr(bridge.mixer, "isTrackSlotsEnabled", lambda tr: True)

    assert len(bridge._execute("mixer.fxSlots", {"track": 1})["slots"]) == 10
    assert len(bridge._execute("mixer.trackInfo", {"track": 1})["fx_slots"]) == 10
    assert len(bridge._execute("plugins.listMixerTrack", {"track": 1})["slots"]) == 10

    assert bridge._execute("mixer.setSlot", {"track": 1, "slot": 9})["slot"] == 9
    with pytest.raises(ValueError, match="slot must be 0-9"):
        bridge._HANDLERS["mixer.setSlot"]({"track": 1, "slot": 10})
    with pytest.raises(ValueError, match="slot must be 0-9"):
        bridge._HANDLERS["mixer.setSlot"]({"track": 1, "slot": -1})

    launched = []
    monkeypatch.setattr(bridge.ui, "launchAudioEditor", lambda *a: launched.append(a))
    preset = str(tmp_path / "Limiter.fst")
    with pytest.raises(ValueError, match="all 10 FX slots of mixer track 1 are full"):
        bridge._HANDLERS["mixer.loadEffect"]({"track": 1, "preset": preset, "fl_dir": str(tmp_path)})
    assert launched == []


def test_slot_count_handles_zero_slots_and_invalid_values(monkeypatch, tmp_path):
    # Invalid return values or exceptions fall back to 10.
    for bad in (-1, True, False, None, "12"):
        monkeypatch.setattr(bridge.mixer, "getSlotCount", lambda tr, v=bad: v, raising=False)
        assert bridge._slot_count(1) == 10
    monkeypatch.setattr(
        bridge.mixer, "getSlotCount",
        lambda tr: (_ for _ in ()).throw(RuntimeError("api err")),
        raising=False,
    )
    assert bridge._slot_count(1) == 10
    # Wrong-arity TypeError also falls back safely to 10 rather than crashing.
    monkeypatch.setattr(bridge.mixer, "getSlotCount", lambda: 14, raising=False)
    assert bridge._slot_count(1) == 10

    # Track reporting zero allocated slots.
    monkeypatch.setattr(bridge.mixer, "getSlotCount", lambda tr: 0, raising=False)
    monkeypatch.setattr(bridge.mixer, "isTrackSlotsEnabled", lambda tr: True)
    assert bridge._execute("mixer.fxSlots", {"track": 1})["slots"] == []
    with pytest.raises(ValueError, match="no FX slots"):
        bridge._HANDLERS["mixer.setSlot"]({"track": 1, "slot": 0})
    with pytest.raises(ValueError, match="no FX slots"):
        bridge._HANDLERS["mixer.loadEffect"](
            {"track": 1, "preset": str(tmp_path / "x.fst"), "fl_dir": str(tmp_path)}
        )


def test_extended_fx_rack_per_track_capacity_and_slot_ten(monkeypatch):
    capacities = {0: 10, 1: 10, 2: 13}
    racks = {
        1: {0: "Fruity Balance"},
        2: {10: "Fruity Parametric EQ 2"},
    }
    monkeypatch.setattr(bridge.mixer, "trackCount", lambda: 5)
    monkeypatch.setattr(bridge.mixer, "getSlotCount", lambda tr: capacities.get(tr, 10), raising=False)
    monkeypatch.setattr(bridge.mixer, "getTrackName", lambda tr: "Master" if tr == 0 else f"Insert {tr}")
    monkeypatch.setattr(bridge.mixer, "getTrackColor", lambda tr: 0x636C71)
    monkeypatch.setattr(bridge.mixer, "getTrackVolume", lambda tr, *a: 0.8)
    monkeypatch.setattr(bridge.mixer, "getTrackPan", lambda tr: 0.0)
    monkeypatch.setattr(bridge.mixer, "getTrackStereoSep", lambda tr: 0.0)
    monkeypatch.setattr(bridge.mixer, "isTrackArmed", lambda tr: 0)
    monkeypatch.setattr(bridge.mixer, "isTrackSlotsEnabled", lambda tr: True)
    monkeypatch.setattr(bridge.mixer, "getTrackPluginId", lambda tr, s: 1000 * tr + s * 10)
    monkeypatch.setattr(bridge.mixer, "getPluginMixLevel", lambda tr, s: 0.75, raising=False)
    monkeypatch.setattr(bridge.mixer, "setPluginMixLevel", lambda tr, s, v: None, raising=False)
    monkeypatch.setattr(bridge.midi, "REC_Plug_Mute", 0x70001F00, raising=False)
    monkeypatch.setattr(bridge.device, "getLinkedValue", lambda ev: 1.0)
    monkeypatch.setattr(bridge.plugins, "isValid", lambda tr, s, *a: s in racks.get(tr, {}))
    monkeypatch.setattr(bridge.plugins, "getPluginName", lambda tr, s, *a: racks[tr][s])
    monkeypatch.setattr(bridge.plugins, "getParamCount", lambda tr, s, *a: 42 if s == 10 else 2)

    # Track 1 stays at 10 slots; track 2 exposes 13 slots with effect at index 10 and empty 11..12.
    t1_fx = bridge._execute("mixer.fxSlots", {"track": 1})["slots"]
    t2_fx = bridge._execute("mixer.fxSlots", {"track": 2})["slots"]
    assert [s["slot"] for s in t1_fx] == list(range(10))
    assert [s["slot"] for s in t2_fx] == list(range(13))
    assert t2_fx[10]["valid"] is True and t2_fx[10]["name"] == "Fruity Parametric EQ 2"
    assert t2_fx[10]["enabled"] is True and t2_fx[10]["mix"] == 0.75
    assert t2_fx[11]["valid"] is False and t2_fx[11]["name"] is None
    assert t2_fx[12]["valid"] is False and t2_fx[12]["name"] is None

    t1_info = bridge._execute("mixer.trackInfo", {"track": 1})["fx_slots"]
    t2_info = bridge._execute("mixer.trackInfo", {"track": 2})["fx_slots"]
    assert len(t1_info) == 10 and len(t2_info) == 13
    assert t2_info[10]["valid"] is True and t2_info[10]["name"] == "Fruity Parametric EQ 2"
    assert t2_info[11]["valid"] is False

    t1_plugs = bridge._execute("plugins.listMixerTrack", {"track": 1})["slots"]
    t2_plugs = bridge._execute("plugins.listMixerTrack", {"track": 2})["slots"]
    assert len(t1_plugs) == 10 and len(t2_plugs) == 13
    assert t2_plugs[10] == {"slot": 10, "valid": True, "name": "Fruity Parametric EQ 2", "param_count": 42}
    assert t2_plugs[12] == {"slot": 12, "valid": False, "name": None, "param_count": 0}

    # Layout, snapshot, and checkpoint pick up slot 10 via the same capacity source.
    layout_tracks = {
        t["index"]: t
        for t in bridge._execute("mixer.allTracks", {"include_empty": True, "layout": True})["tracks"]
    }
    assert layout_tracks[2]["slots"] == [{"slot": 10, "name": "Fruity Parametric EQ 2", "enabled": True}]
    assert layout_tracks[2]["customized"] is True
    snap = {t["index"]: t for t in bridge._execute("mixer.snapshot", {})["tracks"]}
    assert snap[2]["slots"] == [{"slot": 10, "name": "Fruity Parametric EQ 2", "enabled": True}]
    ckpt = bridge._execute("mixer.checkpointTrack", {"track": 2})
    assert ckpt["slots"] == {"10": {"name": "Fruity Parametric EQ 2", "enabled": True, "mix": 0.75}}

    # setSlot accepts slot 10 on track 2, rejects empty higher slots and exact boundary indices.
    events = []
    monkeypatch.setattr(bridge.general, "processRECEvent", lambda *a: events.append(a))
    res = bridge._execute("mixer.setSlot", {"track": 2, "slot": 10, "enabled": False, "mix": 0.4})
    assert res == {"track": 2, "slot": 10, "name": "Fruity Parametric EQ 2",
                   "enabled": False, "mix": 0.4}
    assert events and events[0][0] == 2100 + 0x70001F00 and events[0][1] == 0

    with pytest.raises(ValueError, match="FX slot 11 of mixer track 2 is empty"):
        bridge._HANDLERS["mixer.setSlot"]({"track": 2, "slot": 11, "enabled": True})
    with pytest.raises(ValueError, match="FX slot 12 of mixer track 2 is empty"):
        bridge._HANDLERS["mixer.setSlot"]({"track": 2, "slot": 12, "enabled": True})
    with pytest.raises(ValueError, match="slot must be 0-12"):
        bridge._HANDLERS["mixer.setSlot"]({"track": 2, "slot": 13, "enabled": True})
    with pytest.raises(ValueError, match="slot must be 0-9"):
        bridge._HANDLERS["mixer.setSlot"]({"track": 1, "slot": 10, "enabled": True})
    with pytest.raises(ValueError, match="slot must be an integer"):
        bridge._HANDLERS["mixer.setSlot"]({"track": 2, "slot": True, "enabled": True})


def test_mixer_load_effect_uses_higher_free_slot_and_rejects_full_extended_rack(monkeypatch, tmp_path):
    monkeypatch.setattr(bridge.midi, "__file__", str(tmp_path / "stubs" / "midi.py"), raising=False)
    fl_dir = tmp_path / "FL Studio 2026"
    preset = str(tmp_path / "Plugin database" / "Effects" / "Fruity Limiter.fst")
    capacity = {1: 10, 2: 12}
    racks = {
        1: {i: f"FX {i}" for i in range(10)},
        2: {i: f"FX {i}" for i in range(10)},
    }
    monkeypatch.setattr(bridge.mixer, "getSlotCount", lambda tr: capacity[tr], raising=False)
    monkeypatch.setattr(bridge.plugins, "isValid", lambda tr, s, *a: s in racks[tr])
    monkeypatch.setattr(bridge.plugins, "getPluginName", lambda tr, s, *a: racks[tr][s])

    launched = []

    def launch(reuse, filename, tr, rel, guid):
        launched.append(tr)
        free = next(s for s in range(capacity[tr]) if s not in racks[tr])
        racks[tr][free] = "Fruity Limiter"
        return 1

    monkeypatch.setattr(bridge.ui, "launchAudioEditor", launch)

    # Track 1 (10/10 full) is rejected without calling launchAudioEditor.
    with pytest.raises(ValueError, match="all 10 FX slots of mixer track 1 are full"):
        bridge._HANDLERS["mixer.loadEffect"]({"track": 1, "preset": preset, "fl_dir": str(fl_dir)})
    assert launched == []

    # Track 2 (first 10 occupied, capacity 12) loads into slot 10, then slot 11.
    r10 = bridge._execute("mixer.loadEffect", {"track": 2, "preset": preset, "fl_dir": str(fl_dir)})
    assert r10["ok"] is True and r10["loaded"] == [{"slot": 10, "name": "Fruity Limiter"}]
    r11 = bridge._execute("mixer.loadEffect", {"track": 2, "preset": preset, "fl_dir": str(fl_dir)})
    assert r11["ok"] is True and r11["loaded"] == [{"slot": 11, "name": "Fruity Limiter"}]
    assert launched == [2, 2]

    # Now all 12 slots on track 2 are full.
    with pytest.raises(ValueError, match="all 12 FX slots of mixer track 2 are full"):
        bridge._HANDLERS["mixer.loadEffect"]({"track": 2, "preset": preset, "fl_dir": str(fl_dir)})
    assert launched == [2, 2]

    # If FL dynamically grows capacity while loading, the post-load diff sees the new slot.
    capacity[3] = 11
    racks[3] = {i: f"FX {i}" for i in range(10)}

    def launch_and_grow(reuse, filename, tr, rel, guid):
        capacity[tr] = 12
        racks[tr][11] = "Fruity Reeverb 2"
        return 1

    monkeypatch.setattr(bridge.ui, "launchAudioEditor", launch_and_grow)
    rg = bridge._execute("mixer.loadEffect", {"track": 3, "preset": preset, "fl_dir": str(fl_dir)})
    assert rg["ok"] is True and rg["loaded"] == [{"slot": 11, "name": "Fruity Reeverb 2"}]


def test_fx_intent_resolve_target_end_to_end_with_bridge_slot_capacity(monkeypatch):
    from fl_studio_mcp import fx_intents

    capacities = {1: 10, 2: 12}
    racks = {2: {10: "Fruity Parametric EQ 2"}}
    eq_params = ("Band 1 type", "Band 1 freq", "Band 1 order")
    monkeypatch.setattr(bridge.mixer, "trackCount", lambda: 4)
    monkeypatch.setattr(bridge.mixer, "getSlotCount", lambda tr: capacities[tr], raising=False)
    monkeypatch.setattr(bridge.mixer, "isTrackSlotsEnabled", lambda tr: True)
    monkeypatch.setattr(bridge.mixer, "getTrackPluginId", lambda tr, s: 100 * tr + s)
    monkeypatch.setattr(bridge.mixer, "getPluginMixLevel", lambda tr, s: 1.0, raising=False)
    monkeypatch.setattr(bridge.midi, "REC_Plug_Mute", 0x70001F00, raising=False)
    monkeypatch.setattr(bridge.device, "getLinkedValue", lambda ev: 1.0)
    monkeypatch.setattr(bridge.plugins, "isValid", lambda tr, s, *a: s in racks.get(tr, {}))
    monkeypatch.setattr(bridge.plugins, "getPluginName", lambda tr, s, *a: racks[tr][s])
    monkeypatch.setattr(bridge.plugins, "getParamCount", lambda tr, s, *a: len(eq_params))
    monkeypatch.setattr(bridge.plugins, "getParamName", lambda i, tr, s, *a: eq_params[i])
    monkeypatch.setattr(bridge.plugins, "getParamValue", lambda i, tr, s, *a: 0.5)

    class BridgeClient:
        def call(self, action, **params):
            return bridge._execute(action, params)

    values, _, _ = fx_intents.settings("high_pass", 1.0, None, None)
    with pytest.raises(ValueError, match="slot must be 0–9"):
        fx_intents.resolve_target(BridgeClient(), 1, "high_pass", values, slot=10, auto_load=False)
    plan = fx_intents.resolve_target(BridgeClient(), 2, "high_pass", values, slot=10, auto_load=False)
    assert plan["target"] == "plugin" and plan["slot"] == 10 and plan["plugin"] == "Fruity Parametric EQ 2"
    with pytest.raises(ValueError, match="slot must be 0–11"):
        fx_intents.resolve_target(BridgeClient(), 2, "high_pass", values, slot=12, auto_load=False)


# ---- project load, changed flag, browser, snap and step edit ------------------

@pytest.mark.parametrize("action,params", [
    ("project.loadStatus", {}),
    ("project.changedFlag", {}),
    ("ui.browserNavigate", {"direction": 1}),
    ("ui.browserNavigate", {"tab": 1}),
    ("ui.browserSelect", {"action": "toggle"}),
    ("ui.browserSelect", {"action": "preview"}),
    ("ui.snapMode", {}),
    ("ui.snapMode", {"mode": 3}),
    ("transport.stepEdit", {"passthrough_notes": False}),
])
def test_new_handlers_run_against_stubs(monkeypatch, action, params):
    monkeypatch.setattr(bridge, "_STEP_EDIT_PASSTHROUGH", False)
    assert isinstance(bridge._execute(action, params), dict)


def test_on_project_load_is_reported_in_status_and_heartbeat(monkeypatch):
    beats = []
    monkeypatch.setattr(bridge, "_LAST_PROJECT_LOAD", None)
    monkeypatch.setattr(bridge, "_write_heartbeat", lambda **kw: beats.append(kw))
    assert bridge._execute("project.loadStatus", {}) == {"ok": True, "last_project_load": None}
    assert bridge._execute("meta.ping", {})["last_project_load"] is None
    assert "last_project_load" not in bridge._heartbeat_status()

    monkeypatch.setattr(bridge.time, "time", lambda: 1234.5)
    bridge.OnProjectLoad(bridge.midi.PL_Start)
    assert bridge._LAST_PROJECT_LOAD == {"status": 0, "state": "start", "ok": False, "ts": 1234.5}
    bridge.OnProjectLoad(bridge.midi.PL_LoadOk)
    loaded = {"status": 100, "state": "loaded", "ok": True, "ts": 1234.5}
    assert bridge._execute("project.loadStatus", {})["last_project_load"] == loaded
    assert bridge._execute("meta.ping", {})["last_project_load"] == loaded
    assert bridge._heartbeat_status()["last_project_load"] == loaded   # what the heartbeat writes
    assert beats == [{"force": True}, {"force": True}]
    bridge.OnProjectLoad(bridge.midi.PL_LoadError)
    assert bridge._LAST_PROJECT_LOAD["state"] == "error" and bridge._LAST_PROJECT_LOAD["ok"] is False
    bridge.OnProjectLoad("garbage")   # logged, never raised
    assert bridge._LAST_PROJECT_LOAD["state"] == "error"


def test_native_save_dispatch_is_not_persistence(monkeypatch):
    transport = Mock()
    monkeypatch.setattr(bridge, "transport", transport)
    monkeypatch.setattr(bridge, "_fpt", lambda name: 42)
    result = bridge._execute("project.save", {})
    assert result["ok"] is False and result["status"] == "dispatched"
    assert result["dispatched"] is True
    transport.globalTransport.assert_called_once_with(42, 1)


def test_save_as_does_not_dispatch_save_new_version(monkeypatch):
    transport = Mock()
    monkeypatch.setattr(bridge, "transport", transport)
    monkeypatch.setattr(bridge, "_fpt", lambda name: 42)
    response = bridge._action_response({"action": "project.saveAs", "params": {"path": "requested.flp"}})
    assert response["ok"] is False and response["status"] == "rejected"
    assert "File > Save as" in response["error"]
    transport.globalTransport.assert_not_called()


def test_project_changed_flag_and_version_gate(monkeypatch):
    monkeypatch.setattr(bridge.general, "getChangedFlag", lambda: 2)
    assert bridge._execute("project.changedFlag", {}) == {"ok": True, "changed": True, "flag": 2}
    monkeypatch.setattr(bridge.general, "getChangedFlag", lambda: 0)
    assert bridge._execute("project.changedFlag", {}) == {"ok": True, "changed": False, "flag": 0}
    monkeypatch.delattr(bridge.general, "getChangedFlag")
    result = bridge._execute("project.changedFlag", {})
    assert result["ok"] is False and result["hint"]


def test_browser_navigate_tabs_and_items(monkeypatch):
    ui = SimpleNamespace(
        navigateBrowser=Mock(return_value="Drums"),
        navigateBrowserTabs=Mock(return_value="Plugin database"),
        getFocusedNodeCaption=Mock(return_value="Kick.wav"),
        getFocusedNodeFileType=Mock(return_value=7),
    )
    monkeypatch.setattr(bridge, "ui", ui)
    out = bridge._execute("ui.browserNavigate", {"direction": 1, "shift": True, "tab": 1})
    assert out == {"ok": True, "tab": "Plugin database", "item": "Drums", "direction": 1, "shift": True,
                   "caption": "Kick.wav", "file_type": 7}
    # navigateBrowserTabs takes FPT_Right / FPT_Left (43 / 42), not a signed step.
    ui.navigateBrowserTabs.assert_called_once_with(bridge.midi.FPT_Right)
    assert bridge.midi.FPT_Right == 43 and bridge.midi.FPT_Left == 42
    ui.navigateBrowser.assert_called_once_with(1, True)
    bridge._execute("ui.browserNavigate", {"direction": -3, "tab": -5})
    ui.navigateBrowser.assert_called_with(0, False)   # FL's "previous"
    ui.navigateBrowserTabs.assert_called_with(bridge.midi.FPT_Left)
    ui.navigateBrowserTabs.reset_mock()
    out = bridge._execute("ui.browserNavigate", {"tab": 0})   # 0 = stay on this tab
    ui.navigateBrowserTabs.assert_not_called()
    assert "tab" not in out
    ui.navigateBrowser.reset_mock()
    out = bridge._execute("ui.browserNavigate", {})
    assert out["caption"] == "Kick.wav" and "item" not in out
    ui.navigateBrowser.assert_not_called()
    with pytest.raises(ValueError, match="direction"):
        bridge._execute("ui.browserNavigate", {"direction": "up"})
    with pytest.raises(ValueError, match="tab"):
        bridge._execute("ui.browserNavigate", {"tab": 1.5})
    del ui.navigateBrowserTabs
    gated = bridge._execute("ui.browserNavigate", {"tab": 1})
    assert gated["ok"] is False and "navigateBrowserTabs" in gated["error"]
    assert bridge._execute("ui.browserNavigate", {"tab": 0})["ok"] is True   # no tab API needed


def test_browser_tabs_fall_back_to_fl_2026_fpt_values(monkeypatch):
    ui = SimpleNamespace(navigateBrowserTabs=Mock(return_value="Current project"),
                         getFocusedNodeCaption=Mock(return_value=None))
    monkeypatch.setattr(bridge, "ui", ui)
    monkeypatch.delattr(bridge.midi, "FPT_Left", raising=False)
    monkeypatch.delattr(bridge.midi, "FPT_Right", raising=False)
    bridge._execute("ui.browserNavigate", {"tab": -1})
    bridge._execute("ui.browserNavigate", {"tab": 2})
    assert [c.args for c in ui.navigateBrowserTabs.call_args_list] == [(42,), (43,)]


@pytest.mark.parametrize("action,fn", [
    ("select", "selectBrowserMenuItem"), ("preview", "previewBrowserMenuItem"), ("toggle", "toggleBrowserNode"),
])
def test_browser_select_dispatch_and_gate(monkeypatch, action, fn):
    ui = SimpleNamespace(getFocusedNodeCaption=lambda: "Pad", getFocusedNodeFileType=lambda: 3)
    setattr(ui, fn, Mock())
    monkeypatch.setattr(bridge, "ui", ui)
    assert bridge._execute("ui.browserSelect", {"action": action}) == {
        "ok": True, "action": action, "caption": "Pad", "file_type": 3}
    getattr(ui, fn).assert_called_once_with()
    delattr(ui, fn)
    assert bridge._execute("ui.browserSelect", {"action": action})["ok"] is False
    with pytest.raises(ValueError, match="action must be"):
        bridge._execute("ui.browserSelect", {"action": "delete"})


def test_browser_select_defaults_to_select_without_caption_api(monkeypatch):
    ui = SimpleNamespace(selectBrowserMenuItem=Mock())
    monkeypatch.setattr(bridge, "ui", ui)
    assert bridge._execute("ui.browserSelect", {}) == {
        "ok": True, "action": "select", "caption": None, "file_type": None}


def test_snap_mode_table_matches_fl_midi_constants():
    from fl_studio_mcp.tools.ui import SNAP_MODES

    expected = {
        "Snap_Line": 0, "Snap_Cell": 1, "Snap_None": 3, "Snap_SixthStep": 4, "Snap_FourthStep": 5,
        "Snap_ThirdStep": 6, "Snap_HalfStep": 7, "Snap_Step": 8, "Snap_SixthBeat": 9,
        "Snap_FourthBeat": 10, "Snap_ThirdBeat": 11, "Snap_HalfBeat": 12, "Snap_Beat": 13,
        "Snap_Bar": 14, "Snap_Events": 16, "Snap_Markers": 17,
    }
    assert {const: code for _name, const, code in bridge._SNAP_MODES} == expected
    assert [(name, code) for name, _const, code in bridge._SNAP_MODES] == list(SNAP_MODES.items())
    for const, code in expected.items():   # the stubs agree where they define the constant
        assert getattr(bridge.midi, const, code) == code


def test_snap_mode_server_names_and_validation():
    from fl_studio_mcp.tools.ui import snap_mode_code

    assert snap_mode_code("beat") == 13 and snap_mode_code("Half-Beat") == 12
    assert snap_mode_code("Snap_SixthStep") == 4 and snap_mode_code("  bar ") == 14
    assert snap_mode_code(0) == 0 and snap_mode_code("16") == 16
    for bad in (15, 2, -2, 99, True):
        with pytest.raises(ValueError):
            snap_mode_code(bad)
    with pytest.raises(ValueError, match="Unknown snap mode"):
        snap_mode_code("triplet")


def test_snap_mode_get_set_relative_fallback_and_gate(monkeypatch):
    ui = SimpleNamespace(getSnapMode=Mock(return_value=8), setSnapMode=Mock(), snapMode=Mock())
    monkeypatch.setattr(bridge, "ui", ui)
    assert bridge._execute("ui.snapMode", {}) == {"ok": True, "mode": 8, "name": "step"}
    assert bridge._execute("ui.snapMode", {"mode": 14}) == {
        "ok": True, "mode": 14, "name": "bar", "previous": 8, "method": "absolute"}
    ui.setSnapMode.assert_called_once_with(14)
    assert bridge._execute("ui.snapMode", {"mode": "Half Beat"})["mode"] == 12
    assert bridge._execute("ui.snapMode", {"mode": "fourth_step"})["mode"] == 5
    assert bridge._execute("ui.snapMode", {"mode": "13"})["name"] == "beat"
    del ui.setSnapMode
    assert bridge._execute("ui.snapMode", {"mode": 3})["method"] == "relative"
    ui.snapMode.assert_called_once_with(-5)
    ui.snapMode.reset_mock()
    ui.getSnapMode.return_value = 14
    bridge._execute("ui.snapMode", {"mode": 16})   # Bar -> Events skips the unused code 15
    ui.snapMode.assert_called_once_with(1)
    for bad in (5000, 15, 2, -2):
        with pytest.raises(ValueError, match="Snap"):
            bridge._execute("ui.snapMode", {"mode": bad})
    with pytest.raises(ValueError, match="Unknown snap mode"):
        bridge._execute("ui.snapMode", {"mode": "eighth"})
    with pytest.raises(ValueError, match="integer"):
        bridge._execute("ui.snapMode", {"mode": True})
    del ui.getSnapMode
    assert bridge._execute("ui.snapMode", {})["ok"] is False


def test_step_edit_toggles_only_when_needed_and_sets_passthrough(monkeypatch):
    monkeypatch.setattr(bridge, "_STEP_EDIT_PASSTHROUGH", None)
    state = {"on": False}
    toggled = []
    monkeypatch.setattr(bridge.ui, "getStepEditMode", lambda: state["on"], raising=False)
    monkeypatch.setattr(bridge.transport, "globalTransport", lambda cmd, value, *a: toggled.append((cmd, value)))
    out = bridge._execute("transport.stepEdit", {"enabled": True, "passthrough_notes": True})
    assert out == {"ok": True, "step_edit": True, "changed": True, "passthrough_notes": True}
    assert toggled == [(bridge.midi.FPT_StepEdit, 1)] and bridge._STEP_EDIT_PASSTHROUGH is True
    state["on"] = True
    out = bridge._execute("transport.stepEdit", {"enabled": True})
    assert out["changed"] is False and len(toggled) == 1 and out["passthrough_notes"] is True
    assert bridge._execute("transport.stepEdit", {}) == {
        "ok": True, "step_edit": True, "changed": False, "passthrough_notes": True}
    out = bridge._execute("transport.stepEdit", {"enabled": False, "passthrough_notes": False})
    assert out["step_edit"] is False and out["changed"] is True and bridge._STEP_EDIT_PASSTHROUGH is False
    monkeypatch.delattr(bridge.ui, "getStepEditMode")
    gated = bridge._execute("transport.stepEdit", {"enabled": True})
    assert gated["ok"] is False and len(toggled) == 2
    # Passthrough alone works without the getter.
    assert bridge._execute("transport.stepEdit", {"passthrough_notes": True})["passthrough_notes"] is True
    # ...and is still applied when the toggle itself is unsupported.
    gated = bridge._execute("transport.stepEdit", {"enabled": True, "passthrough_notes": False})
    assert gated["ok"] is False and gated["passthrough_notes"] is False
    assert bridge._STEP_EDIT_PASSTHROUGH is False and len(toggled) == 2


def _midi_event(status, data1=60, data2=100):
    return SimpleNamespace(status=status, data1=data1, data2=data2, handled=None)


def test_on_midi_msg_passes_notes_through_for_step_edit(monkeypatch):
    ticks = []
    monkeypatch.setattr(bridge, "_run_bridge_tick", lambda: ticks.append(1))
    monkeypatch.setattr(bridge, "_midi_wakes", 0)
    monkeypatch.setattr(bridge, "_STEP_EDIT_PASSTHROUGH", True)
    for status in (0x80, 0x90, 0x9F):
        note = _midi_event(status)
        bridge.OnMidiMsg(note)
        assert note.handled is False
    cc = _midi_event(0xB0, 1, 64)
    bridge.OnMidiMsg(cc)
    assert cc.handled is None     # untouched
    wake = _midi_event(bridge.WAKE_STATUS, bridge.WAKE_CONTROLLER, 127)
    bridge.OnMidiMsg(wake)
    assert wake.handled is True and ticks == [1] and bridge._midi_wakes == 1

    # Default (never configured): notes are left to FL untouched.
    monkeypatch.setattr(bridge, "_STEP_EDIT_PASSTHROUGH", None)
    note = _midi_event(0x90)
    bridge.OnMidiMsg(note)
    assert note.handled is None


def test_step_edit_passthrough_false_swallows_notes(monkeypatch):
    monkeypatch.setattr(bridge, "_run_bridge_tick", lambda: None)
    monkeypatch.setattr(bridge, "_STEP_EDIT_PASSTHROUGH", None)
    monkeypatch.delattr(bridge.ui, "getStepEditMode", raising=False)
    out = bridge._execute("transport.stepEdit", {"passthrough_notes": False})
    assert out["ok"] is True and out["passthrough_notes"] is False
    for status in (0x80, 0x85, 0x90, 0x9F):
        note = _midi_event(status)
        bridge.OnMidiMsg(note)
        assert note.handled is True   # swallowed: never reaches FL
    cc = _midi_event(0xB0, 1, 64)
    bridge.OnMidiMsg(cc)
    assert cc.handled is None          # only notes are swallowed
    bridge._execute("transport.stepEdit", {"passthrough_notes": True})
    note = _midi_event(0x90)
    bridge.OnMidiMsg(note)
    assert note.handled is False


@pytest.mark.parametrize("action,params", [
    ("transport.setPlaybackSpeed", {}), ("transport.setPlaybackSpeed", {"speed": True}),
    ("transport.setPlaybackSpeed", {"speed": "1"}), ("transport.setPlaybackSpeed", {"speed": 5}),
    ("patterns.move", {}), ("patterns.move", {"direction": True}), ("patterns.move", {"direction": "1"}),
])
def test_required_mutation_arguments_have_no_implicit_defaults(monkeypatch, action, params):
    setter = Mock()
    monkeypatch.setattr(bridge.transport, "setPlaybackSpeed", setter)
    monkeypatch.setattr(bridge.patterns, "movePattern", setter, raising=False)
    reply = bridge._action_response({"action": action, "params": params})
    assert reply["ok"] is False and reply["status"] == "rejected"
    setter.assert_not_called()


@pytest.mark.parametrize("mode", [None, "invalid", True, 0, [], "Song"])
def test_loop_mode_invalid_never_toggles(monkeypatch, mode):
    t = Mock()
    t.getLoopMode.return_value = 1
    monkeypatch.setattr(bridge, "transport", t)
    params = {} if mode is None else {"mode": mode}
    result = bridge._action_response({"action":"transport.setLoopMode", "params":params})
    assert result["ok"] is False and result["status"] == "rejected"
    t.setLoopMode.assert_not_called()


@pytest.mark.parametrize("start,target,end", [(1,"song",1),(0,"song",1),(1,"pattern",0),(1,"pattern",1)])
def test_loop_mode_observed_not_echoed(monkeypatch,start,target,end):
    t = Mock()
    t.getLoopMode.side_effect = [start,end]
    monkeypatch.setattr(bridge,"transport",t)
    r = bridge._execute("transport.setLoopMode",{"mode":target})
    assert r["mode"] == ("song" if end == 1 else "pattern")
    assert r.get("ok",True) is (end == (1 if target == "song" else 0))
    assert t.setLoopMode.call_count == int(start != (1 if target == "song" else 0))


@pytest.mark.parametrize("action,params", [
    ("transport.setPosition",{}),("transport.setPosition",{"position":True}),
    ("transport.setPosition",{"position":"0"}),("transport.setPosition",{"position":0,"unit":"invalid"}),
    ("transport.setPosition",{"position":-1}),("transport.setPosition",{"position":float("inf")}),
    ("transport.setTimeSignature",{}),("transport.setTimeSignature",{"numerator":4}),
    ("transport.setTimeSignature",{"numerator":"4","denominator":4}),
    ("transport.setTimeSignature",{"numerator":True,"denominator":4}),
    ("transport.setTimeSignature",{"numerator":4,"denominator":3}),
])
def test_required_transport_parameters_reject_before_native_edit(monkeypatch,action,params):
    t=Mock()
    g=Mock()
    monkeypatch.setattr(bridge,"transport",t)
    monkeypatch.setattr(bridge,"general",g)
    result=bridge._action_response({"action":action,"params":params})
    assert result["ok"] is False and result["status"]=="rejected"
    t.setSongPos.assert_not_called()
    g.setNumerator.assert_not_called()
    g.setDenominator.assert_not_called()
    g.processRECEvent.assert_not_called()


@pytest.mark.parametrize("action,params", [
    ("patterns.select",{}),("patterns.rename",{"index":1}),
    ("patterns.setColor",{"index":1}),("patterns.clear",{"index":True}),
    ("patterns.delete",{"index":"1"}),("channels.setName",{"index":0}),
    ("mixer.setName",{"track":1}),("playlist.setTrackName",{"track":1}),
    ("playlist.addMarker",{"name":"new"}),
    ("plugins.setParam",{"index":0,"param":0,"value":True}),
    ("plugins.setParam",{"index":0,"param":0,"value":0.5,"location":"invalid"}),
    ("mixer.setSlot",{"track":1,"slot":0,"enabled":False,"mix":"invalid"}),
])
def test_other_confirmed_raw_mutation_input_gaps(monkeypatch,action,params):
    setter=Mock()
    for module,name in [(bridge.patterns,"jumpToPattern"),(bridge.patterns,"setPatternName"),
                        (bridge.patterns,"setPatternColor"),(bridge.patterns,"clearPattern"),
                        (bridge.channels,"setChannelName"),(bridge.mixer,"setTrackName"),
                        (bridge.playlist,"setTrackName"),(bridge.arrangement,"addAutoTimeMarker"),
                        (bridge.plugins,"setParamValue"),(bridge.general,"processRECEvent")]:
        monkeypatch.setattr(module,name,setter,raising=False)
    monkeypatch.setattr(bridge.plugins,"isValid",lambda *_:True)
    monkeypatch.setattr(bridge,"_check_slot",lambda *_:0)
    result=bridge._action_response({"action":action,"params":params})
    assert result["ok"] is False and result["status"]=="rejected"
    setter.assert_not_called()


@pytest.mark.parametrize("action,params", [
    ("channels.setGridBit", {"index": 0, "position": 16, "value": True}),
    ("channels.setStepSequence", {"index": 0, "pattern": 2, "steps": [1] * 17}),
    ("channels.setStepSequence", {"index": 0, "pattern": 2, "steps": [1, "false"]}),
    ("channels.clearStepSequence", {"index": 0, "pattern": True}),
    ("channels.setStepParam", {"index": 0, "step": 1, "param": "shift", "value": 25}),
])
def test_batch04_native_preflight_rejects_before_selection_or_write(monkeypatch, action, params):
    monkeypatch.setattr(bridge.channels, "channelCount", lambda _: 1)
    monkeypatch.setattr(bridge.patterns, "patternNumber", lambda: 1)
    monkeypatch.setattr(bridge.patterns, "getPatternLength", lambda _: 16)
    monkeypatch.setattr(bridge.general, "getRecPPQ", lambda: 96)
    select, grid, param = Mock(), Mock(), Mock()
    monkeypatch.setattr(bridge.patterns, "jumpToPattern", select)
    monkeypatch.setattr(bridge.channels, "setGridBit", grid)
    monkeypatch.setattr(bridge.channels, "setStepParameterByIndex", param, raising=False)
    result = bridge._action_response({"action": action, "params": params})
    assert result["ok"] is False and result["status"] == "rejected"
    select.assert_not_called()
    grid.assert_not_called()
    param.assert_not_called()


def test_batch04_native_grid_mismatch_is_unknown(monkeypatch):
    monkeypatch.setattr(bridge.channels, "channelCount", lambda _: 1)
    monkeypatch.setattr(bridge.patterns, "patternNumber", lambda: 1)
    monkeypatch.setattr(bridge.patterns, "getPatternLength", lambda _: 16)
    monkeypatch.setattr(bridge.channels, "getGridBit", lambda *args: 0)
    monkeypatch.setattr(bridge.channels, "setGridBit", Mock())
    result = bridge._execute("channels.setStepSequence", {"index": 0, "steps": [1, 0]})
    assert result["ok"] is False and result["status"] == "unknown"


def test_batch04_native_selection_rejects_converted_overflow(monkeypatch):
    setter = Mock()
    monkeypatch.setattr(bridge.arrangement, "selectionSet", setter, raising=False)
    monkeypatch.setattr(bridge.general, "getRecPPB", lambda: 384)
    result = bridge._action_response({"action": "arrangement.setSelection",
                                      "params": {"start_bar": 1, "end_bar": 2147483647}})
    assert result["ok"] is False and result["status"] == "rejected"
    setter.assert_not_called()


def test_batch04_native_grid_preserves_other_channels_and_patterns(monkeypatch):
    current = [1]
    grids = {(p, c): [0, 0, 1, 0] for p in (1, 2) for c in (0, 1)}
    before = {k: v[:] for k, v in grids.items()}
    monkeypatch.setattr(bridge.channels, "channelCount", lambda _: 2)
    monkeypatch.setattr(bridge.patterns, "patternNumber", lambda: current[0])
    monkeypatch.setattr(bridge.patterns, "getPatternLength", lambda _: 4)
    monkeypatch.setattr(bridge.patterns, "jumpToPattern", lambda p: current.__setitem__(0, p))
    monkeypatch.setattr(bridge.channels, "getGridBit", lambda i, s, g: grids[current[0], i][s])
    monkeypatch.setattr(bridge.channels, "setGridBit", lambda i, s, v, g: grids[current[0], i].__setitem__(s, v))
    result = bridge._execute("channels.setStepSequence", {"index": 1, "pattern": 2, "steps": [1, 1]})
    assert result["verified"] and result["steps"] == [1, 1, 1, 0]
    assert current == [1]
    assert all(grids[k] == v for k, v in before.items() if k != (2, 1))


def test_batch04_native_duplicate_channel_names_reject_guard(monkeypatch):
    monkeypatch.setattr(bridge.channels, "channelCount", lambda _: 2)
    monkeypatch.setattr(bridge.channels, "getChannelName", lambda *_: "duplicate")
    setter = Mock()
    monkeypatch.setattr(bridge.channels, "setTargetFxTrack", setter)
    result = bridge._action_response({"action": "channels.routeToMixer",
                                      "params": {"index": 0, "mixer_track": 1, "expected_name": "duplicate"}})
    assert result["ok"] is False and result["status"] == "rejected"
    setter.assert_not_called()


def test_batch04_mixer_link_requires_native_readback(monkeypatch):
    monkeypatch.setattr(bridge.channels, "channelCount", lambda global_index=False: 3 if global_index else 2)
    monkeypatch.setattr(bridge.channels, "getChannelIndex", lambda i: [1, 0][i])
    monkeypatch.setattr(bridge.channels, "getTargetFxTrack", lambda *_: 0)
    setter = Mock()
    monkeypatch.setattr(bridge.mixer, "linkChannelToTrack", setter, raising=False)
    assert bridge._action_response({"action": "mixer.linkChannelToTrack",
                                    "params": {"channel": True, "track": 1}})["status"] == "rejected"
    setter.assert_not_called()
    result = bridge._execute("mixer.linkChannelToTrack", {"channel": 1, "track": 1})
    assert result["ok"] is False and result["status"] == "unknown"
    setter.assert_called_once_with(0, 1, False)
    setter.reset_mock()
    result = bridge._action_response({"action": "mixer.linkChannelToTrack",
                                      "params": {"channel": 2, "track": 1}})
    assert result["status"] == "rejected"
    setter.assert_not_called()


def test_piano_roll_open_addresses_global_channel_event(monkeypatch):
    monkeypatch.setattr(bridge.channels, "channelCount", lambda _: 3)
    monkeypatch.setattr(bridge.patterns, "patternMax", lambda: 20)
    select = Mock()
    jump = Mock()
    rec = Mock(return_value=1048576)
    editor = Mock(return_value=1)
    monkeypatch.setattr(bridge.channels, "selectOneChannel", select)
    monkeypatch.setattr(bridge.patterns, "jumpToPattern", jump)
    monkeypatch.setattr(bridge.channels, "getRecEventId", rec)
    monkeypatch.setattr(bridge.ui, "openEventEditor", editor)
    monkeypatch.setattr(bridge.midi, "REC_Chan_PianoRoll", 16384, raising=False)
    monkeypatch.setattr(bridge.midi, "EE_PR", 1, raising=False)
    result = bridge._execute("ui.openPianoRoll", {"channel": 1, "pattern": 2})
    assert result["target_method"] == "event_editor"
    rec.assert_called_once_with(1, True)
    select.assert_called_once_with(1, True)
    jump.assert_called_once_with(2)
    editor.assert_called_once_with(1048576 + 16384, 1)


@pytest.mark.parametrize("params", [{"channel": True}, {"channel": 3}, {"channel": 1, "pattern": True}])
def test_piano_roll_open_refuses_invalid_target_before_selection(monkeypatch, params):
    monkeypatch.setattr(bridge.channels, "channelCount", lambda _: 3)
    select, jump, editor = Mock(), Mock(), Mock()
    monkeypatch.setattr(bridge.channels, "selectOneChannel", select)
    monkeypatch.setattr(bridge.patterns, "jumpToPattern", jump)
    monkeypatch.setattr(bridge.ui, "openEventEditor", editor)
    result = bridge._action_response({"action": "ui.openPianoRoll", "params": params})
    assert result["ok"] is False and result["status"] == "rejected"
    select.assert_not_called()
    jump.assert_not_called()
    editor.assert_not_called()


def test_piano_roll_open_rejects_while_popup_menu_open(monkeypatch):
    # b17 incident 2026-12-27: while FL cannot accept edits the receipt must
    # settle as a clean rejection, not a mid-dispatch unknown.
    monkeypatch.setattr(bridge.ui, "isInPopupMenu", lambda: 1, raising=False)
    select, jump, editor = Mock(), Mock(), Mock()
    monkeypatch.setattr(bridge.channels, "selectOneChannel", select)
    monkeypatch.setattr(bridge.patterns, "jumpToPattern", jump)
    monkeypatch.setattr(bridge.ui, "openEventEditor", editor)
    result = bridge._action_response({"action": "ui.openPianoRoll", "params": {"channel": 1}})
    assert result["ok"] is False and result["status"] == "rejected"
    assert "popup menu" in result["error"]
    select.assert_not_called()
    jump.assert_not_called()
    editor.assert_not_called()


def test_piano_roll_open_rejects_while_tool_dialog_focused(monkeypatch):
    monkeypatch.setattr(bridge.ui, "isInPopupMenu", lambda: 0, raising=False)
    monkeypatch.setattr(bridge.ui, "getFocusedFormCaption",
                        lambda: "Piano roll - limiter / transposer", raising=False)
    select, editor = Mock(), Mock()
    monkeypatch.setattr(bridge.channels, "selectOneChannel", select)
    monkeypatch.setattr(bridge.ui, "openEventEditor", editor)
    result = bridge._action_response({"action": "ui.openPianoRoll", "params": {"channel": 1}})
    assert result["ok"] is False and result["status"] == "rejected"
    assert "limiter / transposer" in result["error"]
    select.assert_not_called()
    editor.assert_not_called()


def test_piano_roll_open_accepts_plain_piano_roll_caption(monkeypatch):
    monkeypatch.setattr(bridge.ui, "isInPopupMenu", lambda: 0, raising=False)
    monkeypatch.setattr(bridge.ui, "getFocusedFormCaption",
                        lambda: "Piano roll", raising=False)
    monkeypatch.setattr(bridge.channels, "channelCount", lambda _: 3)
    monkeypatch.setattr(bridge.patterns, "patternMax", lambda: 20)
    editor = Mock(return_value=1)
    monkeypatch.setattr(bridge.channels, "getRecEventId", lambda ch, _g: 1048576)
    monkeypatch.setattr(bridge.channels, "selectOneChannel", Mock())
    monkeypatch.setattr(bridge.patterns, "jumpToPattern", Mock())
    monkeypatch.setattr(bridge.ui, "openEventEditor", editor)
    monkeypatch.setattr(bridge.midi, "REC_Chan_PianoRoll", 16384, raising=False)
    monkeypatch.setattr(bridge.midi, "EE_PR", 1, raising=False)
    result = bridge._execute("ui.openPianoRoll", {"channel": 1})
    assert result["ok"] is True and result["target_method"] == "event_editor"


@pytest.mark.parametrize("args,unavailable", [
    ({"metronome": True, "countdown": True}, "isPrecountEnabled"),
    ({"metronome": True, "loop_record": True}, "FPT_LoopRecord"),
    ({"metronome": True, "toggle_overdub": True}, "FPT_Overdub"),
    ({"metronome": True, "countdown": "false"}, None),
    ({"metronome": True, "toggle_overdub": 1}, None),
    ({"metronome": True, "unknown_option": True}, None),
])
def test_recording_options_reject_entire_request_before_any_toggle(monkeypatch, args, unavailable):
    monkeypatch.setattr(bridge.ui, "isMetronomeEnabled", lambda: False)
    monkeypatch.setattr(bridge.ui, "isPrecountEnabled", lambda: False)
    monkeypatch.setattr(bridge.ui, "isLoopRecEnabled", lambda: False)
    if unavailable:
        target = bridge.ui if unavailable.startswith("is") else bridge.midi
        monkeypatch.delattr(target, unavailable)
    toggle = Mock()
    monkeypatch.setattr(bridge.transport, "globalTransport", toggle)
    reply = bridge._action_response({"action": "transport.setRecordingOptions", "params": args})
    assert reply["ok"] is False and reply["status"] == "rejected"
    toggle.assert_not_called()


@pytest.mark.parametrize("invalid", [-1, 2, "0", 0.0])
def test_recording_options_unrecognized_getter_fails_before_dispatch(monkeypatch, invalid):
    monkeypatch.setattr(bridge.ui, "isMetronomeEnabled", lambda: False)
    monkeypatch.setattr(bridge.ui, "isPrecountEnabled", lambda: invalid)
    toggle = Mock()
    monkeypatch.setattr(bridge.transport, "globalTransport", toggle)
    reply = bridge._action_response({"action": "transport.setRecordingOptions",
                                     "params": {"metronome": True, "countdown": True}})
    assert reply["ok"] is False and reply["status"] == "rejected"
    toggle.assert_not_called()


def test_recording_options_native_exception_after_dispatch_remains_unknown(monkeypatch):
    monkeypatch.setattr(bridge.ui, "isMetronomeEnabled", lambda: False)
    monkeypatch.setattr(bridge.ui, "isPrecountEnabled", lambda: False)
    toggle = Mock(side_effect=[None, RuntimeError("native second toggle failed")])
    monkeypatch.setattr(bridge.transport, "globalTransport", toggle)
    reply = bridge._action_response({"action": "transport.setRecordingOptions",
                                     "params": {"metronome": True, "countdown": True}})
    assert reply["ok"] is False and reply["status"] == "unknown"
    assert toggle.call_count == 2


def test_jog_rejects_over_bound_steps_before_dispatch(monkeypatch):
    """Audit finding: transport.jog loops once per step inside FL's callback
    thread, so a plausible unit mistake (jog by ticks, or a runaway count)
    would freeze the DAW inside one callback. Anything beyond the ±512 bound
    must be refused before any native call."""
    gt = Mock()
    monkeypatch.setattr(bridge.transport, "globalTransport", gt)
    reply = bridge._action_response({"action": "transport.jog", "params": {"steps": 513}})
    assert reply["ok"] is False and reply["status"] == "rejected"
    gt.assert_not_called()
    reply = bridge._action_response({"action": "transport.jog", "params": {"steps": -10 ** 6}})
    assert reply["ok"] is False and reply["status"] == "rejected"
    gt.assert_not_called()


def test_jog_within_bound_dispatches_per_step(monkeypatch):
    gt = Mock()
    monkeypatch.setattr(bridge.transport, "globalTransport", gt)
    monkeypatch.setattr(bridge, "_fpt", lambda name: object() if name == "FPT_Jog" else None)
    result = bridge._execute("transport.jog", {"steps": 3})
    assert result.get("steps") == 3 and gt.call_count == 3


def test_patterns_delete_reports_success_without_blocking_receipt(monkeypatch):
    """Audit finding: the soft delete applies its rename (a real mutation),
    but returning ok=False made the client persist an 'unknown' receipt that
    blocked every later mutation until operator reconciliation."""
    rename = Mock()
    monkeypatch.setattr(bridge.patterns, "setPatternName", rename)
    monkeypatch.setattr(bridge, "_check_pattern_index", lambda index: index)
    reply = bridge._action_response({"action": "patterns.delete", "params": {"index": 2}})
    assert reply["ok"] is True and reply["result"]["ok"] is True
    assert reply["result"]["soft_deleted"] == 2
    rename.assert_called_once_with(2, "")


def test_solo_unsolo_restores_only_pre_solo_mutes(monkeypatch):
    """Audit finding: unsolo unmuted EVERY channel, destroying the user's mute
    state. Solo must snapshot the pre-solo mute flags and unsolo must restore
    exactly those channels."""
    state = {"muted": [False, True, True, False]}

    def solo(index, use_global=False):
        assert use_global is True
        state["muted"] = [i != index for i in range(4)]

    def is_solo(index, use_global=False):
        return not state["muted"][index] and state["muted"].count(False) == 1

    def mute(index, value, use_global=True):
        state["muted"][index] = bool(value)

    monkeypatch.setattr(bridge.channels, "channelCount", lambda filtered=True: 4)
    monkeypatch.setattr(bridge.channels, "isChannelSolo", is_solo)
    monkeypatch.setattr(bridge.channels, "isChannelMuted",
                        lambda index, use_global=False: state["muted"][index])
    monkeypatch.setattr(bridge.channels, "soloChannel", solo)
    monkeypatch.setattr(bridge.channels, "muteChannel", mute)
    assert bridge._execute("channels.solo", {"index": 0, "solo": True})["is_solo"]
    assert state["muted"] == [False, True, True, True]
    assert not bridge._execute("channels.solo", {"index": 0, "solo": False})["is_solo"]
    assert state["muted"] == [False, True, True, False], state


def test_reroll_loop_starter_bad_target_rejected_before_dispatch(monkeypatch):
    """Audit finding: a bad target raised a plain ValueError, which the client
    classifies as 'unknown' and wedges the mutation path; an argument-shape
    mistake must be a pre-dispatch rejection."""
    reroll = Mock()
    monkeypatch.setattr(bridge.channels, "rerollLoopStarterLoop", reroll, raising=False)
    reply = bridge._action_response({"action": "channels.rerollLoopStarter",
                                     "params": {"target": "everything"}})
    assert reply["ok"] is False and reply["status"] == "rejected"
    reroll.assert_not_called()


def test_add_marker_honors_beats_per_bar(monkeypatch):
    """Batch 07: the marker tick math hardcoded 4 quarter-notes per bar; under
    any other time signature the marker landed at the wrong tick. The handler
    must honor the project's actual quarters-per-bar, passed explicitly (the
    transport status readback is the source of truth)."""
    added = Mock()
    monkeypatch.setattr(bridge.general, "getRecPPQ", lambda: 96)
    monkeypatch.setattr(bridge.arrangement, "addAutoTimeMarker", added)
    result = bridge._execute("playlist.addMarker",
                             {"position_bars": 2, "name": "Bridge", "beats_per_bar": 3})
    assert result["ok"] is True
    added.assert_called_once_with(576, "Bridge")  # 2 bars * 96 PPQ * 3 quarters


def test_add_marker_rejects_invalid_beats_per_bar_and_position(monkeypatch):
    added = Mock()
    monkeypatch.setattr(bridge.general, "getRecPPQ", lambda: 96)
    monkeypatch.setattr(bridge.arrangement, "addAutoTimeMarker", added)
    for params in ({"position_bars": 2, "beats_per_bar": 0},
                   {"position_bars": 2, "beats_per_bar": 33},
                   {"position_bars": -1},
                   {"position_bars": float("nan")}):
        reply = bridge._action_response({"action": "playlist.addMarker", "params": params})
        assert reply["ok"] is False and reply["status"] == "rejected", params
    added.assert_not_called()


def test_add_marker_client_rejects_type_errors_before_dispatch(monkeypatch):
    """Raw/batch callers bypass the typed schema: string beats_per_bar and a
    negative/missing position are refused client-side before any dispatch."""
    from fl_studio_mcp.bridge_client import _mutation_input_error

    assert _mutation_input_error("playlist.addMarker", {"position_bars": 2, "beats_per_bar": "3"})
    assert _mutation_input_error("playlist.addMarker", {"position_bars": -1})
    assert _mutation_input_error("playlist.addMarker", {})
    assert _mutation_input_error("playlist.addMarker",
                                 {"position_bars": 2, "beats_per_bar": 3}) is None


def test_missed_solo_with_changed_mutes_is_uncertain(monkeypatch):
    muted = [False, False]
    monkeypatch.setattr(bridge, "_SOLO_MUTE_SNAPSHOT", {})
    monkeypatch.setattr(bridge.channels, "channelCount", lambda *a: 2)
    monkeypatch.setattr(bridge.channels, "isChannelMuted", lambda i, *a: muted[i])
    monkeypatch.setattr(bridge.channels, "isChannelSolo", lambda *a: 0)
    monkeypatch.setattr(bridge.channels, "soloChannel", lambda *a: muted.__setitem__(1, True))
    response = bridge._action_response({"action": "channels.solo", "params": {"index": 0, "solo": True}})
    assert muted == [False, True]
    assert response["status"] == "unknown"
    assert "rack state changed" in response["error"]


def test_describe_params_skips_unnamed_and_pages(monkeypatch):
    _fake_param(monkeypatch, lambda v: "50%")
    monkeypatch.setattr(bridge.plugins, "getParamCount", lambda *a: 6)
    monkeypatch.setattr(bridge.plugins, "getParamName",
                        lambda pid, *a: f"Param {pid}" if pid % 2 else "")
    r = bridge._HANDLERS["plugins.describeParams"]({"index": 0})
    assert r["count"] == 6 and r["unnamed_skipped"] == 3
    assert [p["idx"] for p in r["params"]] == [1, 3, 5]
    assert r["truncated"] is False
    r = bridge._HANDLERS["plugins.describeParams"]({"index": 0, "limit": 1, "offset": 1})
    assert [p["idx"] for p in r["params"]] == [1] and r["truncated"] is True


def test_probe_param_endpoints_reads_and_restores(monkeypatch):
    state = _fake_param(monkeypatch, lambda v: "%.0f Hz" % (20 + 1980 * v))
    monkeypatch.setattr(bridge.plugins, "getParamCount", lambda *a: 4)
    monkeypatch.setattr(bridge.plugins, "getParamName", lambda *a: "Frequency (kHz)")
    r = bridge._HANDLERS["plugins.probeParamEndpoints"]({"index": 0, "param": 2})
    assert [e["value"] for e in r["endpoints"]] == [0.0, 0.5, 1.0]
    assert r["endpoints"][0]["display"] == "20 Hz" and r["endpoints"][2]["display"] == "2000 Hz"
    assert r["endpoints"][0]["amount"] == 20 and r["endpoints"][0]["unit"] == "hz"
    assert r["restored"] is True and state["v"] == 0.5  # original normalized value


def test_probe_param_endpoints_range_check(monkeypatch):
    state = _fake_param(monkeypatch, lambda v: "Sine" if v < 0.5 else "Saw")
    monkeypatch.setattr(bridge.plugins, "getParamCount", lambda *a: 4)
    with pytest.raises(ValueError, match="out of range"):
        bridge._HANDLERS["plugins.probeParamEndpoints"]({"index": 0, "param": 9})
    assert state["v"] == 0.5


def test_preset_names_enumerates_and_reports_errors(monkeypatch):
    _fake_param(monkeypatch, lambda v: "50%")
    monkeypatch.setattr(bridge.plugins, "getPresetCount", lambda *a: 3)
    seen_flags = []

    def getName(idx, slot, flag, i, ug):
        seen_flags.append(flag)
        if i == 2:
            raise RuntimeError("nope")
        return ["Clean", "Crunch"][i]
    monkeypatch.setattr(bridge.plugins, "getName", getName)
    r = bridge._HANDLERS["plugins.presetNames"]({"index": 0})
    assert r["count"] == 3 and [n["name"] for n in r["names"]] == ["Clean", "Crunch"]
    assert r["errors"] == [{"index": 2, "error": "nope"}]
    assert seen_flags == [getattr(bridge.midi, "FPN_Preset", 6)] * 3  # the erroring call too


def test_step_preset_steps_without_in_callback_verification(monkeypatch):
    # FL applies preset changes AFTER the callback, so the handler must NOT
    # compare fingerprints here (a same-callback readback reads stale values
    # and honestly reports "unchanged"); the tool verifies from a fresh call.
    _fake_param(monkeypatch, lambda v: "50%")
    steps = []
    monkeypatch.setattr(bridge.plugins, "nextPreset", lambda *a: steps.append(("next", a)))
    monkeypatch.setattr(bridge.plugins, "prevPreset", lambda *a: steps.append(("prev", a)))
    r = bridge._HANDLERS["plugins.stepPreset"]({"index": 0, "direction": "next", "times": 2})
    assert r == {"ok": True, "direction": "next", "times": 2}
    assert len(steps) == 2
    r = bridge._HANDLERS["plugins.stepPreset"]({"index": 0, "direction": "prev"})
    assert r["direction"] == "prev" and len(steps) == 3
    with pytest.raises(ValueError, match="direction"):
        bridge._HANDLERS["plugins.stepPreset"]({"index": 0, "direction": "up"})
    with pytest.raises(ValueError, match="times"):
        bridge._HANDLERS["plugins.stepPreset"]({"index": 0, "direction": "next", "times": 0})


def test_param_fingerprint_reads_the_stubbed_param_count(monkeypatch):
    values = [0.1, 0.5, 0.9]
    _fake_param(monkeypatch, lambda v: "50%")
    monkeypatch.setattr(bridge.plugins, "getParamCount", lambda *a: 3)
    monkeypatch.setattr(bridge.plugins, "getParamValue", lambda i, *a: values[i])
    r = bridge._HANDLERS["plugins.paramFingerprint"]({"index": 0})
    assert r["count"] == 3 and r["values"] == [0.1, 0.5, 0.9]


def test_resolve_param_target_restores_original(monkeypatch):
    state = _fake_param(monkeypatch, lambda v: "%.0f Hz" % (20 + 1980 * v))
    monkeypatch.setattr(bridge.plugins, "getParamCount", lambda *a: 4)
    monkeypatch.setattr(bridge.plugins, "getParamName", lambda *a: "Frequency (Hz)")
    r = bridge._HANDLERS["plugins.resolveParamTarget"]({"index": 0, "param": 1, "target": "1000 Hz"})
    assert r["verified"] is True
    assert abs(r["value"] - ((1000 - 20) / 1980)) < 1e-3
    assert r["restored_to"] == 0.5 and state["v"] == 0.5  # original value restored
    with pytest.raises(ValueError, match="target must be a number"):
        bridge._HANDLERS["plugins.resolveParamTarget"]({"index": 0, "param": 1, "target": "louder"})
    assert state["v"] == 0.5


def test_param_fingerprint_caps_long_plugins_at_128_values(monkeypatch):
    # A 200-param VST stays bounded: values stop at _FINGERPRINT_CAP entries,
    # `count` reports the plugin's TRUE parameter count, and `capped` says so.
    _fake_param(monkeypatch, lambda v: "50%")
    monkeypatch.setattr(bridge.plugins, "getParamCount", lambda *a: 200)
    monkeypatch.setattr(bridge.plugins, "getParamValue", lambda i, *a: i / 200)
    r = bridge._HANDLERS["plugins.paramFingerprint"]({"index": 0})
    assert len(r["values"]) == bridge._FINGERPRINT_CAP == 128
    assert r["values"] == [round(i / 200, 4) for i in range(128)]
    assert r["count"] == 200
    assert r["capped"] is True


def test_resolve_param_target_reports_honest_failure_for_stepped_params(monkeypatch):
    # A display-only parameter shows the same text at both ends, so no
    # normalized position can hit the unit target: refuse with the stepped
    # hint instead of inventing a value, and restore the original last.
    state = _fake_param(monkeypatch, lambda v: "Off")
    monkeypatch.setattr(bridge.plugins, "getParamName", lambda *a: "Mode")
    writes = []

    def set_param(v, *rest):
        writes.append(v)
        state["v"] = v
    monkeypatch.setattr(bridge.plugins, "setParamValue", set_param)
    r = bridge._HANDLERS["plugins.resolveParamTarget"]({"index": 0, "param": 0, "target": "5"})
    assert r["ok"] is False
    assert "Stepped parameters cannot resolve" in r["hint"]
    assert "Off" in r["error"]  # the flat display is the refusal evidence
    assert writes[-1] == 0.5 and state["v"] == 0.5  # original getParamValue value


def test_probe_param_endpoints_reports_restored_false_when_restore_never_lands(monkeypatch):
    # `restored` compares the display read AFTER the finally-restore: when the
    # restore write never lands (mixer-slot lag, refused write), the flag must
    # say False instead of assuming the normalized restore worked. The stub
    # drops every write of the original value, so the knob stays at 1.0.
    state = _fake_param(monkeypatch, lambda v: "%.2f" % v)
    monkeypatch.setattr(bridge.plugins, "getParamCount", lambda *a: 4)
    monkeypatch.setattr(bridge.plugins, "getParamName", lambda *a: "Level")
    original = state["v"]
    monkeypatch.setattr(bridge.plugins, "setParamValue",
                        lambda v, *a: None if v == original else state.update(v=v))
    r = bridge._HANDLERS["plugins.probeParamEndpoints"](
        {"index": 0, "param": 2, "location": "channel"})
    assert r["restored"] is False
    assert r["original"] == 0.5 and r["original_display"] == "0.50"
    assert r["endpoints"][2]["display"] == "1.00"  # what the knob was left showing


def test_preset_names_resolves_mixer_location_target(monkeypatch):
    # location='mixer' targets (track, slot) with useGlobalIndex=False: the
    # handler must resolve the mixer path and enumerate that slot's presets.
    _fake_param(monkeypatch, lambda v: "50%")
    seen = []

    def isValid(idx, slot, ug):
        seen.append((idx, slot, ug))
        return (idx, slot, ug) == (1, 0, False)
    monkeypatch.setattr(bridge.plugins, "isValid", isValid)
    monkeypatch.setattr(bridge.plugins, "getPresetCount", lambda *a: 2)
    monkeypatch.setattr(bridge.plugins, "getName",
                        lambda idx, slot, flag, i, ug: ["Default", "Loud"][i])
    r = bridge._HANDLERS["plugins.presetNames"]({"index": 1, "slot": 0, "location": "mixer"})
    assert seen == [(1, 0, False)]  # the mixer path, not the channel rack
    assert r["count"] == 2 and [n["name"] for n in r["names"]] == ["Default", "Loud"]
    assert r["errors"] == [] and r["truncated"] is False


def test_preset_names_reports_structured_error_for_invalid_plugin_index(monkeypatch):
    monkeypatch.setattr(bridge.plugins, "isValid", lambda *a: False)
    r = bridge._HANDLERS["plugins.presetNames"]({"index": 9})
    assert r["ok"] is False
    assert r["error"] == "no plugin at channel 9"
    assert "channel_info" in r["hint"] and "plugin_list_mixer_track" in r["hint"]


def test_probe_param_endpoints_survives_raising_restore(monkeypatch):
    # Round-2 audit P3: a restore write that RAISES inside the finally must
    # not propagate out of the handler (masking the result and wedging a
    # blocking unknown receipt) nor silently claim success - the handler
    # returns the probe with an honest restored=False and a fix-it note.
    state = _fake_param(monkeypatch, lambda v: "%.2f" % v)
    monkeypatch.setattr(bridge.plugins, "getParamCount", lambda *a: 4)
    monkeypatch.setattr(bridge.plugins, "getParamName", lambda *a: "Level")
    writes = []

    def set_param(v, *a):
        writes.append(v)
        if len(writes) > 3:  # endpoints first; the restore write is the 4th
            raise RuntimeError("unsafe at current time")
        state["v"] = v
    monkeypatch.setattr(bridge.plugins, "setParamValue", set_param)
    r = bridge._HANDLERS["plugins.probeParamEndpoints"](
        {"index": 0, "param": 2, "location": "channel"})
    assert [e["value"] for e in r["endpoints"]] == [0.0, 0.5, 1.0]
    assert r["restored"] is False
    assert "RESTORE DISPATCH FAILED" in r["restore_note"]


def test_browser_and_picker_reject_while_busy_ui(monkeypatch):
    # b18 audit: the picker/browser handlers are window-navigation writes too;
    # while FL cannot accept edits they must reject cleanly before any native
    # call instead of risking a blocking unknown receipt.
    monkeypatch.setattr(bridge.ui, "isInPopupMenu", lambda: 1, raising=False)
    navigate, preview, show = Mock(), Mock(), Mock()
    monkeypatch.setattr(bridge.ui, "navigateBrowser", navigate, raising=False)
    monkeypatch.setattr(bridge.ui, "previewBrowserMenuItem", preview, raising=False)
    monkeypatch.setattr(bridge.ui, "showPicker", show, raising=False)
    for action, params in (("ui.browserNavigate", {"direction": 1}),
                           ("ui.browserSelect", {"action": "preview"}),
                           ("ui.showPicker", {"mode": "plugin"})):
        result = bridge._action_response({"action": action, "params": params})
        assert result["ok"] is False and result["status"] == "rejected", action
        assert "popup menu" in result["error"]
    navigate.assert_not_called()
    preview.assert_not_called()
    show.assert_not_called()


def test_browser_bad_arguments_reject_without_blocking(monkeypatch):
    # A malformed caller argument must finalize as a non-blocking rejection,
    # never a blocking unknown receipt (round-3 audit invariant, b18 fix).
    monkeypatch.setattr(bridge.ui, "isInPopupMenu", lambda: 0, raising=False)
    preview, navigate = Mock(), Mock()
    monkeypatch.setattr(bridge.ui, "previewBrowserMenuItem", preview, raising=False)
    monkeypatch.setattr(bridge.ui, "navigateBrowser", navigate, raising=False)
    result = bridge._action_response(
        {"action": "ui.browserSelect", "params": {"action": "explode"}})
    assert result["ok"] is False and result["status"] == "rejected"
    assert "action must be one of" in result["error"]
    preview.assert_not_called()
    result = bridge._action_response(
        {"action": "ui.browserNavigate", "params": {"direction": "next"}})
    assert result["ok"] is False and result["status"] == "rejected"
    navigate.assert_not_called()


# --- mixer.peaks torn-read guard --------------------------------------------------


def _peaks_result(monkeypatch, reads):
    """Serve getTrackPeaks(PEAK_L, PEAK_R) pairs from `reads`, sleep disabled."""
    calls = Mock(side_effect=reads)
    monkeypatch.setattr(bridge.mixer, "getTrackPeaks", calls)
    monkeypatch.setattr(bridge.time, "sleep", lambda _s: None)
    return bridge._execute("mixer.peaks", {"track": 0})


def test_peaks_torn_over_unity_read_is_replaced_by_the_reread(monkeypatch):
    # Live defect (b21): a torn float read returned master 4.2184 (+12.5 dB) once
    # while every real read was <= -3 dB. The guard re-reads after 30 ms; the
    # re-read value replaces the garbage and no suspect flag is raised.
    result = _peaks_result(monkeypatch, [4.2184, 0.30, 0.52, 0.55])
    entry = result["tracks"][0]
    assert entry["left"] == 0.52 and entry["right"] == 0.55
    assert "suspect" not in entry


def test_peaks_persistent_over_unity_read_is_flagged_suspect(monkeypatch):
    # A real over-unity meter state (pre-FX tap, bypassed limiter) holds above
    # 1.0 across the 30 ms re-read and must surface flagged, not silently.
    result = _peaks_result(monkeypatch, [1.5, 0.30, 1.40, 1.60])
    entry = result["tracks"][0]
    assert entry["left"] == 1.40 and entry["right"] == 1.60
    assert entry["suspect"] is True


def test_snapshot_torn_over_unity_read_is_replaced(monkeypatch):
    # The snapshot path duplicates the peaks guard: a transient over-unity
    # read is replaced by the 30 ms re-read (sleep disabled), no suspect key.
    reads = iter([4.2184, 0.30, 0.52, 0.55])
    monkeypatch.setattr(bridge.mixer, "getTrackPeaks",
                        lambda tr, mode: next(reads) if tr == 0 else 0.0)
    monkeypatch.setattr(bridge.time, "sleep", lambda _s: None)
    result = bridge._execute("mixer.snapshot", {})
    master = next(t for t in result["tracks"] if t["index"] == 0)
    assert master["peak"] == 0.55
    assert "peak_suspect" not in master


def test_snapshot_persistent_over_unity_read_is_flagged(monkeypatch):
    reads = iter([1.5, 0.30, 1.40, 1.60])
    monkeypatch.setattr(bridge.mixer, "getTrackPeaks",
                        lambda tr, mode: next(reads) if tr == 0 else 0.0)
    monkeypatch.setattr(bridge.time, "sleep", lambda _s: None)
    result = bridge._execute("mixer.snapshot", {})
    master = next(t for t in result["tracks"] if t["index"] == 0)
    assert master["peak"] == 1.60 and master["peak_suspect"] is True


def test_peaks_multitrack_hot_reads_settle_once_per_call(monkeypatch):
    # The all-tracks path is what every real watch hits: two hot tracks must
    # cost ONE settle sleep total, the cooled hot track loses its value
    # without a suspect flag, the persistent one keeps suspect, and silent
    # tracks stay filtered.
    reads = {
        (0, 0): [0.2, 0.2], (0, 1): [0.2, 0.2],
        (1, 0): [1.4, 0.5], (1, 1): [0.3, 0.4],
        (2, 0): [0.0, 0.0], (2, 1): [0.0, 0.0],
        (3, 0): [1.5, 1.6], (3, 1): [1.2, 1.3],
    }

    def fake(tr, mode):
        seq = reads[(tr, mode)]
        return seq.pop(0)

    monkeypatch.setattr(bridge.mixer, "getTrackPeaks", fake)
    monkeypatch.setattr(bridge.mixer, "trackCount", lambda: 5)
    sleeps = []
    monkeypatch.setattr(bridge.time, "sleep", lambda _s: sleeps.append(1))
    result = bridge._execute("mixer.peaks", {})
    assert len(sleeps) == 1  # once per CALL, not per hot track
    by_track = {t["track"]: t for t in result["tracks"]}
    assert by_track[1]["left"] == 0.5 and "suspect" not in by_track[1]
    assert by_track[3]["suspect"] is True
    assert 2 not in by_track  # silent track filtered


def test_peaks_clean_reads_take_no_settle_sleep(monkeypatch):
    monkeypatch.setattr(bridge.mixer, "getTrackPeaks", lambda tr, mode: 0.5)
    sleeps = []
    monkeypatch.setattr(bridge.time, "sleep", lambda _s: sleeps.append(1))
    bridge._execute("mixer.peaks", {"track": 0})
    assert sleeps == []


def test_playlist_place_pattern_is_a_non_blocking_limitation_notice(monkeypatch):
    # The stub must stay a zero-action refusal naming the qualified
    # alternative - never a dispatched receipt, never a native call.
    touched = Mock()
    monkeypatch.setattr(bridge.mixer, "setVolume", touched, raising=False)
    monkeypatch.setattr(bridge.ui, "showPicker", touched, raising=False)
    result = bridge._execute("playlist.placePattern", {"track": 1, "pattern": 1, "position_bars": 1})
    assert result["ok"] is False and result.get("unchanged") is True
    assert "project_flp_arrange" in result["error"]
    touched.assert_not_called()


def test_peaks_normal_reads_skip_the_reread(monkeypatch):
    result = _peaks_result(monkeypatch, [0.62, 0.61])
    entry = result["tracks"][0]
    assert entry["left"] == 0.62 and entry["right"] == 0.61
    assert "suspect" not in entry
