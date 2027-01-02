"""Tests for live audio capture helpers, WAV export, masking analysis, and mixer live tools."""

from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from fl_studio_mcp import live_audio, loudness, win_process_loopback as wpl
from fl_studio_mcp.protocol import RPCError
from fl_studio_mcp.tools import audio as audio_tools, mixer as mixer_tools
from test_fl_windows import Registrar


def _write_sine(path: Path, freq_hz: float, amp: float = 0.25, sr: int = 48000, seconds: float = 1.0) -> Path:
    t = np.arange(int(sr * seconds), dtype=np.float64) / sr
    wave = (amp * np.sin(2.0 * math.pi * freq_hz * t)).astype(np.float32)
    stereo = np.column_stack([wave, wave])
    sf.write(str(path), stereo, sr, subtype="FLOAT")
    return path


def test_write_float32_wav_roundtrips_with_loudness(tmp_path):
    sr = 48000
    t = np.arange(sr, dtype=np.float64) / sr
    sig = (0.2 * np.sin(2.0 * math.pi * 1000.0 * t)).astype("<f4")
    stereo = np.ascontiguousarray(np.column_stack([sig, sig]), dtype="<f4")
    wav = live_audio.write_float32_wav(tmp_path / "tone.wav", stereo.tobytes(), sr, 2)
    rep = loudness.report(str(wav))
    assert rep["sample_rate"] == sr and rep["channels"] == 2
    assert rep["integrated_lufs"] is not None and -20.0 < rep["integrated_lufs"] < -10.0


def test_pcm_conversions_and_surround_downmix():
    # PCM16 stereo -> float32 stereo
    pcm16 = np.array([[16384, -16384], [0, 32767]], dtype="<i2").tobytes()
    out, ch = live_audio._convert_pcm_to_f32_stereo(pcm16, 2, 16, False)
    arr = np.frombuffer(out, dtype="<f4").reshape(2, 2)
    assert ch == 2 and np.allclose(arr[0], [0.5, -0.5], atol=1e-4)

    # PCM24 mono -> float32 mono
    val = (1 << 22).to_bytes(3, "little", signed=True)
    out24, ch24 = live_audio._convert_pcm_to_f32_stereo(val, 1, 24, False)
    assert ch24 == 1 and math.isclose(float(np.frombuffer(out24, dtype="<f4")[0]), 0.5, abs_tol=1e-4)

    # 6-channel float32 -> stereo downmix folding center channel
    six = np.array([[0.2, 0.2, 0.1, 0.0, 0.0, 0.0]], dtype="<f4").tobytes()
    out6, ch6 = live_audio._convert_pcm_to_f32_stereo(six, 6, 32, True)
    arr6 = np.frombuffer(out6, dtype="<f4").reshape(1, 2)
    assert ch6 == 2 and np.allclose(arr6[0], [0.2 + 0.1 * 0.70710678] * 2, atol=1e-5)


def test_analyze_masking_flags_clash_and_passes_separated_tracks(tmp_path):
    kick = _write_sine(tmp_path / "kick.wav", 85.0, amp=0.3)
    bass = _write_sine(tmp_path / "bass.wav", 90.0, amp=0.28)
    hat = _write_sine(tmp_path / "hat.wav", 9000.0, amp=0.25)
    silent = _write_sine(tmp_path / "silent.wav", 100.0, amp=0.0)

    clash = live_audio.analyze_masking(kick, bass, label_a="Kick", label_b="Bass")
    assert clash["ok"] and clash["clashes"]
    assert clash["clashes"][0]["band"] == "Low Bass"
    assert "sidechain" in clash["clashes"][0]["suggestion"].lower()

    clean = live_audio.analyze_masking(kick, hat, label_a="Kick", label_b="Hat")
    assert clean["ok"] and clean["clashes"] == []

    empty = live_audio.analyze_masking(kick, silent, label_a="Kick", label_b="Silent")
    assert empty["ok"] and empty["clashes"] == [] and "silent" in empty["suggestions"][0].lower()


def test_audio_capture_live_cleans_up_temp_file(tmp_path, monkeypatch):
    created = tmp_path / "tmp_cap.wav"
    _write_sine(created, 440.0, seconds=0.6)

    def fake_capture(seconds, output_path=None, backend="auto", device=None):
        return {
            "ok": True, "backend": "wasapi_loopback", "device": "Mock Out",
            "path": str(created), "sample_rate": 48000, "channels": 2,
            "seconds": seconds, "silent_capture": False, "temporary": output_path is None,
        }

    monkeypatch.setattr(live_audio, "capture_live", fake_capture)
    reg = Registrar()
    audio_tools.register(reg)
    res = reg.tools["audio_capture_live"](seconds=1.0, analyze=True)
    assert res["ok"] and res["loudness"]["integrated_lufs"] is not None
    assert res["capture"]["path"] is None
    assert not created.exists()


