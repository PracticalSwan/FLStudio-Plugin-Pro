from __future__ import annotations

import os

from fl_studio_mcp.protocol import RPCError


class AuditionGuardStub:
    """Fakes that reach _watch_peaks share this no-op audition guard."""

    def audition_guard(self):
        from contextlib import nullcontext

        return nullcontext()

import pytest

from fl_studio_mcp import fx_chains, mix_doctor
from fl_studio_mcp.tools import mixer as mixer_tools


def _track(index, name, **kw):
    t = {"index": index, "name": name, "volume_db": 0.0, "is_muted": False, "is_solo": False,
         "peak": 0.0, "sends": [0] if index else None, "slots": [], "slots_enabled": True}
    t.update(kw)
    return t


def _snapshot(*tracks, channels=(), playing=False):
    return {"tracks": list(tracks), "channels": list(channels), "playing": playing, "routing_known": True}


def _problems(result):
    return [f["problem"] for f in result["findings"]]


def test_clean_mix_has_no_findings():
    snap = _snapshot(_track(0, "Master"), _track(1, "Kick"),
                     channels=[{"index": 0, "name": "Kick", "fx_track": 1, "muted": False}])
    result = mix_doctor.diagnose(snap, {0: 0.5, 1: 0.4})
    assert result["findings"] == []
    assert result["measured"] == "held peaks over playback"
    assert [lv["track"] for lv in result["levels"]] == [0, 1]


def test_clipping_master_points_at_the_loudest_source():
    snap = _snapshot(_track(0, "Master"), _track(1, "Kick", volume_db=-2.0), _track(2, "Bass"),
                     channels=[{"index": 0, "name": "Kick", "fx_track": 1},
                               {"index": 1, "name": "Bass", "fx_track": 2}])
    result = mix_doctor.diagnose(snap, {0: 1.41, 1: 1.2, 2: 0.3})
    first = result["findings"][0]
    assert first["severity"] == "high" and first["problem"] == "Master clips"
    assert first["tool"] == "mixer_set_volume_db" and first["args"]["track"] == 1
    assert first["args"]["db"] < -2.0
    # FL inserts cannot clip: the over-unity insert note is low severity now.
    assert "Insert 1 (Kick) peaks over 0 dBFS" in _problems(result)
    assert result["summary"]["high"] == 1
    levels = {lv["track"]: lv for lv in result["levels"]}
    assert levels[0]["over_0dbfs"] is True and levels[0]["clipping"] is True
    assert levels[1]["over_0dbfs"] is True and levels[1]["clipping"] is False
    assert levels[2]["over_0dbfs"] is False and levels[2]["clipping"] is False


def test_little_headroom_is_medium():
    result = mix_doctor.diagnose(_snapshot(_track(0, "Master")), {0: 0.95})
    assert [(f["severity"], f["problem"]) for f in result["findings"]] == [
        ("medium", "Little headroom on Master")]


def test_routing_solo_bypass_mute_and_faders():
    snap = _snapshot(
        _track(0, "Master"),
        _track(1, "Lead", sends=[]),
        _track(2, "Pad", is_solo=True),
        _track(3, "Vox", slots=[{"slot": 0, "name": "Fruity Limiter", "enabled": False}]),
        _track(4, "FX", slots=[{"slot": 0, "name": "Reeverb", "enabled": True}], slots_enabled=False),
        _track(5, "Hat", is_muted=True),
        _track(6, "Sub", volume_db=6.0),
        channels=[{"index": 0, "name": "Lead", "fx_track": 1}, {"index": 1, "name": "Hat", "fx_track": 5},
                  {"index": 2, "name": "Clap", "fx_track": 0}])
    result = mix_doctor.diagnose(snap)
    problems = _problems(result)
    assert "Insert 1 (Lead) goes nowhere" in problems
    assert "Insert 2 (Pad) is soloed" in problems
    assert "Fruity Limiter on Insert 3 (Vox) is bypassed" in problems
    assert "Effects of Insert 4 (FX) are switched off" in problems
    assert "Insert 5 (Hat) is muted" in problems
    assert "Fader of Insert 6 (Sub) is pushed up" in problems
    assert "Channels play straight into Master" in problems
    # Not playing and nothing held: no level findings, and severities come sorted.
    assert result["measured"] == "no levels: FL wasn't playing"
    order = [mix_doctor.SEVERITY_ORDER[f["severity"]] for f in result["findings"]]
    assert order == sorted(order)
    nowhere = next(f for f in result["findings"] if f["problem"].endswith("goes nowhere"))
    assert nowhere["args"] == {"src_track": 1, "dst_track": 0, "enabled": True}


