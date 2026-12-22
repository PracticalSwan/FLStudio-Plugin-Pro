"""Fail-to-pass regression tests for the 2026-12-23 audit-fix loop.

Covers the findings that shipped: preset-index compaction (P1-1), the
resolveParamTarget restore gap (P1-2), the newest_binding crash on non-object
JSON (P2-1), extensible-WAV fade/stretch (P2-2), the flmcp stop false success
on access-denied (P2-3), the cross-process destination race (P2-4), the P3
quick wins (taskkill empty flag, unique config temp, tunnel-id validation,
step-cap pre-check, userinfo refusal), and the derived live strings (server
instructions + fl_list_toolsets text) that had drifted to 14/255.
"""
from __future__ import annotations

import json
import os
import struct
import time
from pathlib import Path

import pytest
from anyio import run

TUNNEL_ID = "tunnel_" + "a" * 32


# ---------------------------------------------------------------------------
# P1-1 + orchestration: plugin_load_preset stays index-aligned and pins the
# exact call order (undo checkpoint BEFORE stepping, fresh verification after).
# ---------------------------------------------------------------------------


class _FakeClient:
    def __init__(self):
        self.calls: list[tuple[str, dict]] = []

    def call(self, action: str, **kwargs):
        self.calls.append((action, kwargs))
        if action == "plugins.presetNames":
            return {"count": 3,
                    "names": [{"index": 0, "name": "Clean"}, {"index": 2, "name": "Crunch"}],
                    "errors": [{"index": 1, "error": "getName refused"}]}
        if action == "plugins.paramFingerprint":
            moved = any(a == "plugins.stepPreset" for a, _ in self.calls)
            return {"count": 3, "values": [0.5, 0.2, 0.8] if moved else [0.1, 0.2, 0.3]}
        return {"ok": True}


async def _load_preset(monkeypatch, fake: _FakeClient) -> object:
    from mcp.client import Client

    from fl_studio_mcp.server import build_app
    import fl_studio_mcp.tools.plugins as plugins_tool

    monkeypatch.setenv("FLMCP_TOOLSETS", "all")  # flat plugin tools are not compact routers
    monkeypatch.setattr(plugins_tool, "get_client", lambda: fake)
    async with Client(build_app()) as client:
        return await client.call_tool("plugin_load_preset", {
            "index": 0, "name": "Crunch", "anchor_name": "Clean", "location": "channel"})


async def _load_preset_far(monkeypatch, fake: _FakeClient) -> object:
    from mcp.client import Client

    from fl_studio_mcp.server import build_app
    import fl_studio_mcp.tools.plugins as plugins_tool

    monkeypatch.setenv("FLMCP_TOOLSETS", "all")
    monkeypatch.setattr(plugins_tool, "get_client", lambda: fake)
    async with Client(build_app()) as client:
        return await client.call_tool("plugin_load_preset", {
            "index": 0, "name": "Far", "anchor_name": "Init", "location": "channel"})


def test_load_preset_resolves_true_index_when_enumeration_has_error_slots(monkeypatch):
    # A plugin with 3 presets where index 1 refuses getName: the old wrapper
    # compacted the names, resolved "Crunch" to compacted index 1 and stepped
    # ONTO the erroring preset with a success receipt.
    fake = _FakeClient()
    result = run(_load_preset, monkeypatch, fake)
    assert not result.is_error, result.content[0].text
    payload = json.loads(result.content[0].text)
    assert payload["preset_index"] == 2  # true index of "Crunch", not the compacted 1
    assert payload["enumeration_errors"] == [{"index": 1, "error": "getName refused"}]
    assert payload["changed"] is True


def test_load_preset_call_order_checkpoints_undo_before_stepping(monkeypatch):
    fake = _FakeClient()
    run(_load_preset, monkeypatch, fake)
    order = [action for action, _ in fake.calls]
    assert order == ["plugins.presetNames", "plugins.paramFingerprint", "project.saveUndo",
                     "plugins.stepPreset", "plugins.paramFingerprint"]


def test_load_preset_refuses_over_cap_steps_before_any_state_change(monkeypatch):
    fake = _FakeClient()

    def wide_names(action: str, **kwargs):
        fake.calls.append((action, kwargs))
        if action == "plugins.presetNames":
            # 300 forward beats 300 backward; the tie goes forward -> 300 > the
            # 256-step dispatch cap.
            return {"count": 600,
                    "names": [{"index": 0, "name": "Init"}, {"index": 300, "name": "Far"}],
                    "errors": []}
        return {"ok": True}

    fake.call = wide_names  # type: ignore[method-assign]
    result = run(_load_preset_far, monkeypatch, fake)
    assert result.is_error
    assert "256" in result.content[0].text
    assert "project.saveUndo" not in [action for action, _ in fake.calls]