def test_mixer_compare_masking_restores_solo_and_mute_state(tmp_path, monkeypatch):
    wav_a = _write_sine(tmp_path / "a.wav", 85.0, amp=0.3, seconds=0.6)
    wav_b = _write_sine(tmp_path / "b.wav", 92.0, amp=0.28, seconds=0.6)
    wavs = iter([wav_a, wav_b])

    class FakeClient:
        def __init__(self):
            self.calls = []
            self.batches = []
            self.playing = False

        def audition_guard(self):
            from contextlib import nullcontext

            return nullcontext()

        def call(self, action, **p):
            self.calls.append((action, p))
            if action == "mixer.allTracks":
                assert p.get("include_empty") is True
                return {"tracks": [
                    {"index": 0, "name": "Master", "is_muted": False, "is_solo": False},
                    {"index": 1, "name": "Kick", "is_muted": False, "is_solo": False},
                    {"index": 2, "name": "Bass", "is_muted": False, "is_solo": False},
                    {"index": 3, "name": "Muted Pad", "is_muted": True, "is_solo": False},
                ]}
            if action == "transport.status":
                return {"is_playing": self.playing, "is_recording": False, "position_ticks": 0, "loop_mode": "song"}
            if action == "transport.start":
                self.playing = True
            if action == "transport.stop":
                self.playing = False
            return {"ok": True}

        def call_batch(self, edits):
            self.batches.append(edits)
            return [{"ok": True} for _ in edits]

    client = FakeClient()
    monkeypatch.setattr(mixer_tools, "get_client", lambda: client)
    monkeypatch.setattr(mixer_tools.time, "sleep", lambda _: None)
    monkeypatch.setattr(live_audio, "capture_live", lambda seconds, **kw: {
        "ok": True, "path": str(next(wavs)), "silent_capture": False, "temporary": True,
    })
    reg = Registrar()
    mixer_tools.register(reg)
    res = reg.tools["mixer_compare_masking"](track_a=1, track_b=2, seconds=1.0)
    assert res["ok"] and res["clashes"][0]["band"] == "Low Bass"
    assert ("mixer.solo", {"track": 1, "solo": True}) in client.calls
    assert ("mixer.solo", {"track": 2, "solo": True}) in client.calls
    assert ("mixer.solo", {"track": 2, "solo": False}) in client.calls
    restored_mutes = {p["track"]: p["muted"] for batch in client.batches for a, p in batch if a == "mixer.mute"}
    assert restored_mutes == {0: False, 1: False, 2: False, 3: True}
    assert not wav_a.exists() and not wav_b.exists()


def test_list_capture_devices_returns_structured_dict():
    info = live_audio.list_capture_devices()
    assert info["ok"] is True
    assert info["wasapi_loopback_supported"] is (sys.platform == "win32")
    assert isinstance(info["wasapi_render_devices"], list)
    assert isinstance(info["input_devices"], list)


def test_mixer_compare_masking_unsolos_track_a_when_first_capture_fails(monkeypatch):
    import pytest

    class Client:
        def audition_guard(self):
            from contextlib import nullcontext

            return nullcontext()
        def __init__(self):
            self.calls = []
            self.batches = []

        def call(self, action, **p):
            self.calls.append((action, p))
            if action == "mixer.allTracks":
                assert p.get("include_empty") is True
                return {"tracks": [
                    {"index": 0, "name": "Master", "is_muted": False, "is_solo": False},
                    {"index": 1, "name": "Kick", "is_muted": False, "is_solo": False},
                    {"index": 2, "name": "Bass", "is_muted": True, "is_solo": False},
                ]}
            if action == "transport.status":
                return {"is_playing": False, "is_recording": False, "position_ticks": 0, "loop_mode": "song"}
            return {"ok": True}

        def call_batch(self, edits):
            self.batches.append(edits)
            return [{"ok": True} for _ in edits]

    client = Client()
    monkeypatch.setattr(mixer_tools, "get_client", lambda: client)
    monkeypatch.setattr(mixer_tools.time, "sleep", lambda _: None)
    monkeypatch.setattr(live_audio, "capture_live", lambda *a, **kw: (_ for _ in ()).throw(OSError("device lost")))
    reg = Registrar()
    mixer_tools.register(reg)
    with pytest.raises(OSError, match="device lost"):
        reg.tools["mixer_compare_masking"](track_a=1, track_b=2, seconds=1.0)
    assert ("mixer.solo", {"track": 1, "solo": False}) in client.calls
    assert ("mixer.solo", {"track": 2, "solo": False}) not in client.calls
    assert ("transport.stop", {}) in client.calls
    restored = {p["track"]: p["muted"] for batch in client.batches for a, p in batch if a == "mixer.mute"}
    assert restored == {0: False, 1: False, 2: True}


def test_mixer_listen_stops_playback_and_deletes_temp_wav_on_report_error(tmp_path, monkeypatch):
    import pytest

    wav = _write_sine(tmp_path / "listen.wav", 440.0, seconds=0.5)
    calls = []

    class Client:
        def audition_guard(self):
            from contextlib import nullcontext

            return nullcontext()

        def call(self, action, **p):
            calls.append(action)
            if action == "transport.status":
                return {"is_playing": False, "is_recording": False, "position_ticks": 0, "loop_mode": "song"}
            return {"ok": True}

    monkeypatch.setattr(mixer_tools, "get_client", lambda: Client())
    monkeypatch.setattr(mixer_tools.time, "sleep", lambda _: None)
    monkeypatch.setattr(live_audio, "capture_live", lambda *a, **kw: {
        "ok": True, "path": str(wav), "silent_capture": False, "temporary": True,
    })
    monkeypatch.setattr(loudness, "report", lambda *a, **kw: (_ for _ in ()).throw(ValueError("bad audio")))
    reg = Registrar()
    mixer_tools.register(reg)
    with pytest.raises(ValueError, match="bad audio"):
        reg.tools["mixer_listen"](seconds=1.0)
    assert "transport.start" in calls and "transport.stop" in calls
    assert not wav.exists()


class _CalibrationClient:
    """Serves a steady native Master meter at 0.5 linear (-6.02 dBFS)."""

    def __init__(self):
        self.calls = []

    def audition_guard(self):
        from contextlib import nullcontext

        self.guard_entries = getattr(self, "guard_entries", 0) + 1
        return nullcontext()

    def call(self, action, **p):
        self.calls.append(action)
        if action == "transport.status":
            return {"is_playing": False, "is_recording": False, "position_ticks": 0, "loop_mode": "pattern"}
        if action == "mixer.peaks":
            return {"tracks": [{"track": 0, "name": "Master", "left": 0.5, "right": 0.5}]}
        return {"ok": True}