def test_silent_fed_track_is_reported_only_when_heard():
    snap = _snapshot(_track(0, "Master"), _track(1, "Kick"),
                     channels=[{"index": 0, "name": "Kick", "fx_track": 1}])
    assert mix_doctor.diagnose(snap)["findings"] == []
    assert _problems(mix_doctor.diagnose(snap, {0: 0.2})) == ["No signal on Insert 1 (Kick)"]


def test_default_track_names_are_not_repeated():
    snap = _snapshot(_track(0, "Master"), _track(2, "Insert 2", sends=[]),
                     channels=[{"index": 0, "name": "Kick", "fx_track": 2}])
    assert _problems(mix_doctor.diagnose(snap)) == ["Insert 2 goes nowhere"]


def test_to_db():
    assert mix_doctor.to_db(1.0) == 0.0
    assert mix_doctor.to_db(0.5) == -6.0
    assert mix_doctor.to_db(0) is None and mix_doctor.to_db(None) is None


def _band(index, hz, db):
    return {"band": index, "freq_hz": hz, "gain_db": db}


def _slot(index, name, enabled=True):
    return {"slot": index, "name": name, "enabled": enabled}


def test_overlapping_sub_and_mud_boosts_report_both_tracks_and_actions():
    snap = _snapshot(_track(0, "Master", eq=[_band(0, 60, 6)]),
                     _track(1, "Kick", eq=[_band(0, 63, 3), _band(1, 180, 2)]),
                     _track(2, "Bass", eq=[_band(0, 120, 2), _band(1, 450, 3)]),
                     _track(3, "Muted bass", is_muted=True, eq=[_band(0, 100, 8)]),
                     _track(4, "Quiet bass", eq=[_band(0, 60, 1.99)]))
    findings = mix_doctor.diagnose(snap)["findings"]
    boosts = [f for f in findings if f["problem"].startswith("Overlapping EQ")]
    assert [f["severity"] for f in boosts] == ["medium", "medium"]
    assert all("Kick" in f["evidence"] and "(Bass)" in f["evidence"] for f in boosts)
    assert all("Master" not in f["evidence"] and "Muted bass" not in f["evidence"] for f in boosts)
    assert boosts[0]["tool"] == "mixer_set_eq_band"
    assert boosts[1]["args"] == {"track": 2, "intent": "de_mud", "freq_hz": 450}


def test_low_end_cleanup_requires_named_source_flat_low_band_and_no_eq_plugin():
    flat = [_band(0, 90, 0)]
    snap = _snapshot(_track(1, "LeadVox 1", eq=flat), _track(2, "Kick Lead", eq=flat),
                     _track(3, "Lead 808", eq=flat), _track(4, "Pads", eq=[_band(0, 90, -0.6)]),
                     _track(5, "HiHat", eq=flat, slots=[_slot(0, "FabFilter Pro-Q 3")]),
                     _track(6, "Guitar"), _track(7, "Vocal Bus", eq=flat), _track(8, "Leadership", eq=flat),
                     _track(9, "Cymbal 2", eq=flat))
    findings = [f for f in mix_doctor.diagnose(snap)["findings"] if f["problem"].startswith("Low-end cleanup")]
    assert [f["track"] for f in findings] == [1, 9]
    assert all(f["severity"] == "low" and f["tool"] == "mixer_apply_intent" for f in findings)
    assert findings[0]["args"] == {"track": 1, "intent": "high_pass"}


def test_chain_order_detects_enabled_processing_ignores_meters_and_bypassed_chains():
    snap = _snapshot(_track(0, "Master", slots=[
        _slot(4, "Fruity Parametric EQ 2"), _slot(1, "Fruity Limiter"),
        _slot(2, "EQ Analyzer"), _slot(3, "Compressor", False)]),
        _track(1, "Vox", slots=[_slot(4, "Fruity Blood Overdrive"), _slot(0, "Fruity Reeverb 2")]),
        _track(2, "Kick", slots=[_slot(0, "Delay"), _slot(1, "Compressor")], slots_enabled=False),
        _track(3, "Clap", slots=[_slot(0, "Compressor"), _slot(1, "Delay")]),
        _track(4, "Pad", slots=[_slot(0, "Delay", False), _slot(1, "Compressor")]))
    findings = mix_doctor.diagnose(snap)["findings"]
    order = [f for f in findings if f["problem"].startswith(("Processing after", "Time effects before"))]
    assert [(f["severity"], f["track"]) for f in order] == [("medium", 0), ("low", 1)]
    assert "slot 4 (Fruity Parametric EQ 2)" in order[0]["evidence"]


def test_master_club_chain_flags_processing_only_after_final_limiter():
    slots = [_slot(i, step["plugin"]) for i, step in enumerate(fx_chains.CHAINS["master_club"][1])]
    master = _track(0, "Master", slots=slots)
    assert mix_doctor.diagnose(_snapshot(master))["findings"] == []
    slots.append(_slot(3, fx_chains.EQ))
    findings = mix_doctor.diagnose(_snapshot(master))["findings"]
    assert [f["problem"] for f in findings] == ["Processing after the Master limiter"]
    assert "Slot 2 (Fruity Limiter)" in findings[0]["evidence"]