# ---------------------------------------------------------------------------
# P1-2: resolveParamTarget restores the original value even when the display
# read raises mid-bisection, and reports the restore honestly on success.
# ---------------------------------------------------------------------------


class _DisplayPlugin:
    def __init__(self, fail_read: bool = False, static_text: str | None = None):
        self.set_calls: list[float] = []
        self.fail_read = fail_read
        self.static_text = static_text

    def getParamValue(self, *args):
        return 0.25

    def setParamValue(self, value, *args):
        self.set_calls.append(value)

    def getParamValueString(self, *args):
        if self.fail_read:
            raise TypeError("getParamValueString() takes 4 positional arguments")
        if self.static_text is not None:
            return self.static_text
        current = self.set_calls[-1] if self.set_calls else 0.25
        return f"{current * 100:.0f}%"


def _resolve_handler(monkeypatch, plugin: _DisplayPlugin, target: str):
    import fl_bridge.device_FLStudioMCP as bridge

    monkeypatch.setattr(bridge, "plugins", plugin)
    monkeypatch.setattr(bridge, "_plugin_target", lambda p: ((0, -1, 0), None))
    monkeypatch.setattr(bridge, "_param_display_unit", lambda *a: "%")
    return bridge._HANDLERS["plugins.resolveParamTarget"]({"param": 0, "target": target})


def test_resolve_param_target_restores_original_when_display_read_raises(monkeypatch):
    plugin = _DisplayPlugin(fail_read=True)
    with pytest.raises(TypeError):
        _resolve_handler(monkeypatch, plugin, "50%")
    assert plugin.set_calls[-1] == 0.25  # the finally-restore ran


def test_resolve_param_target_reports_restored_on_success(monkeypatch):
    result = _resolve_handler(monkeypatch, _DisplayPlugin(), "50%")
    assert result.get("value") is not None  # a resolution came back
    assert result["restored"] is True
    assert result["restored_to"] == 0.25


def test_resolve_param_target_honestly_refuses_stepped_parameters(monkeypatch):
    plugin = _DisplayPlugin(static_text="Stepped")  # same text at every position
    result = _resolve_handler(monkeypatch, plugin, "50%")
    assert result["ok"] is False
    assert "Stepped parameters cannot resolve" in result["hint"]


# ---------------------------------------------------------------------------
# P2-1: newest_binding skips valid-JSON non-object records instead of crashing.
# ---------------------------------------------------------------------------


def test_newest_binding_skips_non_object_binding_records(tmp_path, monkeypatch):
    import fl_studio_mcp.startup as startup

    runs = tmp_path / "tunnel-runs"
    good = runs / TUNNEL_ID / "run-2" / "operator-target-binding.json"
    good.parent.mkdir(parents=True)
    good.write_text(json.dumps({"timestamp": 111, "project_fingerprint": {"ppq": 96}}),
                    encoding="utf-8")
    bad = runs / TUNNEL_ID / "run-1" / "operator-target-binding.json"
    bad.parent.mkdir(parents=True)
    bad.write_text("[]", encoding="utf-8")  # valid JSON, wrong root type
    monkeypatch.setattr(startup, "_RUNS", runs)
    binding = startup.newest_binding(TUNNEL_ID)
    assert binding == {"timestamp": 111, "project_fingerprint": {"ppq": 96}}


# ---------------------------------------------------------------------------
# P2-2: WAVE_FORMAT_EXTENSIBLE WAVs fade and stretch like their effective tag.
# ---------------------------------------------------------------------------