def _register_calibrated(monkeypatch, wav, true_peak_dbtp, integrated_lufs, capture_extra=None,
                         sample_peak_dbfs=None):
    client = _CalibrationClient()
    monkeypatch.setattr(mixer_tools, "get_client", lambda: client)
    monkeypatch.setattr(mixer_tools.time, "sleep", lambda _s: None)
    monkeypatch.setattr(mixer_tools, "METER_SETTLE", 0.0)
    monkeypatch.setattr(mixer_tools, "PEAK_SAMPLE_INTERVAL", 0.0)

    def fake_capture(seconds, output_path=None, backend=None, device=None):
        # Event.wait bypasses the monkeypatched time module (and works on the
        # ubuntu CI legs) while letting the capture genuinely overlap the
        # meter-poll window on the main thread.
        import threading

        threading.Event().wait(0.05)
        cap = {"ok": True, "path": str(wav), "silent_capture": False}
        if capture_extra:
            cap.update(capture_extra)
        return cap

    monkeypatch.setattr(live_audio, "capture_live", fake_capture)
    monkeypatch.setattr(loudness, "report", lambda *a, **kw: {
        "integrated_lufs": integrated_lufs, "true_peak_dbtp": true_peak_dbtp,
        # Default sp to tp: the legacy offset math (pre-domain-separation) holds.
        "sample_peak_dbfs": sample_peak_dbfs if sample_peak_dbfs is not None else true_peak_dbtp,
        "flags": []})
    reg = Registrar()
    mixer_tools.register(reg)
    return reg.tools["mixer_listen"], client


def test_mixer_listen_calibration_trusted_within_1db(tmp_path, monkeypatch):
    import pytest

    wav = _write_sine(tmp_path / "cal_ok.wav", 440.0, seconds=0.5)
    listen, client = _register_calibrated(monkeypatch, wav, true_peak_dbtp=-5.9, integrated_lufs=-12.0)
    result = listen(seconds=1.0)
    # pin the console-badge wiring: the loudness dict carries the calibration
    # into record_meters, and mixer_listen actually entered the client's guard
    assert result["loudness"]["calibration"]["capture_trusted"] is True
    assert client.guard_entries >= 1
    cal = result["calibration"]
    assert cal["native_master_peak_db"] == pytest.approx(-6.02, abs=0.05)
    assert cal["capture_offset_db"] == pytest.approx(0.12, abs=0.2)
    assert cal["capture_trusted"] is True
    assert "corrected_integrated_lufs" not in cal
    assert result["loudness"]["flags"] == []


def test_mixer_listen_calibration_corrects_linear_offset_and_refuses_certification(tmp_path, monkeypatch):
    import pytest

    # Live-proven defect (b21): the wasapi_process loopback backend sat ~9.5 dB
    # below FL's native meter; corrected values must be advisory-only.
    wav = _write_sine(tmp_path / "cal_bad.wav", 440.0, seconds=0.5)
    listen, client = _register_calibrated(monkeypatch, wav, true_peak_dbtp=-15.0, integrated_lufs=-12.0)
    result = listen(seconds=1.0)
    cal = result["calibration"]
    assert cal["capture_trusted"] is False
    assert cal["capture_offset_db"] == pytest.approx(-8.98, abs=0.2)
    assert cal["corrected_integrated_lufs"] == pytest.approx(-3.02, abs=0.2)
    assert cal["corrected_true_peak_dbtp"] == pytest.approx(-6.02, abs=0.2)
    assert "not be used to certify" in cal["note"]
    assert any("not certification-grade" in f for f in result["loudness"]["flags"])


# --- session diagnostics trust tiers (batch14: capture failures name their cause) ---


def test_mixer_listen_explained_fl_only_offset_trusts_corrected_values(tmp_path, monkeypatch):
    wav = _write_sine(tmp_path / "cal_tap.wav", 440.0, seconds=0.5)
    listen, _ = _register_calibrated(
        monkeypatch, wav, true_peak_dbtp=-8.5, integrated_lufs=-14.0,
        capture_extra={"isolated": True, "fl_session_volume": 1.0, "fl_session_mute": False,
                       "ducking_preference": "do-nothing"})
    result = listen(seconds=1.0)
    cal = result["calibration"]
    # Live-proven 2027-01-02: the FL-only process tap sits ~2.3 dB below FL's
    # native meter, repeatably. With a healthy session that offset is explained
    # and the corrected values become certification-grade.
    assert cal["capture_trusted"] is True
    assert cal["offset_explained"] is True
    assert cal["capture_offset_db"] == pytest.approx(-2.48, abs=0.2)
    assert cal["corrected_integrated_lufs"] == pytest.approx(-11.52, abs=0.2)
    assert cal["corrected_true_peak_dbtp"] == pytest.approx(-6.02, abs=0.2)
    assert "certification-grade" in cal["note"]
    assert cal["fl_session_volume"] == 1.0
    assert cal["fl_session_mute"] is False
    assert cal["ducking_preference"] == "do-nothing"
    assert any("certification-grade" in f for f in result["loudness"]["flags"])


def test_mixer_listen_fl_session_mute_hard_fails_with_named_cause(tmp_path, monkeypatch):
    wav = _write_sine(tmp_path / "cal_muted.wav", 440.0, seconds=0.5)
    listen, _ = _register_calibrated(
        monkeypatch, wav, true_peak_dbtp=-5.9, integrated_lufs=-12.0,
        capture_extra={"isolated": True, "fl_session_volume": 0.0, "fl_session_mute": True})
    result = listen(seconds=1.0)
    cal = result["calibration"]
    # Even a within-tolerance offset must NOT trust a muted session: FL's
    # internal meters stay healthy while the captures hear other apps.
    assert cal["capture_trusted"] is False
    assert "MUTED" in cal["fl_session_warning"]
    assert "Volume Mixer" in cal["fl_session_warning"]


def test_mixer_listen_attenuated_fl_session_hard_fails_with_named_cause(tmp_path, monkeypatch):
    wav = _write_sine(tmp_path / "cal_ducked.wav", 440.0, seconds=0.5)
    listen, _ = _register_calibrated(
        monkeypatch, wav, true_peak_dbtp=-5.9, integrated_lufs=-12.0,
        capture_extra={"isolated": True, "fl_session_volume": 0.375, "fl_session_mute": False})
    result = listen(seconds=1.0)
    cal = result["calibration"]
    assert cal["capture_trusted"] is False
    assert "attenuated (volume 0.375)" in cal["fl_session_warning"]


