"""Tool-layer integration for the Batch 08 sample tools (validate, import+attach, refusals).

The sample_io/sample_download modules carry their own unit suites; this file pins the
MCP wiring: argument names, attach assembly through the tool schema, and the
fail-closed download refusal as an MCP client actually sees it.
"""
from __future__ import annotations

import json
import math
import struct
import wave
from pathlib import Path

from anyio import run

from fl_studio_mcp.server import build_app


def _sine_wav(path: Path, seconds: float = 0.05, rate: int = 22050) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        frames = int(rate * seconds)
        w.writeframes(b"".join(
            struct.pack("<h", int(12000 * math.sin(2 * 3.14159 * 440 * i / rate)))
            for i in range(frames)))


def _make_project(tmp_path: Path) -> Path:
    from fl_studio_mcp import flp_builder

    project = tmp_path / "Song.flp"
    flp_builder.build_flp(project, ppq=96, title="Samples", dry_run=False,
                          channels=[{"name": "Kick", "kind": "sampler", "mixer_track": 1}],
                          patterns=[{"index": 1, "name": "Drums", "notes": [
                              {"channel": 0, "midi": 60, "start_bar": 0.0,
                               "length_bars": 0.25}]}])
    return project


async def _exercise(tmp_path: Path) -> dict:
    from mcp.client import Client

    wav = tmp_path / "tone.wav"
    _sine_wav(wav)
    project = _make_project(tmp_path)
    seen: dict = {}

    async with Client(build_app()) as client:
        info = await client.call_tool("sample_validate", {"path": str(wav)})
        assert not info.is_error, info.content[0].text
        seen["validate"] = json.loads(info.content[0].text)

        imported = await client.call_tool("sample_import", {
            "path": str(wav), "user_data_dir": str(tmp_path / "udata"),
            "attach_flp_path": str(project), "attach_channel_name": "Tone",
            "attach_output_path": str(tmp_path / "Song.attached.flp")})
        assert not imported.is_error, imported.content[0].text
        seen["import"] = json.loads(imported.content[0].text)

        bad = await client.call_tool("sample_download", {"url": "https://example.org/nope.wav"})
        seen["download_refusal_is_error"] = bad.is_error
        seen["download_refusal_text"] = bad.content[0].text[:200]
    return seen


def test_sample_tools_end_to_end(tmp_path, monkeypatch):
    monkeypatch.setenv("FLMCP_TOOLSETS", "all")  # flat sample tools are not in the compact routers
    seen = run(_exercise, tmp_path)
    info = seen["validate"]
    assert info["format"] == "wav" and info["size_bytes"] == (tmp_path / "tone.wav").stat().st_size
    imported = seen["import"]
    assert imported["ok"] is True and Path(imported["destination_path"]).is_file()
    assert Path(imported["sidecar_path"]).is_file()
    # The attach verified the managed copy into the enriched project (shape as shipped).
    attach = imported["attach"]
    assert attach["verified"] is True and attach["audit_found_samples"] >= 1
    refusal = seen["download_refusal_text"].lower()
    assert seen["download_refusal_is_error"] or \
        "no approved" in refusal or "not approved" in refusal or "refus" in refusal


def test_import_attaches_and_provenance_offline(tmp_path):
    from fl_studio_mcp import flp_parser
    from fl_studio_mcp.sample_io import import_sample

    wav = tmp_path / "tone.wav"
    _sine_wav(wav)
    project = _make_project(tmp_path)
    result = import_sample(wav, user_data_dir=tmp_path / "udata",
                           attach={"flp_path": str(project), "channel_name": "Tone",
                                   "mixer_track": 1, "kind": "sampler",
                                   "output_path": str(tmp_path / "Song.attached.flp")})
    sidecar = Path(result["sidecar_path"])
    assert sidecar.is_file()
    provenance = json.loads(sidecar.read_text(encoding="utf-8"))
    assert provenance["sha256"] == result["sha256"]
    assert result["attach"]["verified"] is True
    parsed = flp_parser.inspect_flp(Path(result["attach"]["flp_output_path"]))
    channels = parsed.get("channels") or parsed.get("channel_list") or []
    sample_paths = [c.get("sample_path") for c in channels if c.get("sample_path")]
    assert str(result["destination_path"]) in sample_paths or         result["destination_path"] in sample_paths