def _extensible_wav(path: Path, bits: int, ieee_float: bool, seconds: float = 0.1,
                    rate: int = 8000) -> None:
    frames = int(rate * seconds)
    frame_bytes = bits // 8
    fmt = struct.pack("<HHIIHH", 0xFFFE, 1, rate, rate * frame_bytes, frame_bytes, bits)
    fmt += struct.pack("<HH", 22, bits)  # cbSize, wValidBitsPerSample
    fmt += struct.pack("<I", 4)  # dwChannelMask: mono
    # KSDK subformat GUID: {00000001/03-0000-0010-8000-00AA00389B71}; the
    # validator reads the effective tag from the GUID's first little-endian H.
    fmt += struct.pack("<HHHH", 3 if ieee_float else 1, 0, 0, 0x0010)
    fmt += b"\x80\x00\x00\xaa\x00\x38\x9b\x71"
    payload = b"\x00" * (frames * frame_bytes)
    riff = (b"RIFF" + struct.pack("<I", 4 + (8 + 40) + (8 + len(payload))) + b"WAVE"
            + b"fmt " + struct.pack("<I", 40) + fmt
            + b"data" + struct.pack("<I", len(payload)) + payload)
    path.write_bytes(riff)


def test_fade_accepts_extensible_int16_wav(tmp_path):
    from fl_studio_mcp.sample_io import fade_sample, validate_sample

    src = tmp_path / "ext16.wav"
    _extensible_wav(src, bits=16, ieee_float=False)
    assert validate_sample(src)["format"] == "wav"  # validate itself must accept extensible
    result = fade_sample(src, fade_in=0.05)
    assert Path(result["output_path"]).is_file()
    assert validate_sample(result["output_path"])["format"] == "wav"


def test_stretch_keeps_float_subtype_for_extensible_float_wav(tmp_path):
    import soundfile as sf

    from fl_studio_mcp.sample_io import stretch_sample

    src = tmp_path / "extf32.wav"
    _extensible_wav(src, bits=32, ieee_float=True)
    result = stretch_sample(src, rate=2.0)
    info = sf.info(result["output_path"])
    assert info.subtype == "FLOAT"  # the old code rewrote it as PCM_32


# ---------------------------------------------------------------------------
# P2-3: flmcp stop refuses (instead of reporting success) when the pid cannot
# be queried due to access denied, and the graceful taskkill carries no empty flag.
# ---------------------------------------------------------------------------


def _stop_fixture(tmp_path, monkeypatch, pid: int = 424242):
    import fl_studio_mcp.startup as startup

    runs = tmp_path / "tunnel-runs"
    pid_file = runs / TUNNEL_ID / "run-1" / "runtime.pid"
    pid_file.parent.mkdir(parents=True)
    pid_file.write_text(str(pid), encoding="ascii")
    monkeypatch.setattr(startup, "_RUNS", runs)
    return startup


def test_stop_refuses_when_pid_query_is_access_denied(tmp_path, monkeypatch):
    startup = _stop_fixture(tmp_path, monkeypatch)
    monkeypatch.setattr(startup, "_process_image_name", lambda pid: None)
    monkeypatch.setattr(startup, "_open_process_error", lambda pid: 5)  # ERROR_ACCESS_DENIED
    with pytest.raises(startup.StartError, match="Access denied"):
        startup.stop({"tunnel_id": TUNNEL_ID})


def test_stop_reports_stale_locator_when_pid_query_fails_otherwise(tmp_path, monkeypatch):
    startup = _stop_fixture(tmp_path, monkeypatch)
    monkeypatch.setattr(startup, "_process_image_name", lambda pid: None)
    monkeypatch.setattr(startup, "_open_process_error", lambda pid: 87)  # invalid parameter
    assert startup.stop({"tunnel_id": TUNNEL_ID}) == 0


def test_stop_graceful_taskkill_has_no_empty_flag(tmp_path, monkeypatch):
    startup = _stop_fixture(tmp_path, monkeypatch)
    monkeypatch.setattr(startup, "_process_image_name", lambda pid: "tunnel-client.exe")
    taskkill_calls: list[list[str]] = []

    def fake_run(argv, **kwargs):
        taskkill_calls.append(list(argv))
        class _Done:  # minimal CompletedProcess stand-in
            returncode = 0
        return _Done()

    monkeypatch.setattr(startup.subprocess, "run", fake_run)

    # The process dies right after the graceful request.
    states = ["tunnel-client.exe", None]
    monkeypatch.setattr(startup, "_process_image_name",
                        lambda pid: states.pop(0) if states else None)
    assert startup.stop({"tunnel_id": TUNNEL_ID}) == 0
    assert taskkill_calls == [["taskkill", "/PID", "424242"]]


# ---------------------------------------------------------------------------
# P2-4: the destination lock is exclusive and steals stale locks.
# ---------------------------------------------------------------------------