def test_mixer_listen_endpoint_loopback_cannot_earn_explained_trust(tmp_path, monkeypatch):
    wav = _write_sine(tmp_path / "cal_endp.wav", 440.0, seconds=0.5)
    listen, _ = _register_calibrated(
        monkeypatch, wav, true_peak_dbtp=-8.5, integrated_lufs=-14.0,
        capture_extra={"isolated": False, "fl_session_volume": 1.0, "fl_session_mute": False})
    result = listen(seconds=1.0)
    cal = result["calibration"]
    # Endpoint loopback can carry other apps' audio while staying stationary,
    # so a bounded offset alone never certifies it.
    assert cal["capture_trusted"] is False
    assert "not be used to certify" in cal["note"]


def test_mixer_listen_fl_only_offset_beyond_explained_band_stays_uncertified(tmp_path, monkeypatch):
    wav = _write_sine(tmp_path / "cal_deep.wav", 440.0, seconds=0.5)
    listen, _ = _register_calibrated(
        monkeypatch, wav, true_peak_dbtp=-9.5, integrated_lufs=-14.0,
        capture_extra={"isolated": True, "fl_session_volume": 1.0, "fl_session_mute": False})
    result = listen(seconds=1.0)
    cal = result["calibration"]
    assert cal["capture_trusted"] is False
    assert "not be used to certify" in cal["note"]


def test_mixer_listen_offset_uses_sample_peak_domain(tmp_path, monkeypatch):
    # Native Master meter is a SAMPLE-peak meter: the path-gain offset must
    # compare sample peak vs sample peak, never true peak (intersample
    # overshoot would pollute it — batch14 audit P2).
    wav = _write_sine(tmp_path / "cal_domain.wav", 440.0, seconds=0.5)
    listen, _ = _register_calibrated(
        monkeypatch, wav, true_peak_dbtp=-5.0, integrated_lufs=-12.0,
        sample_peak_dbfs=-5.9)
    result = listen(seconds=1.0)
    cal = result["calibration"]
    # From the sample peak: +0.12 dB -> trusted. From the true peak (+1.02)
    # this capture would have been wrongly refused.
    assert cal["capture_offset_db"] == pytest.approx(0.12, abs=0.2)
    assert cal["capture_trusted"] is True


def test_mixer_listen_silent_capture_with_muted_session_still_names_the_cause(tmp_path, monkeypatch):
    # The named-cause warning must reach EVERY calibration outcome: a muted
    # session poisons even a silent capture (true peak None -> silent branch).
    wav = _write_sine(tmp_path / "cal_silent.wav", 440.0, seconds=0.5)
    listen, _ = _register_calibrated(
        monkeypatch, wav, true_peak_dbtp=None, integrated_lufs=None,
        capture_extra={"isolated": True, "fl_session_volume": 0.0, "fl_session_mute": True})
    result = listen(seconds=1.0)
    cal = result["calibration"]
    assert cal["capture_trusted"] is False
    assert "captured audio was silent" in cal["note"]
    assert "MUTED" in cal["fl_session_warning"]


def test_mixer_compare_masking_discloses_failed_restore(tmp_path, monkeypatch):
    wav_a = _write_sine(tmp_path / "ra.wav", 85.0, amp=0.3, seconds=0.6)
    wav_b = _write_sine(tmp_path / "rb.wav", 92.0, amp=0.28, seconds=0.6)
    wavs = iter([wav_a, wav_b])

    class FakeClient:
        def audition_guard(self):
            from contextlib import nullcontext

            return nullcontext()

        def call(self, action, **p):
            if action == "mixer.allTracks":
                return {"tracks": [
                    {"index": 0, "name": "Master", "is_muted": False, "is_solo": False},
                    {"index": 1, "name": "Kick", "is_muted": False, "is_solo": False},
                    {"index": 2, "name": "Bass", "is_muted": False, "is_solo": False},
                ]}
            if action == "transport.status":
                return {"is_playing": False, "is_recording": False,
                        "position_ticks": 0, "loop_mode": "song"}
            return {"ok": True}

        def call_batch(self, edits):
            raise RuntimeError("bridge offline mid-restore")

    client = FakeClient()
    monkeypatch.setattr(mixer_tools, "get_client", lambda: client)
    monkeypatch.setattr(mixer_tools.time, "sleep", lambda _: None)
    monkeypatch.setattr(live_audio, "capture_live", lambda seconds, **kw: {
        "ok": True, "path": str(next(wavs)), "silent_capture": False, "temporary": True,
    })
    reg = Registrar()
    mixer_tools.register(reg)
    res = reg.tools["mixer_compare_masking"](track_a=1, track_b=2, seconds=1.0)
    # The analysis still ships, but the failed restore is disclosed, never swallowed.
    assert "bridge offline mid-restore" in res["mixer_restore_error"]


# --- Windows session preflight diagnostics ---------------------------------------


def test_capture_live_preflight_carries_fl_session_and_ducking(tmp_path, monkeypatch):
    monkeypatch.setattr(live_audio.sys, "platform", "win32")
    monkeypatch.setattr(live_audio, "capture_wasapi_loopback", lambda seconds, target, device=None: {
        "ok": True, "backend": "wasapi", "path": str(target), "device": "Speakers",
        "silent_capture": False})
    monkeypatch.setattr(live_audio, "endpoint_volume_snapshot",
                        lambda: {"endpoint_volume": 1.0, "endpoint_mute": False})
    monkeypatch.setattr(live_audio, "fl_session_volume_snapshot",
                        lambda: {"fl_session_pid": 4321, "fl_session_volume": 0.375,
                                 "fl_session_mute": True})
    monkeypatch.setattr(live_audio, "ducking_preference_snapshot", lambda: "do-nothing")
    info = live_audio.capture_live(0.5, output_path=str(tmp_path / "pre.wav"), backend="wasapi")
    assert info["fl_session_volume"] == 0.375
    assert info["fl_session_mute"] is True
    assert info["fl_session_pid"] == 4321
    assert info["ducking_preference"] == "do-nothing"