def test_lean_mix_diagnosis_identifies_unavailable_tools(monkeypatch):
    from anyio import run
    from mcp.client import Client

    from fl_studio_mcp.server import build_app

    monkeypatch.setenv("FLMCP_TOOLSETS", "lean")
    monkeypatch.delenv("FLMCP_DISABLE_TOOLS", raising=False)
    snapshot = _snapshot(
        _track(0, "Master", peak=1.2),
        _track(1, "Kick", peak=1.1, eq=[_band(0, 90, 3)]),
        _track(2, "Snare", eq=[_band(0, 90, 3)]),
        _track(3, "Hat"),
        _track(4, "Lead Vox", eq=[_band(0, 90, 0)]),
        playing=True,
    )

    class ClientStub:
        def call(self, action):
            assert action == "mixer.snapshot"
            return snapshot

    monkeypatch.setattr(mixer_tools, "get_client", ClientStub)

    async def exercise():
        async with Client(build_app()) as mcp:
            out = await mcp.call_tool("mixer_diagnose", {})
            assert not out.is_error
            suggested = {f.get("tool"): f for f in out.structured_content["findings"]}
            for name in ("mixer_apply_intent", "mixer_set_eq_band", "mixer_organize"):
                assert suggested[name]["available"] is False
                assert suggested[name]["requires_toolset"] == "mixer"
                assert "Enable the mixer toolset" in suggested[name]["fix"]
            assert suggested["mixer_set_volume_db"].get("available", True)

    run(exercise)


def test_bus_opportunity_requires_three_stems_with_direct_master_routes():
    drums = [_track(1, "Kick 1"), _track(2, "Snare 1"), _track(3, "Hat 1")]
    vocals = [_track(4, "Vox Lead"), _track(5, "Vocal Double"), _track(6, "Vocal Harmony")]
    snap = _snapshot(*drums, *vocals)
    findings = [f for f in mix_doctor.diagnose(snap)["findings"] if f["problem"].startswith("Ungrouped")]
    assert [f["problem"] for f in findings] == ["Ungrouped drums bus opportunity", "Ungrouped vocals bus opportunity"]
    assert all(f["args"] == {"create_buses": True, "dry_run": True} for f in findings)
    drums[2]["sends"] = [7]
    vocals[2]["sends"] = None
    mixed = _snapshot(*drums, *vocals, _track(7, "Drum Bus"))
    assert not any(p.startswith("Ungrouped") for p in _problems(mix_doctor.diagnose(mixed)))


class PeakClient(AuditionGuardStub):
    def __init__(self, playing=False):
        self.playing = playing
        self.calls = []
        self.n = 0

    def call(self, action, **params):
        self.calls.append(action)
        if action == "transport.status":
            return {"is_playing": self.playing}
        if action == "mixer.peaks":
            self.n += 1
            return {"tracks": [{"track": 0, "name": "Master", "left": 0.1 * self.n, "right": 0.05},
                               {"track": 2, "name": "Bass", "left": 0.2, "right": 0.3}]}
        return {}


def test_watch_peaks_holds_the_max_and_stops_what_it_started(monkeypatch):
    client = PeakClient()
    monkeypatch.setattr(mixer_tools, "get_client", lambda: client)
    monkeypatch.setattr(mixer_tools, "METER_SETTLE", 0.0)
    monkeypatch.setattr(mixer_tools, "PEAK_SAMPLE_INTERVAL", 0.0)
    clock = iter([0.0] + [0.1 * i for i in range(1, 1000)])
    monkeypatch.setattr(mixer_tools.time, "monotonic", lambda: next(clock))
    monkeypatch.setattr(mixer_tools.time, "sleep", lambda s: None)
    held, names, samples, started, interrupted, suspect = mixer_tools._watch_peaks(1.0, True)
    assert started is True and samples > 0
    assert interrupted is True  # the fake never reports playing after the start
    assert client.calls[:2] == ["transport.status", "transport.start"]
    assert client.calls[-1] == "transport.stop"
    assert held[2] == 0.3 and abs(held[0] - 0.1 * client.n) < 1e-9
    assert names == {0: "Master", 2: "Bass"}


