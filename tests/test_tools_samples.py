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
    # Sandbox the per-user data dir so the refusal wording does not depend on
    # this machine's real sample-source allowlist.
    monkeypatch.setenv("FLMCP_USER_DATA_DIR", str(tmp_path / "udata"))
    seen = run(_exercise, tmp_path)
    info = seen["validate"]
    assert info["format"] == "wav" and info["size_bytes"] == (tmp_path / "tone.wav").stat().st_size
    imported = seen["import"]
    assert imported["ok"] is True and Path(imported["destination_path"]).is_file()
    assert Path(imported["sidecar_path"]).is_file()
    # The attach verified the managed copy into the enriched project (shape as shipped).
    attach = imported["attach"]
    assert attach["verified"] is True and attach["audit_found_samples"] >= 1
    # Fail-closed download: the result MUST be an MCP error whose text names the
    # approved-source policy -- either "not approved by the sample source
    # allowlist" (a nonempty local allowlist) or the empty-allowlist refusal.
    assert seen["download_refusal_is_error"] is True
    refusal = seen["download_refusal_text"].lower()
    assert ("not approved" in refusal or "approve_source" in refusal
            or "allowlist is empty" in refusal)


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


def test_fl_samples_router_dispatch_validate_help_and_unknown_action(tmp_path, monkeypatch):
    # Default compact surface: fl_samples dispatches `validate` to the real
    # sample_validate result, `help` lists the six sample actions, and an
    # unknown action fails with the valid-action set named.
    monkeypatch.delenv("FLMCP_TOOLSETS", raising=False)
    monkeypatch.delenv("FLMCP_DISABLE_TOOLS", raising=False)
    wav = tmp_path / "tone.wav"
    _sine_wav(wav)

    async def exercise():
        from mcp.client import Client

        async with Client(build_app()) as client:
            names = {t.name for t in (await client.list_tools()).tools}
            assert "fl_samples" in names and "sample_validate" not in names

            routed = await client.call_tool(
                "fl_samples", {"action": "validate", "args": {"path": str(wav)}})
            assert not routed.is_error, routed.content[0].text
            assert json.loads(routed.content[0].text)["format"] == "wav"

            listing = await client.call_tool("fl_samples", {"action": "help"})
            assert not listing.is_error
            rows = {row["action"]: row["tool"]
                    for row in listing.structured_content["actions"]}
            assert rows == {"validate": "sample_validate", "import": "sample_import",
                            "download": "sample_download", "source_add": "sample_source_add",
                            "fade": "sample_fade", "stretch": "sample_stretch"}

            unknown = await client.call_tool("fl_samples", {"action": "no_such_action"})
            assert unknown.is_error
            text = unknown.content[0].text
            assert "Unknown fl_samples action" in text
            assert "Valid actions" in text and "validate" in text and "'help'" in text

    run(exercise)


def test_source_add_idempotent_fade_and_stretch_wiring(tmp_path, monkeypatch):
    # Sandbox the per-user data dir so the default allowlist/downloads locations
    # stay off the real profile: a repeated source_add with the same normalized
    # prefix replaces (never duplicates), and fade/stretch write NEW files
    # through the flat MCP tools exactly as declared.
    monkeypatch.setenv("FLMCP_USER_DATA_DIR", str(tmp_path / "udata"))
    monkeypatch.setenv("FLMCP_TOOLSETS", "all")
    wav = tmp_path / "tone.wav"
    _sine_wav(wav)

    async def exercise():
        from mcp.client import Client

        async with Client(build_app()) as client:
            added = await client.call_tool("sample_source_add", {
                "url_prefix": "https://example.org/audio/",
                "license": "CC-BY-4.0"})
            assert not added.is_error, added.content[0].text
            assert json.loads(added.content[0].text)["url_prefix"] == "https://example.org/audio"

            again = await client.call_tool("sample_source_add", {
                "url_prefix": "https://example.org/audio/",
                "license": "CC0-1.0"})
            assert not again.is_error, again.content[0].text
            allowlist = json.loads(
                (tmp_path / "udata" / "fLMCP" / "config" / "sample_sources.json")
                .read_text(encoding="utf-8"))
            assert len(allowlist) == 1  # same prefix replaces the entry, no duplicate
            assert allowlist[0]["license"] == "CC0-1.0"

            faded = await client.call_tool("sample_fade", {
                "path": str(wav), "fade_in": 0.01,
                "output_path": str(tmp_path / "faded.wav")})
            assert not faded.is_error, faded.content[0].text
            fade = json.loads(faded.content[0].text)
            out = Path(fade["output_path"])
            assert out.is_file() and out.stat().st_size > 0
            assert fade["size_bytes"] == out.stat().st_size

            stretched = await client.call_tool("sample_stretch", {
                "path": str(wav), "rate": 2.0,
                "output_path": str(tmp_path / "stretched.wav")})
            assert not stretched.is_error, stretched.content[0].text
            stretch = json.loads(stretched.content[0].text)
            assert Path(stretch["output_path"]).is_file()
            assert stretch["output_duration_seconds"] < stretch["input_duration_seconds"]

            # Both outputs validate as real WAVs through the same MCP surface.
            for path in (out, Path(stretch["output_path"])):
                checked = await client.call_tool("sample_validate", {"path": str(path)})
                assert json.loads(checked.content[0].text)["format"] == "wav"

    run(exercise)