def test_fl_session_volume_snapshot_degrades_without_pycaw(monkeypatch):
    import importlib.util

    monkeypatch.setattr(live_audio.sys, "platform", "win32")
    real_find_spec = importlib.util.find_spec
    monkeypatch.setattr(importlib.util, "find_spec",
                        lambda name: None if name == "pycaw" else real_find_spec(name))
    assert live_audio.fl_session_volume_snapshot() is None


def test_fl_session_volume_snapshot_reads_the_fl_session(monkeypatch):
    import types

    class _Volume:
        def GetMasterVolume(self):
            return 0.5

        def GetMute(self):
            return False

    class _Session:
        ProcessId = 4321
        SimpleAudioVolume = _Volume()

    class _Utilities:
        @staticmethod
        def GetAllSessions():
            return [_Session()]

    fake_pycaw = types.ModuleType("pycaw")
    fake_pycaw_pycaw = types.ModuleType("pycaw.pycaw")
    fake_pycaw_pycaw.AudioUtilities = _Utilities
    fake_pycaw.pycaw = fake_pycaw_pycaw
    # find_spec() reads module.__spec__ for names already in sys.modules; a bare
    # ModuleType has none and would make the probe fail soft to None.
    import importlib.machinery

    fake_pycaw.__spec__ = importlib.machinery.ModuleSpec("pycaw", None)
    fake_pycaw.__path__ = []
    monkeypatch.setattr(live_audio.sys, "platform", "win32")
    monkeypatch.setitem(sys.modules, "pycaw", fake_pycaw)
    monkeypatch.setitem(sys.modules, "pycaw.pycaw", fake_pycaw_pycaw)
    monkeypatch.setattr(wpl, "find_fl_pid_windows", lambda: 4321)
    snap = live_audio.fl_session_volume_snapshot()
    assert snap == {"fl_session_pid": 4321, "fl_session_volume": 0.5, "fl_session_mute": False}


def test_ducking_preference_snapshot_maps_registry_values(monkeypatch):
    import types as _types

    class _FakeKey:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def fake_open(key, path):
        assert "Multimedia\\Audio" in path
        return _FakeKey()

    stub = _types.SimpleNamespace(
        HKEY_CURRENT_USER=0,
        OpenKey=fake_open,
        QueryValueEx=lambda key, value: (3, 4),
    )
    monkeypatch.setattr(live_audio.sys, "platform", "win32")
    monkeypatch.setitem(sys.modules, "winreg", stub)
    assert live_audio.ducking_preference_snapshot() == "do-nothing"

    def missing(key, value):
        raise FileNotFoundError(value)

    stub.QueryValueEx = missing
    assert live_audio.ducking_preference_snapshot() == "windows-default"


def test_ducking_preference_snapshot_fails_soft_without_winreg(monkeypatch):
    # CI regression (ubuntu, Python 3.13): auto-mode tests monkeypatch
    # sys.platform to "win32" on hosts where the winreg module does not exist;
    # the snapshot must fail soft to None, never raise ImportError.
    monkeypatch.setattr(live_audio.sys, "platform", "win32")
    monkeypatch.setitem(sys.modules, "winreg", None)  # `import winreg` raises ImportError
    assert live_audio.ducking_preference_snapshot() is None


# --- `auto` keeps FL's isolated capture even when it is silent (R3-M2) -----------


class _Loopbacks:
    """Stand-ins for the two Windows loopback captures; each writes a marker file."""

    def __init__(self, monkeypatch, *, process_silent: bool = True, endpoint_silent: bool = False,
                 endpoint_error: Exception | None = None):
        self.process_calls: list[tuple[float, Path, int | None]] = []
        self.endpoint_calls: list[tuple[float, Path, object]] = []
        self._process_silent = process_silent
        self._endpoint_silent = endpoint_silent
        self._endpoint_error = endpoint_error
        monkeypatch.setattr(live_audio.sys, "platform", "win32")
        monkeypatch.setattr(wpl, "process_loopback_available", lambda: True)
        monkeypatch.setattr(wpl, "find_fl_pid_windows", lambda: 4321)
        monkeypatch.setattr(wpl, "capture_windows_process_loopback", self._process)
        monkeypatch.setattr(live_audio, "capture_wasapi_loopback", self._endpoint)

    def _process(self, seconds, output_path, *, pid=None, sample_rate=48000):
        self.process_calls.append((seconds, Path(output_path), pid))
        Path(output_path).write_bytes(b"process")
        return {"ok": True, "backend": "wasapi_process_loopback", "path": str(output_path),
                "isolated_pid": pid, "silent_capture": self._process_silent}

    def _endpoint(self, seconds, output_path, device=None):
        self.endpoint_calls.append((seconds, Path(output_path), device))
        if self._endpoint_error is not None:
            raise self._endpoint_error
        Path(output_path).write_bytes(b"endpoint")
        return {"ok": True, "backend": "wasapi", "path": str(output_path),
                "device": "Speakers", "silent_capture": self._endpoint_silent}


def test_auto_retries_a_silent_process_capture_via_the_endpoint_mix(tmp_path, monkeypatch, caplog):
    """Live-proven 2027-01-01: the FL process session can go persistently silent
    while FL still plays (the b21-era keep-silent rule then returned silence for
    every later capture). Auto mode must recover through the endpoint mix and
    disclose that other apps' audio may be mixed in."""
    fakes = _Loopbacks(monkeypatch)
    target = (tmp_path / "auto.wav").resolve()
    with caplog.at_level("WARNING", logger="fl_studio_mcp.live_audio"):
        out = live_audio.capture_live(2.5, output_path=target, backend="auto")
    assert out["backend"] == "wasapi" and out["isolated"] is False
    assert out["process_loopback_silent"] is True
    assert "endpoint_mix_note" in out and "other apps" in out["endpoint_mix_note"]
    assert "hint" not in out
    assert fakes.process_calls == [(2.5, target, 4321)]
    assert fakes.endpoint_calls == [(2.5, target, None)]
    assert out["path"] == str(target) and target.read_bytes() == b"endpoint"
    assert list(tmp_path.iterdir()) == [target]
    assert "retrying via the endpoint loopback mix" in caplog.text