def test_watch_peaks_leaves_running_playback_alone(monkeypatch):
    client = PeakClient(playing=True)
    monkeypatch.setattr(mixer_tools, "get_client", lambda: client)
    monkeypatch.setattr(mixer_tools, "PEAK_SAMPLE_INTERVAL", 0.0)
    clock = iter([0.0] + [0.5 * i for i in range(1, 100)])
    monkeypatch.setattr(mixer_tools.time, "monotonic", lambda: next(clock))
    monkeypatch.setattr(mixer_tools.time, "sleep", lambda s: None)
    _held, _names, _samples, started, interrupted, _suspect = mixer_tools._watch_peaks(1.0, True)
    assert interrupted is False
    assert started is False
    assert "transport.start" not in client.calls and "transport.stop" not in client.calls


class SuspectPeakClient(AuditionGuardStub):
    """Serves a device `suspect` over-unity flag for the Master track."""

    def __init__(self):
        self.calls = []
        self.n = 0

    def call(self, action, **params):
        self.calls.append(action)
        if action == "transport.status":
            return {"is_playing": False}
        if action == "transport.start":
            return {"ok": True}
        if action == "transport.stop":
            return {"ok": True}
        if action == "mixer.peaks":
            self.n += 1
            return {"tracks": [{"track": 0, "name": "Master", "left": 1.4, "right": 0.05,
                                "suspect": True},
                               {"track": 2, "name": "Bass", "left": 0.2, "right": 0.3}]}
        return {}


def test_watch_peaks_latches_device_suspect_flag(monkeypatch):
    client = SuspectPeakClient()
    monkeypatch.setattr(mixer_tools, "get_client", lambda: client)
    monkeypatch.setattr(mixer_tools, "METER_SETTLE", 0.0)
    monkeypatch.setattr(mixer_tools, "PEAK_SAMPLE_INTERVAL", 0.0)
    clock = iter([0.0] + [0.1 * i for i in range(1, 1000)])
    monkeypatch.setattr(mixer_tools.time, "monotonic", lambda: next(clock))
    monkeypatch.setattr(mixer_tools.time, "sleep", lambda s: None)
    _held, _names, _samples, _started, _interrupted, suspect = mixer_tools._watch_peaks(1.0, True)
    assert suspect == {0: True}  # latched from the device flag, absent for Bass


def test_peak_watch_reports_suspect_meter_state(monkeypatch):
    client = SuspectPeakClient()
    monkeypatch.setattr(mixer_tools, "get_client", lambda: client)
    monkeypatch.setattr(mixer_tools, "METER_SETTLE", 0.0)
    monkeypatch.setattr(mixer_tools, "PEAK_SAMPLE_INTERVAL", 0.0)
    clock = iter([0.0] + [0.1 * i for i in range(1, 1000)])
    monkeypatch.setattr(mixer_tools.time, "monotonic", lambda: next(clock))
    monkeypatch.setattr(mixer_tools.time, "sleep", lambda s: None)
    result = _tool("mixer_peak_watch")(seconds=1.0)
    master = next(t for t in result["tracks"] if t["track"] == 0)
    assert master["suspect"] is True and master["clipping"] is True
    bass = next(t for t in result["tracks"] if t["track"] == 2)
    assert "suspect" not in bass
    assert "meter_note" in result


class SilentPlaybackClient(AuditionGuardStub):
    """The exact v5.3 live condition: the transport plays but FL's audio output
    device is dead, so every meter reads 0.0 and the device-level silent filter
    drops every row — mixer.peaks returns `tracks: []` for the whole window.
    Transport is a state machine like the real device: start latches playing,
    stop clears it."""

    def __init__(self):
        self.calls = []
        self.playing = False
        self.selection_active = False

    def call(self, action, **params):
        self.calls.append(action)
        if action == "transport.status":
            return {"is_playing": self.playing, "is_recording": False, "loop_mode": "song",
                    "position_ticks": 0}
        if action == "transport.start":
            self.playing = True
            return {"ok": True}
        if action == "transport.stop":
            self.playing = False
            return {"ok": True}
        if action in ("transport.setPosition", "arrangement.setSelection"):
            if action == "arrangement.setSelection":
                self.selection_active = True
            return {"ok": True, "active": self.selection_active}
        if action == "arrangement.selectionStatus":
            return {"can_set": True, "active": self.selection_active, "start_tick": 0,
                    "end_tick": 1, "ticks_per_bar": 384}
        if action == "mixer.peaks":
            return {"tracks": []}
        return {}


def test_peak_watch_names_silent_playback_instead_of_a_bare_empty_result(monkeypatch):
    """v5.3 regression: `tracks: []` with hundreds of samples read as a
    successful-but-silent measurement; an all-dead window must carry an
    explicit meter_note instead (a dead audio device is not a mix verdict)."""
    client = SilentPlaybackClient()
    monkeypatch.setattr(mixer_tools, "get_client", lambda: client)
    monkeypatch.setattr(mixer_tools, "METER_SETTLE", 0.0)
    monkeypatch.setattr(mixer_tools, "PEAK_SAMPLE_INTERVAL", 0.0)
    clock = iter([0.0] + [0.1 * i for i in range(1, 1000)])
    monkeypatch.setattr(mixer_tools.time, "monotonic", lambda: next(clock))
    monkeypatch.setattr(mixer_tools.time, "sleep", lambda s: None)
    result = _tool("mixer_peak_watch")(seconds=1.0, start_bar=33, end_bar=49)
    assert result["tracks"] == []
    assert result["samples"] > 0
    assert result["transport_interrupted"] is False
    assert "meter_note" in result
    assert "heard no audio" in result["meter_note"]
    assert "gain decision" in result["meter_note"]