def test_destination_lock_is_exclusive_and_steals_stale(tmp_path):
    from fl_studio_mcp.sample_io import destination_lock

    dest = tmp_path / "kick.wav"
    with destination_lock(dest, wait_seconds=0.2):
        with pytest.raises(ValueError, match="busy"):
            with destination_lock(dest, wait_seconds=0.2):
                pass
    assert not (tmp_path / "kick.wav.lock").exists()  # released cleanly
    stale = tmp_path / "kick.wav.lock"
    stale.write_bytes(b"")
    old = time.time() - 120
    os.utime(stale, (old, old))
    with destination_lock(dest, wait_seconds=0.2):
        pass  # stolen instead of refusing
    assert not stale.exists()


# ---------------------------------------------------------------------------
# P3 quick wins: unique config temp, tunnel-id validation, userinfo refusal.
# ---------------------------------------------------------------------------


def test_save_config_uses_unique_temp_names(tmp_path, monkeypatch):
    import fl_studio_mcp.startup as startup

    target = tmp_path / "config.json"
    seen_tmps: list[str] = []
    real_replace = os.replace

    def spy_replace(src, dst):
        seen_tmps.append(str(src))
        return real_replace(src, dst)

    monkeypatch.setattr(startup.os, "replace", spy_replace)
    startup.save_config(target, {"client": "a.exe", "tunnel_id": TUNNEL_ID})
    startup.save_config(target, {"client": "b.exe", "tunnel_id": TUNNEL_ID})
    assert len(set(seen_tmps)) == 2  # never the same fixed temp path
    assert json.loads(target.read_text(encoding="utf-8"))["client"] == "b.exe"
    assert not [p.name for p in tmp_path.iterdir() if p.name.endswith(".tmp")]


def test_start_launch_refuses_invalid_tunnel_id(tmp_path, monkeypatch):
    import fl_studio_mcp.startup as startup

    monkeypatch.setattr(startup, "regular_path", lambda p: p)
    with pytest.raises(startup.StartError, match="valid tunnel identity"):
        startup.launch({"client": str(tmp_path / "tunnel-client.exe"),
                        "tunnel_id": "not-a-tunnel-id"}, {"ping": {}}, approve=True)


def test_source_prefix_refuses_userinfo():
    from fl_studio_mcp.sample_download import _validate_entry

    with pytest.raises(ValueError, match="userinfo"):
        _validate_entry({"url_prefix": "https://user:token@example.org/pack",
                         "license": "CC0"}, "config")


# ---------------------------------------------------------------------------
# Derived live strings: the server instructions and fl_list_toolsets output
# must track the live registry (they shipped as 14/255 after Batch 08).
# ---------------------------------------------------------------------------


def test_server_instructions_derive_from_registry(monkeypatch):
    monkeypatch.setenv("FLMCP_TOOLSETS", "compact")
    from fl_studio_mcp.server import build_app

    text = build_app()._lowlevel_server.instructions
    assert "fl_samples" in text
    assert "15 tools" in text and "11 domain routers" in text
    assert "266 capabilities" in text
    assert "14 tools" not in text and "255 capabilities" not in text


def test_fl_list_toolsets_strings_derive_from_registry(monkeypatch):
    monkeypatch.setenv("FLMCP_TOOLSETS", "compact")
    from mcp.client import Client

    from fl_studio_mcp.server import build_app

    async def exercise():
        async with Client(build_app()) as client:
            info = await client.call_tool("fl_list_toolsets", {})
            assert not info.is_error
            return json.loads(info.content[0].text)

    listing = run(exercise)
    assert "11 domain router tools + 4 discovery tools = 15 tools" in listing["presets"]["compact"]
    assert "266 individual typed tools" in listing["presets"]["all"]
    assert "11 domain routers + 4 discovery tools = 15 tools" in listing["configuration"]


def test_pagination_bounds_reject_out_of_range_pages(monkeypatch):
    monkeypatch.setenv("FLMCP_TOOLSETS", "all")
    from mcp.client import Client

    from fl_studio_mcp.server import build_app

    async def exercise():
        async with Client(build_app()) as client:
            zero = await client.call_tool("plugin_describe_params",
                                          {"index": 0, "limit": 0})
            big = await client.call_tool("plugin_list_presets",
                                         {"index": 0, "limit": 5000, "offset": -1})
            return zero.is_error, big.is_error

    zero_bad, big_bad = run(exercise)
    assert zero_bad and big_bad