def test_auto_keeps_a_short_silent_process_capture_isolated(tmp_path, monkeypatch):
    # A 1 s capture can be genuinely silent (section boundary): no retry, no
    # desktop mix - the documented b21 leak protection still holds there.
    fakes = _Loopbacks(monkeypatch)
    out = live_audio.capture_live(1.0, output_path=tmp_path / "auto.wav", backend="auto")
    assert out["backend"] == "wasapi_process_loopback" and out["isolated"] is True
    assert out["silent_capture"] is True and "hint" in out
    assert fakes.endpoint_calls == []
    assert (tmp_path / "auto.wav").read_bytes() == b"process"


@pytest.mark.parametrize("endpoint_silent", [False, True])
def test_auto_never_swaps_a_silent_process_capture_for_the_desktop_mix(tmp_path, monkeypatch, endpoint_silent):
    # Regression: an audible endpoint (browser tabs, system sounds) must not replace FL's own silence.
    fakes = _Loopbacks(monkeypatch, endpoint_silent=endpoint_silent)
    out = live_audio.capture_live(1.0, output_path=tmp_path / "auto.wav", backend="auto")
    assert fakes.endpoint_calls == []
    assert out["backend"] == "wasapi_process_loopback" and out["isolated"] is True
    assert (tmp_path / "auto.wav").read_bytes() == b"process"


def test_auto_keeps_a_silent_process_capture_in_the_temporary_file(monkeypatch):
    fakes = _Loopbacks(monkeypatch)
    out = live_audio.capture_live(1.0, backend="auto")
    target = Path(out["path"])
    try:
        assert out["temporary"] is True and out["silent_capture"] is True and out["isolated"] is True
        assert target.read_bytes() == b"process" and target == fakes.process_calls[0][1]
        assert fakes.endpoint_calls == []
    finally:
        target.unlink(missing_ok=True)


def test_auto_does_not_retry_an_audible_process_capture(tmp_path, monkeypatch):
    fakes = _Loopbacks(monkeypatch, process_silent=False)
    out = live_audio.capture_live(1.0, output_path=tmp_path / "auto.wav", backend="auto")
    assert out["backend"] == "wasapi_process_loopback" and out["silent_capture"] is False
    assert out["isolated"] is True
    assert "fallback_from" not in out and "hint" not in out
    assert fakes.endpoint_calls == []


def test_auto_falls_back_to_the_endpoint_only_when_the_process_capture_fails(tmp_path, monkeypatch):
    fakes = _Loopbacks(monkeypatch)

    def broken(*_a, **_k):
        raise OSError("activation failed")

    monkeypatch.setattr(wpl, "capture_windows_process_loopback", broken)
    out = live_audio.capture_live(1.0, output_path=tmp_path / "auto.wav", backend="auto")
    assert out["backend"] == "wasapi" and out["process_loopback_error"] == "OSError: activation failed"
    assert "isolated" not in out
    assert len(fakes.endpoint_calls) == 1


def test_explicit_process_backend_reports_silence_without_an_endpoint_retry(tmp_path, monkeypatch):
    fakes = _Loopbacks(monkeypatch)
    out = live_audio.capture_live(1.0, output_path=tmp_path / "p.wav", backend="wasapi_process")
    assert out["backend"] == "wasapi_process_loopback" and out["silent_capture"] is True
    assert out["isolated"] is True
    assert out["hint"].startswith("Captured digital silence") and "fallback_from" not in out
    assert fakes.endpoint_calls == []


@pytest.mark.parametrize("device", ["Speakers (Realtek)", "43a1", "", "-5", True, 4321.0, 0, -5])
def test_process_backend_rejects_a_device_that_is_not_a_pid(tmp_path, monkeypatch, device):
    fakes = _Loopbacks(monkeypatch)
    with pytest.raises(ValueError, match="integer PID"):
        live_audio.capture_live(1.0, output_path=tmp_path / "p.wav", backend="wasapi_process", device=device)
    assert fakes.process_calls == [] and fakes.endpoint_calls == []
    assert not (tmp_path / "p.wav").exists()


@pytest.mark.parametrize(("device", "pid"), [(None, None), (777, 777), ("4321", 4321), (" 4321 ", 4321)])
def test_process_backend_accepts_an_int_or_digit_string_pid(tmp_path, monkeypatch, device, pid):
    fakes = _Loopbacks(monkeypatch)
    out = live_audio.capture_live(1.0, output_path=tmp_path / "p.wav", backend="wasapi_process", device=device)
    assert fakes.process_calls[-1][2] == pid and out["isolated"] is True


def test_audio_capture_live_tool_passes_a_pid_string_to_the_process_backend(tmp_path, monkeypatch):
    # R3-L1: MCP clients send `device` as a string; the tool must not reject a numeric PID.
    seen = []

    def fake_capture(seconds, output_path=None, backend="auto", device=None):
        seen.append((backend, device))
        created = _write_sine(tmp_path / f"cap{len(seen)}.wav", 440.0, seconds=0.3)
        return {"ok": True, "backend": "wasapi_process_loopback", "path": str(created), "silent_capture": False,
                "temporary": output_path is None}

    monkeypatch.setattr(live_audio, "capture_live", fake_capture)
    reg = Registrar()
    audio_tools.register(reg)
    for device in ("4321", 4321):
        res = reg.tools["audio_capture_live"](seconds=1.0, backend="wasapi_process", device=device, analyze=False)
        assert res["ok"]
    assert seen == [("wasapi_process", "4321"), ("wasapi_process", 4321)]


# --- WASAPI process loopback limits (R3-L3) and activation timeout (R3-L2) --------