class HotInsertClient(AuditionGuardStub):
    """Serves Kick (track 1) holding above 0 dBFS - normal pre-sum level."""

    def __init__(self):
        self.calls = []
        self.n = 0

    def call(self, action, **params):
        self.calls.append(action)
        if action == "transport.status":
            return {"is_playing": False}
        if action in ("transport.start", "transport.stop"):
            return {"ok": True}
        if action == "mixer.peaks":
            self.n += 1
            return {"tracks": [{"track": 0, "name": "Master", "left": 0.6, "right": 0.6},
                               {"track": 1, "name": "Kick", "left": 1.2, "right": 1.1}]}
        return {}


def test_peak_watch_inserts_never_report_clipping(monkeypatch):
    # FL's manual: inserts cannot clip. An insert holding over 0 dBFS is
    # over_0dbfs with clipping False; only the Master carries clipping.
    client = HotInsertClient()
    monkeypatch.setattr(mixer_tools, "get_client", lambda: client)
    monkeypatch.setattr(mixer_tools, "METER_SETTLE", 0.0)
    monkeypatch.setattr(mixer_tools, "PEAK_SAMPLE_INTERVAL", 0.0)
    clock = iter([0.0] + [0.1 * i for i in range(1, 1000)])
    monkeypatch.setattr(mixer_tools.time, "monotonic", lambda: next(clock))
    monkeypatch.setattr(mixer_tools.time, "sleep", lambda s: None)
    result = _tool("mixer_peak_watch")(seconds=1.0)
    kick = next(t for t in result["tracks"] if t["track"] == 1)
    assert kick["over_0dbfs"] is True and kick["clipping"] is False
    assert "suspect" not in kick  # device served no suspect flag
    master = next(t for t in result["tracks"] if t["track"] == 0)
    assert master["over_0dbfs"] is False and master["clipping"] is False


class LoadClient(AuditionGuardStub):
    def __init__(self):
        self.calls = []

    def call(self, action, **params):
        self.calls.append((action, params))
        if action == "mixer.loadEffect" and len(self.calls) == 1:
            return {"ok": False, "track": params["track"], "other_drive": True,
                    "data_system": self.data_system, "error": "another drive"}
        if action == "mixer.loadEffect":
            return {"ok": True, "track": params["track"], "loaded": [{"slot": 0, "name": "Fruity Limiter"}]}
        if action == "mixer.setVolumeDb":
            return {"track": params["track"], "volume": 0.6, "expected_db": -5.95, "clamped": False}
        if action == "mixer.trackInfo":
            return {"index": params["track"], "volume": 0.6, "volume_db": -5.951}
        return {}


def _tool(name):
    from test_fl_windows import Registrar

    registrar = Registrar()
    mixer_tools.register(registrar)
    return registrar.tools[name]


class LoadMixClient(LoadClient):
    """loadEffect succeeds on the first call; records the follow-up slot state."""

    def call(self, action, **params):
        self.calls.append((action, params))
        if action == "mixer.loadEffect":
            return {"ok": True, "track": params["track"],
                    "loaded": [{"slot": 1, "name": "Fruity Limiter"}]}
        if action == "mixer.setSlot":
            self.setslot = dict(params)
            return {"track": params["track"], "slot": params["slot"]}
        return {}


def test_load_effect_enables_the_slot_and_restores_full_wet_mix(monkeypatch):
    """Live-proven 2027-01-01: FL's launcher leaves a script-loaded slot at mix
    0.01 (1% wet - inaudible); a human load starts it at 100%. The tool must
    normalize the new slot to enabled + full wet itself."""
    from fl_studio_mcp import plugin_database

    monkeypatch.setattr(plugin_database, "resolve",
                        lambda name, kind: plugin_database.PluginEntry(
                            "Fruity Limiter", "effect", "Dynamics", "C:/db/Fruity Limiter.fst"))
    client = LoadMixClient()
    monkeypatch.setattr(mixer_tools, "get_client", lambda: client)
    result = _tool("mixer_load_effect")(track=0, plugin="fruity limiter")
    assert result["ok"] is True
    assert client.setslot == {"track": 0, "slot": 1, "enabled": True, "mix": 1.0}
    assert result["slot_mix_normalized"] == [{"slot": 1, "enabled": True, "mix": 1.0, "ok": True}]


