"""Offline tests for render_matrix: no FL Studio, no subprocess, no real renders.

The runner is exercised by monkeypatching `fl_render.render` with a synthesized-
WAV writer that mirrors the render contract (fresh output file, ok/error dict).
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pytest
import soundfile

from fl_studio_mcp import flp_parser, render_matrix

REQUIRED_ROW_KEYS = {"fixture", "format", "ok", "bytes", "rate", "duration_s",
                     "lufs_i", "true_peak", "verdict", "error"}


# ---------------------------------------------------------------------------
# Fake render transport (stands in for fl_render.render; writes real audio)
# ---------------------------------------------------------------------------


def _signal_for(fixture: str) -> tuple[np.ndarray, int]:
    if fixture == "tails":
        return render_matrix.tail_signal(), render_matrix.SAMPLE_RATE
    if fixture == "stem_base":
        summed = sum(render_matrix.tone_signal(freq)
                     for freq in render_matrix.STEM_PITCHES_HZ.values())
        return summed, render_matrix.SAMPLE_RATE
    return render_matrix.tone_signal(render_matrix.STEM_PITCHES_HZ[fixture]), render_matrix.SAMPLE_RATE


def _install_fake_render(monkeypatch, *, fail: bool = False) -> list[dict]:
    calls: list[dict] = []

    def fake_render(flp_path, output_path=None, format="wav", **kwargs):
        flp, out = Path(flp_path), Path(output_path)
        calls.append({"fixture": flp.stem, "format": format, "output": str(out),
                      "timeout_sec": kwargs.get("timeout_sec")})
        if fail:
            return {"ok": False, "error": "FL Studio is already running"}
        data, sr = _signal_for(flp.stem)
        soundfile.write(str(out), data, sr, format=format.upper())
        return {"ok": True, "output_path": str(out)}

    from fl_studio_mcp import fl_render

    monkeypatch.setattr(fl_render, "render", fake_render)
    monkeypatch.setattr(fl_render, "fl_instance_count", lambda: 0)
    return calls


# ---------------------------------------------------------------------------
# Fixture builders
# ---------------------------------------------------------------------------


def test_build_fixtures_writes_parseable_projects(tmp_path):
    fixtures = render_matrix.build_fixtures(tmp_path)
    assert fixtures["tails"].is_file() and fixtures["stem_base"].is_file()
    assert fixtures["tail_sample"].is_file()

    tails = flp_parser.inspect_flp(fixtures["tails"])
    assert tails["ok"] and not tails["warnings"], tails.get("error")
    assert tails["tempo"] == pytest.approx(120.0)
    assert len(tails["channels"]) == 1
    assert tails["channels"][0]["mixer_track"] == 1
    assert tails["channels"][0]["sample_path"].endswith("tail_source.wav")
    assert tails["patterns"][0]["note_count"] == 1
    note = tails["patterns"][0]["notes"][0]
    assert note["channel"] == 0
    # 0.25 bars at 4/4 = one beat = ppq ticks = 0.5 s at 120 BPM.
    assert note["length_ticks"] == pytest.approx(tails["ppq"])
    assert len(tails["arrangements"][0]["clips"]) == 1

    stems = flp_parser.inspect_flp(fixtures["stem_base"])
    assert stems["ok"] and not stems["warnings"], stems.get("error")
    assert [ch["mixer_track"] for ch in stems["channels"]] == [1, 2, 3]
    assert stems["patterns"][0]["note_count"] == 3
    assert sorted(n["channel"] for n in stems["patterns"][0]["notes"]) == [0, 1, 2]

    info = soundfile.info(str(fixtures["tail_sample"]))
    assert info.frames / info.samplerate == pytest.approx(render_matrix.TAIL_SAMPLE_SECONDS, abs=1e-3)

    manifest = json.loads((tmp_path / "fixtures_manifest.json").read_text(encoding="utf-8"))
    assert set(manifest["built"]) == {"tails", "stem_base", "tail_sample"}
    skipped = {entry["fixture"] for entry in manifest["skipped"]}
    assert skipped == {"rates_44100.flp", "rates_48000.flp", "rates_96000.flp"}
    assert all("no project sample rate" in entry["reason"] for entry in manifest["skipped"])
    assert any("built-by-us" in limitation for limitation in manifest["limitations"])


def test_build_stem_variants_isolate_single_channels(tmp_path):
    render_matrix.build_fixtures(tmp_path)
    variants = render_matrix.build_stem_variants(tmp_path)
    assert set(variants) == {"stem_1", "stem_2", "stem_3"}
    for name, flp in variants.items():
        parsed = flp_parser.inspect_flp(flp)
        assert parsed["ok"] and not parsed["warnings"], parsed.get("error")
        assert len(parsed["channels"]) == 1
        track = int(name.rsplit("_", 1)[1])
        assert parsed["channels"][0]["mixer_track"] == track
        assert parsed["channels"][0]["sample_path"].endswith(f"stem_{track}_source.wav")
        assert parsed["patterns"][0]["note_count"] == 1
        assert parsed["patterns"][0]["notes"][0]["channel"] == 0


# ---------------------------------------------------------------------------
# Synthesized signals and measurement helpers
# ---------------------------------------------------------------------------


def test_tail_sample_crosses_minus60_dbfs_at_six_seconds(tmp_path):
    wav = tmp_path / "tail.wav"
    render_matrix._write_signal(wav, render_matrix.tail_signal())
    assert render_matrix.measure_tail_end(wav) == pytest.approx(
        render_matrix.TAIL_CROSS_MINUS60_SEC, abs=0.05)

    mono, sr = render_matrix._mono_float(wav)
    window = mono[int(0.95 * sr):int(1.05 * sr)]
    rms_1s = math.sqrt(float(np.mean(window * window)))
    # Envelope is -10 dB/s from a full-scale peak: -10 dB envelope - 3 dB rms.
    assert 20 * math.log10(rms_1s) == pytest.approx(-13.01, abs=0.5)
    late = mono[int(6.5 * sr):int(7.0 * sr)]
    assert float(np.max(np.abs(late))) < 10 ** (render_matrix.TAIL_THRESHOLD_DBFS / 20.0)


def test_band_power_and_spectral_report_measure_tones(tmp_path):
    sr = render_matrix.SAMPLE_RATE
    tone = render_matrix.tone_signal(880.0)
    in_band = render_matrix._db_or_none(render_matrix._band_power(tone, sr, 622.0, 1244.0))
    assert in_band == pytest.approx(-13.5, abs=0.5)  # 0.3 amplitude -> rms 0.3/sqrt(2)
    off_band = render_matrix._db_or_none(render_matrix._band_power(tone, sr, 155.0, 311.0))
    assert off_band is not None and off_band < -60.0

    trio = tmp_path / "trio.wav"
    summed = sum(render_matrix.tone_signal(f) for f in render_matrix.STEM_PITCHES_HZ.values())
    soundfile.write(str(trio), summed, sr, subtype="PCM_16")
    report = render_matrix.spectral_report(trio)
    assert any(abs(report["dominant_hz"] - f) < 5.0 for f in render_matrix.STEM_PITCHES_HZ.values())
    assert all(any(abs(peak - f) < 5.0 for peak in report["peaks_hz"])
               for f in render_matrix.STEM_PITCHES_HZ.values())
    assert render_matrix._pitch_trio_ok(report["peaks_hz"])
    # Dominant band holds one of three equal tones: ~4.8 dB below the full mix.
    assert report["purity_db"] == pytest.approx(-4.8, abs=1.0)


# ---------------------------------------------------------------------------
# validate_render verdicts
# ---------------------------------------------------------------------------


def test_validate_render_accepts_good_wav(tmp_path):
    path = tmp_path / "good.wav"
    soundfile.write(str(path), render_matrix.tone_signal(440.0), render_matrix.SAMPLE_RATE,
                    subtype="PCM_16")
    result = render_matrix.validate_render(path, "wav", 1.0)
    assert result["ok"] and result["verdict"] == "ok" and result["errors"] == []
    assert result["format"] == "WAV" and result["subtype"] == "PCM_16"
    assert result["rate"] == render_matrix.SAMPLE_RATE and result["channels"] == 1
    assert result["duration_s"] == pytest.approx(render_matrix.STEM_TONE_SECONDS, abs=0.01)
    assert result["rms_dbfs"] == pytest.approx(-13.5, abs=1.0)


def test_validate_render_refuses_corrupt_truncated_silent_and_mismatched(tmp_path):
    corrupt = tmp_path / "corrupt.wav"
    corrupt.write_bytes(b"RIFFnot really an audio file at all")
    result = render_matrix.validate_render(corrupt, "wav", 0.1)
    assert not result["ok"] and result["verdict"] == "fail"
    assert any("unreadable" in error for error in result["errors"])

    # libsndfile clamps frames to the real file length, so a truncated data
    # chunk fails the duration floor deterministically.
    truncated = tmp_path / "truncated.wav"
    soundfile.write(str(truncated), render_matrix.tone_signal(440.0), render_matrix.SAMPLE_RATE,
                    subtype="PCM_16")
    with truncated.open("r+b") as handle:
        handle.truncate(int(truncated.stat().st_size * 0.5))
    result = render_matrix.validate_render(truncated, "wav", 2.0)
    assert not result["ok"]
    assert any("duration" in error for error in result["errors"])

    mismatch = tmp_path / "actually_wav.flac"
    soundfile.write(str(mismatch), render_matrix.tone_signal(440.0), render_matrix.SAMPLE_RATE,
                    format="WAV")
    result = render_matrix.validate_render(mismatch, "flac", 0.1)
    assert not result["ok"] and any("format mismatch" in error for error in result["errors"])

    silent = tmp_path / "silent.wav"
    soundfile.write(str(silent), np.zeros((render_matrix.SAMPLE_RATE,)), render_matrix.SAMPLE_RATE,
                    subtype="PCM_16")
    result = render_matrix.validate_render(silent, "wav", 0.1)
    assert not result["ok"] and any("silence" in error for error in result["errors"])

    with pytest.raises(ValueError):
        render_matrix.validate_render(tmp_path / "x.wav", "wav", float("nan"))


# ---------------------------------------------------------------------------
# run_matrix (fl_render.render mocked; no FL, no subprocess)
# ---------------------------------------------------------------------------


def test_run_matrix_renders_every_fixture_and_appends_jsonl(tmp_path, monkeypatch):
    calls = _install_fake_render(monkeypatch)
    root = tmp_path / "fixtures"
    out_root = tmp_path / "evidence"

    result = render_matrix.run_matrix(root, out_root)
    assert result["ok"] is True, result.get("error") or [r for r in result["rows"] if not r["ok"]]
    assert result["row_count"] == len(render_matrix.FORMATS) * 5 == 20
    assert len(calls) == 20
    assert {call["format"] for call in calls} == set(render_matrix.FORMATS)
    assert all(call["timeout_sec"] == render_matrix.RENDER_TIMEOUT_SEC for call in calls)
    assert any("sample rate" in limitation for limitation in result["limitations"])

    jsonl = Path(result["jsonl"])
    assert jsonl.name == render_matrix.RENDER_MATRIX_JSONL_NAME
    lines = jsonl.read_text(encoding="utf-8").splitlines()
    assert len(lines) == result["row_count"]
    rows = [json.loads(line) for line in lines]
    assert all(REQUIRED_ROW_KEYS <= set(row) for row in rows)

    tails_wav = next(r for r in rows if r["fixture"] == "tails" and r["format"] == "wav")
    assert tails_wav["ok"] and tails_wav["verdict"] == "ok"
    assert tails_wav["tail_end_s"] == pytest.approx(render_matrix.TAIL_CROSS_MINUS60_SEC, abs=0.1)
    assert tails_wav["tail_expected_end_s"] == render_matrix.TAIL_CROSS_MINUS60_SEC
    assert tails_wav["lufs_i"] is not None and tails_wav["true_peak"] is not None
    assert tails_wav["bytes"] > 0 and tails_wav["rate"] == render_matrix.SAMPLE_RATE
    assert tails_wav["duration_s"] == pytest.approx(render_matrix.TAIL_SAMPLE_SECONDS, abs=0.05)

    stem_1 = next(r for r in rows if r["fixture"] == "stem_1" and r["format"] == "wav")
    assert stem_1["dominant_hz"] == pytest.approx(render_matrix.STEM_PITCHES_HZ["stem_1"], abs=6.0)
    assert stem_1["purity_db"] > render_matrix.STEM_PURITY_MIN_DB

    base_mp3 = next(r for r in rows if r["fixture"] == "stem_base" and r["format"] == "mp3")
    assert base_mp3["pitch_trio_ok"] is True

    check = result["stem_check"]
    assert check["ok"] is True
    assert all(abs(value - render_matrix.STEM_PITCH_RATIO)
               <= render_matrix.STEM_PITCH_RATIO * render_matrix.STEM_PITCH_RATIO_TOLERANCE
               for value in check["ratios"].values())

    # Re-running appends evidence rather than replacing it.
    render_matrix.run_matrix(root, out_root)
    assert len(jsonl.read_text(encoding="utf-8").splitlines()) == 40


def test_run_matrix_refuses_while_fl_is_running(tmp_path, monkeypatch):
    from fl_studio_mcp import fl_render

    monkeypatch.setattr(fl_render, "fl_instance_count", lambda: 2)
    root = tmp_path / "fixtures"
    result = render_matrix.run_matrix(root, tmp_path)
    assert result["ok"] is False
    assert "running" in result["error"] and result["fl_instances"] == 2
    assert result["rows"] == []
    assert not root.exists()  # refused before building anything
    assert not list(tmp_path.glob("render_matrix_*"))
    assert not (tmp_path / render_matrix.RENDER_MATRIX_JSONL_NAME).exists()


def test_run_matrix_records_render_failures_honestly(tmp_path, monkeypatch):
    _install_fake_render(monkeypatch, fail=True)
    result = render_matrix.run_matrix(tmp_path / "fx", tmp_path)
    assert result["ok"] is False
    assert result["row_count"] == 20
    assert all(row["ok"] is False and "already running" in row["error"]
               for row in result["rows"])
    assert all(row["bytes"] == 0 and row["verdict"] == "fail" for row in result["rows"])
    lines = (tmp_path / render_matrix.RENDER_MATRIX_JSONL_NAME).read_text(encoding="utf-8").splitlines()
    assert len(lines) == 20
    assert all(json.loads(line)["error"] for line in lines)