@pytest.mark.parametrize("seconds", [60.5, 61.0, 3600.0, 0.01])
def test_process_loopback_caps_the_capture_length(tmp_path, monkeypatch, seconds):
    # Rejected before any COM work (or Windows-only call) happens.
    monkeypatch.setattr(wpl, "_activate_process_loopback_client",
                        lambda *_a, **_k: pytest.fail("COM activation must not run"))
    with pytest.raises(ValueError, match="between 0.05 and 60"):
        wpl.capture_windows_process_loopback(seconds, tmp_path / "x.wav", pid=1234)
    assert wpl.MAX_CAPTURE_SECONDS == 60.0
    assert not (tmp_path / "x.wav").exists()


@pytest.mark.skipif(sys.platform != "win32", reason="ctypes COM thunks need Windows")
def test_activation_timeout_releases_the_operation_and_keeps_only_the_handler(monkeypatch):
    import ctypes

    released: list[int] = []
    monkeypatch.setattr(wpl, "_ACTIVE_HANDLERS", set())
    monkeypatch.setattr(wpl, "_release", lambda ptr: released.append(ptr) if ptr else None)
    pinned = []

    class _FakeActivate:
        restype = argtypes = None

        def __call__(self, _device, _iid, _pv, handler_ptr, op_out):
            [handler] = wpl._ACTIVE_HANDLERS
            assert handler.pointer == handler_ptr
            handler._vtbl.AddRef(handler.pointer)  # COM keeps the handler while in flight
            pinned.append(handler)
            op_out._obj.value = 0xABC  # the async operation COM hands back
            return 0  # S_OK; the completion never fires

    class _FakeMmdevapi:
        ActivateAudioInterfaceAsync = _FakeActivate()

    real_windll = ctypes.WinDLL

    def fake_windll(name, *a, **k):
        return _FakeMmdevapi() if name == "mmdevapi" else real_windll(name, *a, **k)

    monkeypatch.setattr(wpl.ctypes, "WinDLL", fake_windll)
    with pytest.raises(TimeoutError, match="did not complete within 10 ms"):
        wpl._activate_process_loopback_client(1234, timeout_ms=10)
    [handler] = pinned
    # R3-L2: our operation reference is dropped at once, not deferred to the handler's last Release.
    assert released == [0xABC]
    assert handler._deferred_op_ptr == 0
    assert handler in wpl._ACTIVE_HANDLERS and handler.event  # only the handler stays pinned for COM
    # COM's final Release finalizes the handler without releasing the operation a second time.
    handler._vtbl.Release(handler.pointer)
    assert handler not in wpl._ACTIVE_HANDLERS and handler.event is None
    assert released == [0xABC]


def test_mixer_listen_capture_timeout_raises_cleanly(tmp_path, monkeypatch):
    import pytest

    def hanging_capture(seconds, output_path=None, backend=None, device=None):
        import threading

        threading.Event().wait(8)  # simulate a stuck WASAPI wait

    client = _CalibrationClient()
    monkeypatch.setattr(mixer_tools, "get_client", lambda: client)
    monkeypatch.setattr(mixer_tools.time, "sleep", lambda s: None)
    monkeypatch.setattr(mixer_tools, "METER_SETTLE", 0.0)
    monkeypatch.setattr(mixer_tools, "PEAK_SAMPLE_INTERVAL", 0.0)
    monkeypatch.setattr(live_audio, "capture_live", hanging_capture)
    monkeypatch.setattr(mixer_tools, "CAPTURE_JOIN_TIMEOUT", 0.2)
    reg = Registrar()
    mixer_tools.register(reg)
    with pytest.raises(TimeoutError, match="did not finish within the"):
        reg.tools["mixer_listen"](seconds=1.0)


def test_mixer_listen_silent_native_meter_marks_uncalibrated(tmp_path, monkeypatch):

    # Native Master silent while the capture holds audio (e.g. desktop
    # loopback catching other apps): the offset is not computable and the
    # capture must be marked untrusted.
    wav = _write_sine(tmp_path / "cal_silent.wav", 440.0, seconds=0.5)
    client = _CalibrationClient()
    monkeypatch.setattr(mixer_tools, "get_client", lambda: client)
    monkeypatch.setattr(mixer_tools.time, "sleep", lambda s: None)
    monkeypatch.setattr(mixer_tools, "METER_SETTLE", 0.0)
    monkeypatch.setattr(mixer_tools, "PEAK_SAMPLE_INTERVAL", 0.0)

    def fake_capture(seconds, output_path=None, backend=None, device=None):
        import threading

        threading.Event().wait(0.05)
        return {"ok": True, "path": str(wav), "silent_capture": False}

    monkeypatch.setattr(live_audio, "capture_live", fake_capture)
    # Serve a silent native meter (no tracks entries at all).
    def silent_call(action, **p):
        client.calls.append(action)
        if action == "transport.status":
            return {"is_playing": False, "is_recording": False, "position_ticks": 0, "loop_mode": "pattern"}
        if action == "mixer.peaks":
            return {"tracks": []}
        return {"ok": True}
    monkeypatch.setattr(client, "call", silent_call)
    monkeypatch.setattr(loudness, "report", lambda *a, **kw: {
        "integrated_lufs": -12.0, "true_peak_dbtp": -5.9, "flags": []})
    reg = Registrar()
    mixer_tools.register(reg)
    result = reg.tools["mixer_listen"](seconds=1.0)
    cal = result["calibration"]
    assert cal["capture_trusted"] is False
    assert "cannot be computed" in cal["note"]


def test_mixer_listen_capture_failure_reraises_and_restores_transport(tmp_path, monkeypatch):
    import pytest

    def failing_capture(seconds, output_path=None, backend=None, device=None):
        import threading

        threading.Event().wait(0.05)
        raise RuntimeError("device busy")

    client = _CalibrationClient()
    monkeypatch.setattr(mixer_tools, "get_client", lambda: client)
    monkeypatch.setattr(mixer_tools.time, "sleep", lambda _s: None)
    monkeypatch.setattr(mixer_tools, "METER_SETTLE", 0.0)
    monkeypatch.setattr(mixer_tools, "PEAK_SAMPLE_INTERVAL", 0.0)
    monkeypatch.setattr(live_audio, "capture_live", failing_capture)
    reg = Registrar()
    mixer_tools.register(reg)
    with pytest.raises(RuntimeError, match="device busy"):
        reg.tools["mixer_listen"](seconds=1.0)
    assert "transport.start" in client.calls and "transport.stop" in client.calls