def test_load_effect_stages_a_preset_from_another_drive(monkeypatch, tmp_path):
    import tempfile
    from pathlib import Path

    from fl_studio_mcp import plugin_database

    preset = tmp_path / "Fruity Limiter.fst"
    preset.write_bytes(b"fst")
    monkeypatch.setattr(plugin_database, "resolve",
                        lambda name, kind: plugin_database.PluginEntry("Fruity Limiter", "effect", "Dynamics", preset))
    monkeypatch.setattr(plugin_database, "_factory_plugin_db_dirs", lambda: [])
    staging = tmp_path / "temp"
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(staging))
    data_system = str(Path(staging.anchor) / "FL" / "Data" / "System")
    client = LoadClient()
    client.data_system = data_system
    monkeypatch.setattr(mixer_tools, "get_client", lambda: client)
    result = _tool("mixer_load_effect")(track=1, plugin="fruity limiter")
    assert result["ok"] is True and "other_drive" not in result and "data_system" not in result
    staged = client.calls[1][1]["preset"]
    assert Path(staged) == staging / "fLMCP presets" / "Fruity Limiter.fst"
    result = mixer_tools._stage_preset(preset, data_system)
    assert result == staging / "fLMCP presets" / "Fruity Limiter.fst" and result.read_bytes() == b"fst"
    assert mixer_tools._stage_preset(preset, "") is None


def test_load_effect_prefers_a_same_name_factory_preset_on_fls_drive(monkeypatch, tmp_path):
    if os.name != "nt":
        pytest.skip("drive-relative preset staging is a Windows scenario")
    from fl_studio_mcp import plugin_database

    user_preset = tmp_path / "userdb" / "Fruity Limiter.fst"
    user_preset.parent.mkdir(parents=True)
    user_preset.write_bytes(b"fst")
    monkeypatch.setattr(plugin_database, "resolve",
                        lambda name, kind: plugin_database.PluginEntry("Fruity Limiter", "effect", "Dynamics", user_preset))
    factory_db = tmp_path / "FL" / "Data" / "Patches" / "Plugin database"
    factory_preset = factory_db / "Effects" / "Fruity Limiter.fst"
    factory_preset.parent.mkdir(parents=True)
    factory_preset.write_bytes(b"factory")
    monkeypatch.setattr(plugin_database, "_factory_plugin_db_dirs", lambda: [factory_db])
    data_system = str(tmp_path / "FL" / "Data" / "System")
    client = LoadClient()
    client.data_system = data_system
    monkeypatch.setattr(mixer_tools, "get_client", lambda: client)
    result = _tool("mixer_load_effect")(track=1, plugin="fruity limiter")
    assert result["ok"] is True and "other_drive" not in result
    assert client.calls[1][1]["preset"] == str(factory_preset.resolve())


def test_staging_dir_moves_to_fls_drive_when_temp_differs(monkeypatch, tmp_path):
    if os.name != "nt":
        pytest.skip("drive-relative preset staging is a Windows scenario")
    import tempfile
    from pathlib import Path

    from fl_studio_mcp.tools import mixer as mixer_tools

    temp = tmp_path / "temp"
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(temp))
    assert mixer_tools._staging_dir("D:\\FL\\Data\\System") == Path("D:\\") / "fLMCP presets"
    assert mixer_tools._staging_dir(str(Path(temp.anchor) / "FL" / "Data" / "System")) == temp / "fLMCP presets"
    assert mixer_tools._staging_dir("") is None


def test_set_volume_db_verifies_with_a_second_read(monkeypatch):
    client = LoadClient()
    monkeypatch.setattr(mixer_tools, "get_client", lambda: client)
    fn = _tool("mixer_set_volume_db")
    r = fn(track=2, db=-6.0)
    assert r["verified"] is True and r["clamped"] is False
    assert [a for a, _ in client.calls] == ["mixer.setVolumeDb", "mixer.trackInfo"]


def test_gain_plan_targets_inserts_only_caps_master_and_respects_fader_top():
    tracks = [{"index": i, "volume_db": 0, "is_muted": i == 3} for i in range(5)]
    plan = {r["track"]: r for r in mix_doctor.gain_plan(tracks, {0: 1, 1: .5, 2: .01, 3: 1})}
    assert plan[0]["after_db"] == -6
    assert abs(plan[1]["after_db"] - (-5.9794)) < .001
    assert 5 < plan[2]["after_db"] < 6 and plan[2]["clamped"]
    assert set(plan) == {0, 1, 2}
    assert mix_doctor.gain_plan(tracks, {0: .1}) == []


def test_section_cleanup_on_failure_and_fallback(monkeypatch):
    import pytest
    from types import SimpleNamespace
    for supported in (True, False):
        calls = []
        def call(action, **params):
            calls.append((action, params))
            if action == "transport.status":
                return {"is_playing": True, "is_recording": False, "loop_mode": "pattern", "position_ticks": 72}
            if action == "arrangement.selectionStatus":
                return {"can_set": supported, "active": True, "start_tick": 96, "end_tick": 256, "ticks_per_bar": 384}
            return {"active": True}
        monkeypatch.setattr(mixer_tools, "get_client", lambda: SimpleNamespace(call=call))
        with pytest.raises(RuntimeError):
            with mixer_tools._section(2.5, 5) as (info, playing):
                assert playing and info["looped"] is supported
                raise RuntimeError("meter failed")
        assert ("transport.setPosition", {"unit": "ticks", "position": 576}) in calls
        assert (("arrangement.setSelection", {"start_tick": 96, "end_tick": 256}) in calls) is supported
        assert calls[-3:] == [("transport.setLoopMode", {"mode": "pattern"}),
                              ("transport.setPosition", {"unit": "ticks", "position": 72}),
                              ("transport.start", {})]


def test_gain_stage_dry_run_then_apply_remeasures_master(monkeypatch):
    from types import SimpleNamespace
    events = []
    def call(action, **p):
        events.append(action)
        if action == "mixer.snapshot":
            return {"tracks": [{"index": i, "volume_db": 0} for i in (0, 1)]}
        if action == "mixer.setVolumeDb":
            return {"track": p["track"], "expected_db": p["db"]}
        return {"volume_db": -6 if p["track"] == 0 else -12}
    samples = iter([{0: .5, 1: 1}, {0: .5, 1: 1}, {0: 1}, {0: .5}])
    monkeypatch.setattr(mixer_tools, "_watch_peaks", lambda *_: (next(samples), {}, 2, True, False, {}))
    monkeypatch.setattr(mixer_tools, "get_client", lambda: SimpleNamespace(call=call))
    monkeypatch.setattr(mixer_tools.mix_session, "save", lambda *_, **__: events.append("save"))
    fn = _tool("mixer_gain_stage")
    assert fn()["dry_run"] and events == ["mixer.snapshot"]
    actual = fn(dry_run=False)
    assert actual["ok"] and actual["master_verified"] and actual["checkpoint"]
    assert [x["track"] for x in actual["applied"]] == [1, 0]
    assert events.index("save") < events.index("mixer.setVolumeDb")


def test_mutating_mixer_tools_are_not_read_only(monkeypatch):
    """The peak-watch/diagnose/masking tools start playback and solo/mute tracks;
    their annotations must not advertise read-only to auto-approving clients."""
    from anyio import run
    from mcp.client import Client

    from fl_studio_mcp.server import build_app

    async def exercise():
        async with Client(build_app()) as client:
            tools = {t.name: t for t in (await client.list_tools()).tools}
            for name in ("mixer_peak_watch", "mixer_diagnose", "mixer_compare_masking"):
                annotations = tools[name].annotations
                assert annotations is not None and annotations.read_only_hint is not True, name

    monkeypatch.setenv("FLMCP_TOOLSETS", "all")
    run(exercise)


def test_watch_peaks_reports_external_stop(monkeypatch):
    """If playback dies mid-window (operator interaction, device close), the
    watch must say so instead of presenting a partial capture as a full
    phrase - the b15 ChatGPT round measured next to operator interference."""
    client = PeakClient()
    monkeypatch.setattr(mixer_tools, "get_client", lambda: client)
    monkeypatch.setattr(mixer_tools, "METER_SETTLE", 0.0)
    monkeypatch.setattr(mixer_tools, "PEAK_SAMPLE_INTERVAL", 0.0)
    clock = iter([0.0] + [0.1 * i for i in range(1, 1000)])
    monkeypatch.setattr(mixer_tools.time, "monotonic", lambda: next(clock))
    monkeypatch.setattr(mixer_tools.time, "sleep", lambda s: None)
    _held, _names, samples, started, interrupted, _suspect = mixer_tools._watch_peaks(2.0, True)
    assert started is True and interrupted is True and samples > 0
    assert client.calls[-1] == "transport.stop"
    assert client.calls.count("transport.status") >= 2  # entry probe + periodic check


def test_watch_peaks_completes_when_playback_persists(monkeypatch):
    client = PeakClient(playing=True)
    monkeypatch.setattr(mixer_tools, "get_client", lambda: client)
    monkeypatch.setattr(mixer_tools, "PEAK_SAMPLE_INTERVAL", 0.0)
    clock = iter([0.0] + [0.05 * i for i in range(1, 1000)])
    monkeypatch.setattr(mixer_tools.time, "monotonic", lambda: next(clock))
    monkeypatch.setattr(mixer_tools.time, "sleep", lambda s: None)
    _held, _names, samples, _started, interrupted, _suspect = mixer_tools._watch_peaks(1.0, True)
    assert interrupted is False and samples > 0