def test_mixer_listen_silent_capture_yields_untrusted_calibration(tmp_path, monkeypatch):
    wav = _write_sine(tmp_path / "cal_sil.wav", 440.0, seconds=0.5)
    listen, _client = _register_calibrated(monkeypatch, wav, true_peak_dbtp=None, integrated_lufs=None)
    result = listen(seconds=1.0)
    cal = result["calibration"]
    assert cal["capture_trusted"] is False
    assert "silent" in cal["note"]
    assert "capture_offset_db" not in cal
    assert "corrected_integrated_lufs" not in cal


def test_mixer_listen_meter_poll_failure_stays_untrusted(tmp_path, monkeypatch):
    from fl_studio_mcp.protocol import RPCError

    wav = _write_sine(tmp_path / "cal_poll.wav", 440.0, seconds=0.5)
    client = _CalibrationClient()
    monkeypatch.setattr(mixer_tools, "get_client", lambda: client)
    monkeypatch.setattr(mixer_tools.time, "sleep", lambda _s: None)
    monkeypatch.setattr(mixer_tools, "METER_SETTLE", 0.0)
    monkeypatch.setattr(mixer_tools, "PEAK_SAMPLE_INTERVAL", 0.0)

    def failing_poll(action, **p):
        client.calls.append(action)
        if action == "mixer.peaks":
            raise RPCError("mixer.peaks", "bridge busy")
        if action == "transport.status":
            return {"is_playing": False, "is_recording": False, "position_ticks": 0, "loop_mode": "pattern"}
        return {"ok": True}

    monkeypatch.setattr(client, "call", failing_poll)

    def fake_capture(seconds, output_path=None, backend=None, device=None):
        import threading

        threading.Event().wait(0.05)
        return {"ok": True, "path": str(wav), "silent_capture": False}

    monkeypatch.setattr(live_audio, "capture_live", fake_capture)
    monkeypatch.setattr(loudness, "report", lambda *a, **kw: {
        "integrated_lufs": -12.0, "true_peak_dbtp": -5.9, "flags": []})
    reg = Registrar()
    mixer_tools.register(reg)
    result = reg.tools["mixer_listen"](seconds=1.0)
    cal = result["calibration"]
    assert cal["capture_trusted"] is False
    assert cal["native_master_samples"] == 0


def test_mixer_listen_without_calibration_skips_meter_and_the_block(tmp_path, monkeypatch):
    wav = _write_sine(tmp_path / "cal_off.wav", 440.0, seconds=0.5)
    client = _CalibrationClient()
    monkeypatch.setattr(mixer_tools, "get_client", lambda: client)
    monkeypatch.setattr(mixer_tools.time, "sleep", lambda _s: None)
    monkeypatch.setattr(live_audio, "capture_live", lambda seconds, output_path=None,
                        backend=None, device=None: {"ok": True, "path": str(wav),
                                                    "silent_capture": False})
    monkeypatch.setattr(loudness, "report", lambda *a, **kw: {
        "integrated_lufs": -12.0, "true_peak_dbtp": -5.9, "flags": []})
    reg = Registrar()
    mixer_tools.register(reg)
    result = reg.tools["mixer_listen"](seconds=1.0, calibrate=False)
    assert "calibration" not in result
    assert "mixer.peaks" not in client.calls


def test_endpoint_volume_snapshot_survives_com_failure(monkeypatch):
    from fl_studio_mcp import live_audio as la

    def boom():
        raise OSError("no COM")

    monkeypatch.setattr(la, "_create_enumerator", boom)
    assert la.endpoint_volume_snapshot() is None


def test_mixer_listen_section_restore_failure_is_triaged(tmp_path, monkeypatch):

    # A _section restore that fails after a good capture (bridge died during
    # cleanup) must surface section_restore_error without discarding the
    # capture or leaking its temp WAV (round-4 regression: the triage was
    # structurally dead code and the capture was discarded).
    wav = _write_sine(tmp_path / "cal_restore.wav", 440.0, seconds=0.5)
    client = _CalibrationClient()
    monkeypatch.setattr(mixer_tools, "get_client", lambda: client)
    monkeypatch.setattr(mixer_tools.time, "sleep", lambda _s: None)
    monkeypatch.setattr(mixer_tools, "METER_SETTLE", 0.0)
    monkeypatch.setattr(mixer_tools, "PEAK_SAMPLE_INTERVAL", 0.0)

    real_call = client.call

    def flaky_call(action, **p):
        # serve the full section-entry reads, then fail only the section-restore
        # setPosition (after the capture finished)
        if action == "arrangement.selectionStatus":
            return {"can_set": True, "active": False, "start_tick": 0,
                    "end_tick": 4 * 96, "ticks_per_bar": 384}
        if action == "arrangement.setSelection":
            return {"ok": True, "active": True}
        if action == "transport.setPosition" and client.calls.count("transport.setPosition") >= 1:
            raise RPCError("transport.setPosition", "bridge died")
        return real_call(action, **p)

    monkeypatch.setattr(client, "call", flaky_call)

    def fake_capture(seconds, output_path=None, backend=None, device=None):
        import time

        time.sleep(0.05)  # real capture duration; portable (no windll on CI)
        return {"ok": True, "path": str(wav), "silent_capture": False}

    monkeypatch.setattr(live_audio, "capture_live", fake_capture)
    monkeypatch.setattr(loudness, "report", lambda *a, **kw: {
        "integrated_lufs": -12.0, "true_peak_dbtp": -5.9, "flags": []})
    reg = Registrar()
    mixer_tools.register(reg)
    result = reg.tools["mixer_listen"](seconds=1.0, start_bar=1, end_bar=2)
    assert result["ok"] is True
    assert "section_restore_error" in result
    assert result["capture"]["path"] == str(wav)  # capture preserved, not discarded