class _InstantPeaksClient(AuditionGuardStub):
    def __init__(self, tracks):
        self._tracks = tracks

    def call(self, action, **params):
        if action == "mixer.peaks":
            return {"tracks": [dict(t) for t in self._tracks]}
        return {}


def test_instant_peaks_insert_over_unity_is_over_0dbfs_never_clipping(monkeypatch):
    client = _InstantPeaksClient([{"track": 1, "name": "Kick", "left": 1.2, "right": 1.1}])
    monkeypatch.setattr(mixer_tools, "get_client", lambda: client)
    result = _tool("mixer_peaks")(track=1)
    entry = result["tracks"][0]
    assert entry["over_0dbfs"] is True and entry["clipping"] is False
    assert "suspect" not in entry
    assert entry["peak_db"] is not None and entry["peak_db"] > 0


def test_instant_peaks_master_clips_and_passes_suspect_through(monkeypatch):
    client = _InstantPeaksClient([{"track": 0, "name": "Master", "left": 1.4,
                                   "right": 1.2, "suspect": True}])
    monkeypatch.setattr(mixer_tools, "get_client", lambda: client)
    result = _tool("mixer_peaks")(track=0)
    entry = result["tracks"][0]
    assert entry["clipping"] is True and entry["suspect"] is True
    assert entry["over_0dbfs"] is True


def test_instant_peaks_exactly_unity_is_over_0dbfs_without_suspect(monkeypatch):
    # pins the device `> 1.0` re-read trigger vs the consumer `>= CLIP` label
    client = _InstantPeaksClient([{"track": 0, "name": "Master", "left": 1.0, "right": 1.0}])
    monkeypatch.setattr(mixer_tools, "get_client", lambda: client)
    result = _tool("mixer_peaks")(track=0)
    entry = result["tracks"][0]
    assert entry["over_0dbfs"] is True and entry["clipping"] is True
    assert "suspect" not in entry


class HostileRowsClient(AuditionGuardStub):
    """Serves meter rows a version-skewed controller might emit."""

    def __init__(self):
        self.calls = []
        self.n = 0

    def call(self, action, **params):
        self.calls.append(action)
        if action == "transport.status":
            return {"is_playing": False}
        if action in ("transport.start", "transport.stop"):
            return {"ok": True}
        if action == "mixer.peaks":
            self.n += 1
            return {"tracks": [
                {"track": "0", "left": 9e9, "right": 9e9},          # str track id
                {"name": "NoTrack", "left": 1.0, "right": 1.0},     # missing track
                {"track": True, "left": 5.0, "right": 5.0},         # bool track id
                {"track": 2, "name": "Bass", "left": 0.3, "right": 0.1},
                {"track": 0, "name": "Master", "left": float("nan"), "right": float("inf")},
            ]}
        return {}


def test_watch_peaks_skips_hostile_rows_without_dying(monkeypatch):
    client = HostileRowsClient()
    monkeypatch.setattr(mixer_tools, "get_client", lambda: client)
    monkeypatch.setattr(mixer_tools, "METER_SETTLE", 0.0)
    monkeypatch.setattr(mixer_tools, "PEAK_SAMPLE_INTERVAL", 0.0)
    clock = iter([0.0] + [0.1 * i for i in range(1, 1000)])
    monkeypatch.setattr(mixer_tools.time, "monotonic", lambda: next(clock))
    monkeypatch.setattr(mixer_tools.time, "sleep", lambda s: None)
    held, _names, _samples, _started, _interrupted, suspect = mixer_tools._watch_peaks(1.0, True)
    # only the well-formed rows survive; NaN/Inf never enter held
    assert set(held) == {2}
    assert held[2] == pytest.approx(max(0.3, 0.1))
    assert suspect == {}


class StopFailsClient(AuditionGuardStub):
    def __init__(self):
        self.calls = []

    def call(self, action, **params):
        self.calls.append(action)
        if action == "transport.status":
            return {"is_playing": False}
        if action == "transport.stop":
            raise RPCError("transport.stop", "bridge died before stop")
        if action == "mixer.peaks":
            return {"tracks": [{"track": 2, "name": "Bass", "left": 0.3, "right": 0.3}]}
        return {}


def test_watch_peaks_stop_failure_surfaced_not_masked(monkeypatch):
    client = StopFailsClient()
    monkeypatch.setattr(mixer_tools, "get_client", lambda: client)
    monkeypatch.setattr(mixer_tools, "PEAK_SAMPLE_INTERVAL", 0.0)
    with pytest.raises(RPCError, match="bridge died before stop"):
        mixer_tools._watch_peaks(1.0, True)
