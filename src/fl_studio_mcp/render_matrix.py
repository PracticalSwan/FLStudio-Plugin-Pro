"""Render-boundary qualification fixtures and matrix runner (Batch 09 Part 2).

BUILD-ONLY machinery: everything here is built and offline-tested while FL Studio
is closed. `fl_render.render` refuses to export while any FL instance is running
(it checks `fl_render.fl_instance_count` first), so the run phase of this module
(`run_matrix`) is executed later, in a dedicated FL-closed session. Nothing in
this module launches FL, a subprocess or a render on its own.

Fixtures (disposable, compiled with `flp_builder.build_flp`, dry_run=False):
- ``tails.flp``: one sampler channel whose WAV is a synthesized 7.0 s sine with a
  pure exponential envelope that crosses -60 dBFS at 6.0 s after onset. The MIDI
  note ends at 0.5 s (0.25 bars at 120 BPM), so everything past 0.5 s is release
  tail. The qualification question is whether FL's CLI export captures the decay
  past the last event, and for how long; ``run_matrix`` measures the last sample
  above -60 dBFS and records it per format.
- ``stem_base.flp``: three sampler channels routed to mixer tracks 1/2/3, each a
  distinct near-pure pitch (220 / 880 / 3520 Hz). The runner renders
  single-channel variants (``stem_1/2/3.flp``) and verifies per-stem signal
  presence and band separation.

Known limitations (verified offline against the source, recorded honestly):
- Sample-rate fixtures (``rates_44100.flp``, ``rates_48000.flp``,
  ``rates_96000.flp``) are NOT built. The FLP format as read and written by
  ``flp_parser``/``flp_builder`` carries no project sample rate: a search for
  sample-rate handling across flp_builder.py, flp_writer.py and flp_parser.py
  returns nothing, and `build_flp` exposes no such parameter (FL Studio keeps
  the audio-device rate in its global settings, not per project). Rate
  conversion therefore cannot be qualified with built-by-us FLPs offline; the
  limitation is recorded in ``build_fixtures``'s manifest and in every
  ``run_matrix`` result dict.
- Stem derivation: `build_flp`'s ``source_path`` mode is copy-on-write
  enrichment (``_patch_existing_flp_bytes`` can add channels, patterns, clips
  and markers; it cannot remove or filter existing channels), so single-channel
  stem variants are compiled from scratch with only that channel's content.
  The stem matrix therefore qualifies projects built by this module only, not
  arbitrary user projects.

Every function returns structured dicts; printing happens only in ``__main__``.
"""

from __future__ import annotations

import json
import math
import time
from pathlib import Path
from typing import Any

from . import audio_analysis, flp_builder, loudness

FORMATS: tuple[str, ...] = ("wav", "flac", "ogg", "mp3")
RENDER_MATRIX_JSONL_NAME = "render_matrix_20261223.jsonl"
RENDER_TIMEOUT_SEC = 180.0

SAMPLE_RATE = 44100
SILENCE_RMS_DBFS = -60.0  # validate_render non-silence threshold

TAIL_SAMPLE_NAME = "tail_source.wav"
TAIL_SAMPLE_SECONDS = 7.0
TAIL_PEAK_AMPLITUDE = 1.0  # full-scale peak: the envelope is the file amplitude
# Envelope design: amplitude = 10**(-t/2), i.e. -10 dB per second, so the file
# crosses -60 dBFS exactly 6.0 s after onset and ends the 7.0 s file at -70 dBFS.
TAIL_CROSS_MINUS60_SEC = 6.0
TAIL_NOTE_BARS = 0.25  # 0.5 s at 120 BPM: everything after this is release tail
TAIL_SECTION_BARS = 4.0
TAIL_MIN_RENDER_SECONDS = 6.0
TAIL_THRESHOLD_DBFS = -60.0

STEM_TEMPO_BPM = 120.0
STEM_TONE_SECONDS = 2.0
STEM_TONE_AMPLITUDE = 0.3  # three channels may sum: 3 * 0.3 stays below clipping
STEM_PITCHES_HZ: dict[str, float] = {"stem_1": 220.0, "stem_2": 880.0, "stem_3": 3520.0}
STEM_SECTION_BARS = 2.0
STEM_MIN_RENDER_SECONDS = 1.0
STEM_PURITY_MIN_DB = -6.0  # dominant band may lose at most 6 dB to the full mix
STEM_PITCH_RATIO = 4.0  # design pitch ratio between neighbouring stems
STEM_PITCH_RATIO_TOLERANCE = 0.25  # +-25% around the design ratio

SAMPLE_RATE_LIMITATION = (
    "Sample-rate fixtures (rates_44100/48000/96000.flp) not built: the FLP format "
    "handled by flp_parser/flp_builder stores no project sample rate and build_flp "
    "exposes no parameter for one, so rate conversion cannot be qualified offline "
    "with built-by-us projects."
)
STEM_DERIVATION_LIMITATION = (
    "Stem variants are compiled from scratch per channel (build_flp source_path mode "
    "is enrichment-only and cannot filter channels), so the stem matrix qualifies "
    "built-by-us projects only."
)
_LIMITATIONS = (SAMPLE_RATE_LIMITATION, STEM_DERIVATION_LIMITATION)

_SKIPPED_RATE_FIXTURES = (
    {"fixture": "rates_44100.flp", "reason": SAMPLE_RATE_LIMITATION},
    {"fixture": "rates_48000.flp", "reason": SAMPLE_RATE_LIMITATION},
    {"fixture": "rates_96000.flp", "reason": SAMPLE_RATE_LIMITATION},
)


# ---------------------------------------------------------------------------
# Synthesized fixture signals (numpy + soundfile, lazy like the audio extras)
# ---------------------------------------------------------------------------


def tail_signal(sr: int = SAMPLE_RATE) -> Any:
    """Mono float array: 7.0 s sine decaying -10 dB/s (-60 dBFS at t=6.0 s)."""
    import numpy as np

    frames = int(round(TAIL_SAMPLE_SECONDS * sr))
    t = np.arange(frames, dtype=np.float64) / sr
    envelope = 10.0 ** (-t / 2.0)  # 20*log10(envelope) = -10 dB/s
    envelope *= np.minimum(1.0, t / 0.005)  # 5 ms fade-in against the onset click
    return TAIL_PEAK_AMPLITUDE * envelope * np.sin(2.0 * math.pi * 440.0 * t)


def tone_signal(freq_hz: float, sr: int = SAMPLE_RATE) -> Any:
    """Mono float array: near-pure sine at `freq_hz`, 2.0 s with 10 ms edge fades."""
    import numpy as np

    frames = int(round(STEM_TONE_SECONDS * sr))
    t = np.arange(frames, dtype=np.float64) / sr
    envelope = np.minimum(1.0, t / 0.010) * np.minimum(1.0, (STEM_TONE_SECONDS - t) / 0.010)
    return STEM_TONE_AMPLITUDE * envelope * np.sin(2.0 * math.pi * freq_hz * t)


def _write_signal(path: Path, data: Any, sr: int = SAMPLE_RATE) -> Path:
    import soundfile as sf

    sf.write(str(path), data, sr, subtype="PCM_16")
    return path


# ---------------------------------------------------------------------------
# Fixture builders
# ---------------------------------------------------------------------------


def _tail_channel(sample_path: Path) -> dict[str, Any]:
    return {"name": "Tail Source", "kind": "sampler", "sample_path": str(sample_path),
            "mixer_track": 1}


def _stem_channels(sample_dir: Path) -> list[dict[str, Any]]:
    return [
        {"name": f"Stem {i}", "kind": "sampler",
         "sample_path": str(sample_dir / f"stem_{i}_source.wav"), "mixer_track": i}
        for i in (1, 2, 3)
    ]


def _note(channel: int, length_bars: float) -> dict[str, Any]:
    return {"channel": channel, "midi": 60, "start_bar": 0.0,
            "length_bars": length_bars, "velocity": 0.9}


def build_fixtures(root: Path) -> dict[str, Path]:
    """Build the disposable render-matrix fixtures under `root` (FL not required).

    Writes the synthesized sample WAVs, ``tails.flp`` and ``stem_base.flp`` via
    `flp_builder.build_flp` (dry_run=False, overwrite=True), plus a
    ``fixtures_manifest.json`` recording what was built, what was skipped and
    why. Returns ``{name: path}`` for the built fixtures and sample files.
    The sample-rate fixtures are skipped; see the module docstring and
    ``SAMPLE_RATE_LIMITATION``.
    """
    # Sample paths inside the .flp must stay resolvable when FL opens the
    # project from any working directory, so the root is made absolute.
    root = Path(root).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    built: dict[str, Path] = {}
    inputs: dict[str, str] = {}

    tail_wav = _write_signal(root / TAIL_SAMPLE_NAME, tail_signal())
    inputs["tail_source.wav"] = str(tail_wav)
    built["tail_sample"] = tail_wav

    tails_flp = root / "tails.flp"
    flp_builder.build_flp(
        tails_flp,
        tempo=STEM_TEMPO_BPM,
        title="Render Matrix Tail",
        channels=[_tail_channel(tail_wav)],
        patterns=[{"index": 1, "name": "Tail", "notes": [_note(0, TAIL_NOTE_BARS)]}],
        sections=[{"name": "Tail", "bars": TAIL_SECTION_BARS, "patterns": [1]}],
        dry_run=False,
        overwrite=True,
    )
    built["tails"] = tails_flp

    for i, freq in STEM_PITCHES_HZ.items():
        tone_wav = _write_signal(root / f"{i}_source.wav", tone_signal(freq))
        inputs[tone_wav.name] = str(tone_wav)

    stem_base_flp = root / "stem_base.flp"
    flp_builder.build_flp(
        stem_base_flp,
        tempo=STEM_TEMPO_BPM,
        title="Render Matrix Stems",
        channels=_stem_channels(root),
        patterns=[{"index": 1, "name": "Stems", "notes": [_note(i, 1.0) for i in range(3)]}],
        sections=[{"name": "Stems", "bars": STEM_SECTION_BARS, "patterns": [1]}],
        dry_run=False,
        overwrite=True,
    )
    built["stem_base"] = stem_base_flp

    manifest = {
        "built": {name: str(path) for name, path in built.items()},
        "inputs": inputs,
        "skipped": [dict(entry) for entry in _SKIPPED_RATE_FIXTURES],
        "limitations": list(_LIMITATIONS),
    }
    (root / "fixtures_manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return built


def build_stem_variants(root: Path) -> dict[str, Path]:
    """Compile one single-channel project per stem next to ``stem_base.flp``.

    `build_flp`'s ``source_path`` mode enriches copies and cannot filter existing
    channels, so each variant is compiled from scratch with only that channel's
    content (same tempo, note and mixer track as the base project). This
    qualifies built-by-us projects only; see ``STEM_DERIVATION_LIMITATION``.
    """
    root = Path(root).expanduser().resolve()
    built: dict[str, Path] = {}
    for i in (1, 2, 3):
        channels = [ch for ch in _stem_channels(root) if ch["mixer_track"] == i]
        variant = root / f"stem_{i}.flp"
        flp_builder.build_flp(
            variant,
            tempo=STEM_TEMPO_BPM,
            title=f"Render Matrix Stem {i}",
            channels=channels,
            patterns=[{"index": 1, "name": "Stems", "notes": [_note(0, 1.0)]}],
            sections=[{"name": "Stems", "bars": STEM_SECTION_BARS, "patterns": [1]}],
            dry_run=False,
            overwrite=True,
        )
        built[f"stem_{i}"] = variant
    return built


# ---------------------------------------------------------------------------
# Validation and signal measurement
# ---------------------------------------------------------------------------


def _db_or_none(power: float | None) -> float | None:
    if power is None or power <= 0.0 or not math.isfinite(power):
        return None
    value = 10.0 * math.log10(power)
    return round(value, 2) if math.isfinite(value) else None


def _mono_float(path: Path) -> tuple[Any, int]:
    import numpy as np
    import soundfile as sf

    data, sr = sf.read(str(path), dtype="float64", always_2d=True)
    mono = np.asarray(data).mean(axis=1) if data.ndim > 1 else np.asarray(data)
    return mono, int(sr)


def _band_power(mono: Any, sr: int, lo_hz: float, hi_hz: float) -> float:
    """Signal power inside [lo_hz, hi_hz] via the one-sided FFT (Parseval)."""
    import numpy as np

    n = len(mono)
    if not n:
        return 0.0
    spectrum = np.abs(np.fft.rfft(mono)) ** 2
    freqs = np.fft.rfftfreq(n, 1.0 / sr)
    mask = (freqs >= lo_hz) & (freqs <= hi_hz)
    # One-sided FFT: double the interior bins to account for the mirrored half.
    return float(2.0 * float(np.sum(spectrum[mask])) / float(n * n))


def measure_tail_end(path: Path, threshold_dbfs: float = TAIL_THRESHOLD_DBFS) -> float | None:
    """Time of the last sample above `threshold_dbfs`, in seconds (None if silent)."""
    import numpy as np

    mono, sr = _mono_float(path)
    threshold = 10.0 ** (threshold_dbfs / 20.0)
    above = np.flatnonzero(np.abs(mono) > threshold)
    return round(float(above[-1]) / sr, 4) if len(above) else None


def _spectral_peaks(mono: Any, sr: int, count: int = 6) -> list[float]:
    import numpy as np

    n = len(mono)
    if not n:
        return []
    power = np.abs(np.fft.rfft(mono)) ** 2
    freqs = np.fft.rfftfreq(n, 1.0 / sr)
    audible = (freqs >= 30.0) & (freqs <= min(15000.0, sr / 2.0 - 1.0))
    candidates = np.flatnonzero(audible)
    if not len(candidates):
        return []
    order = candidates[np.argsort(power[candidates])[::-1]]
    peaks: list[float] = []
    for idx in order:
        freq = float(freqs[idx])
        if any(0.5 * base <= freq <= 2.0 * base for base in peaks):
            continue  # skip neighbours of an accepted peak (codec sidebands)
        peaks.append(freq)
        if len(peaks) >= count:
            break
    return sorted(peaks)


def _pitch_trio_ok(peaks_hz: list[float]) -> bool:
    """True if three accepted peaks sit at the design 1:4:16 pitch ratios."""
    usable = [p for p in peaks_hz if p and math.isfinite(p) and p > 0]
    for a_index, low in enumerate(usable):
        for b_index in range(a_index + 1, len(usable)):
            mid = usable[b_index]
            for high in usable[b_index + 1:]:
                r1, r2 = mid / low, high / mid
                if (abs(r1 - STEM_PITCH_RATIO) <= STEM_PITCH_RATIO * STEM_PITCH_RATIO_TOLERANCE
                        and abs(r2 - STEM_PITCH_RATIO)
                        <= STEM_PITCH_RATIO * STEM_PITCH_RATIO_TOLERANCE):
                    return True
    return False


def spectral_report(path: Path) -> dict[str, Any]:
    """Dominant-pitch and band-RMS evidence for a rendered stem file."""
    import numpy as np

    mono, sr = _mono_float(path)
    n = len(mono)
    total_power = float(np.mean(mono * mono)) if n else 0.0
    report: dict[str, Any] = {
        "dominant_hz": None, "band_rms_dbfs": None, "total_rms_dbfs": _db_or_none(total_power),
        "purity_db": None, "peaks_hz": [],
    }
    if not n:
        return report
    dominant_hz = _dominant_hz(mono, sr)
    report["dominant_hz"] = round(dominant_hz, 2)
    report["band_rms_dbfs"] = _db_or_none(
        _band_power(mono, sr, dominant_hz / math.sqrt(2.0), dominant_hz * math.sqrt(2.0)))
    report["peaks_hz"] = [round(p, 2) for p in _spectral_peaks(mono, sr)]
    if report["band_rms_dbfs"] is not None and report["total_rms_dbfs"] is not None:
        report["purity_db"] = round(report["band_rms_dbfs"] - report["total_rms_dbfs"], 2)
    return report


def _dominant_hz(mono: Any, sr: int) -> float:
    import numpy as np

    n = len(mono)
    power = np.abs(np.fft.rfft(mono)) ** 2
    freqs = np.fft.rfftfreq(n, 1.0 / sr)
    audible = (freqs >= 30.0) & (freqs <= min(15000.0, sr / 2.0 - 1.0))
    if not np.any(audible):
        return 0.0
    masked = np.where(audible, power, 0.0)
    return float(freqs[int(np.argmax(masked))])


def validate_render(path: Path, expect_format: str, min_seconds: float) -> dict[str, Any]:
    """Structural + signal verdict for one rendered audio file.

    Checks soundfile container metadata (format/subtype/rate/frames/channels),
    a duration floor and a non-silence RMS floor via
    `audio_analysis.load_audio`. Returns a dict with ``ok``, ``verdict``
    ("ok"/"fail"), ``errors`` and the measured values; unreadable or truncated
    audio fails with the decoder error recorded.
    """
    import soundfile as sf

    path = Path(path)
    result: dict[str, Any] = {
        "ok": False, "path": str(path), "expect_format": str(expect_format).lower(),
        "min_seconds": min_seconds, "format": None, "subtype": None, "rate": None,
        "frames": None, "channels": None, "duration_s": None, "rms_dbfs": None,
        "verdict": "fail", "errors": [],
    }
    if isinstance(min_seconds, bool) or not math.isfinite(min_seconds) or min_seconds < 0:
        raise ValueError(f"min_seconds must be a finite number >= 0, got {min_seconds!r}")
    try:
        info = sf.info(str(path))
    except Exception as exc:  # soundfile raises RuntimeError/LibsndfileError variants
        result["errors"].append(f"unreadable audio: {type(exc).__name__}: {exc}")
        return result
    result.update(
        format=str(info.format), subtype=str(info.subtype), rate=int(info.samplerate),
        frames=int(info.frames), channels=int(info.channels),
        duration_s=round(info.frames / info.samplerate, 4) if info.samplerate else None,
    )
    if result["format"].lower() != str(expect_format).lower():
        result["errors"].append(
            f"format mismatch: expected {expect_format}, got {result['format']}")
    if not info.frames or not info.samplerate:
        result["errors"].append("empty audio stream")
    elif result["duration_s"] < min_seconds:
        result["errors"].append(
            f"duration {result['duration_s']}s < required {min_seconds}s (truncated render?)")
    try:
        mono, _sr = audio_analysis.load_audio(str(path))
        mean_square = float((mono * mono).mean()) if getattr(mono, "size", 0) else 0.0
        result["rms_dbfs"] = _db_or_none(mean_square)
    except Exception as exc:
        result["errors"].append(f"audio decode failed: {type(exc).__name__}: {exc}")
        return result
    if result["rms_dbfs"] is None or result["rms_dbfs"] <= SILENCE_RMS_DBFS:
        result["errors"].append(
            f"silence: rms {result['rms_dbfs']} dBFS <= {SILENCE_RMS_DBFS} dBFS")
    result["ok"] = not result["errors"]
    result["verdict"] = "ok" if result["ok"] else "fail"
    return result


# ---------------------------------------------------------------------------
# Matrix runner (executed later, with FL Studio closed)
# ---------------------------------------------------------------------------


def _expected_duration_s(bars: float) -> float:
    return round(bars * 4.0 * 60.0 / STEM_TEMPO_BPM, 3)


def _run_one(fixture: str, flp_path: Path, fmt: str, render_dir: Path,
             timeout_sec: float) -> dict[str, Any]:
    from . import fl_render

    out_path = render_dir / f"{fixture}.{fmt}"
    row: dict[str, Any] = {
        "fixture": fixture, "format": fmt, "ok": False, "bytes": 0, "rate": None,
        "duration_s": None, "lufs_i": None, "true_peak": None, "verdict": "fail",
        "error": None, "output_path": str(out_path),
        "expected_duration_s": _expected_duration_s(
            TAIL_SECTION_BARS if fixture == "tails" else STEM_SECTION_BARS),
    }
    rendered = fl_render.render(flp_path, out_path, format=fmt, timeout_sec=timeout_sec)
    if not rendered.get("ok"):
        row["error"] = str(rendered.get("error") or "render returned ok=False without an error")
        return row
    row["bytes"] = out_path.stat().st_size

    min_seconds = TAIL_MIN_RENDER_SECONDS if fixture == "tails" else STEM_MIN_RENDER_SECONDS
    validation = validate_render(out_path, fmt, min_seconds)
    row["rate"] = validation["rate"]
    row["duration_s"] = validation["duration_s"]
    if not validation["ok"]:
        row["error"] = "; ".join(validation["errors"])
        return row

    try:
        loud = loudness.report(str(out_path))
        row["lufs_i"] = loud.get("integrated_lufs")
        row["true_peak"] = loud.get("true_peak_dbtp")
    except Exception as exc:
        row["loudness_error"] = f"{type(exc).__name__}: {exc}"

    if fixture == "tails":
        tail_end = measure_tail_end(out_path)
        row["tail_end_s"] = tail_end
        row["tail_expected_end_s"] = TAIL_CROSS_MINUS60_SEC
        row["tail_note_end_s"] = round(
            TAIL_NOTE_BARS * 4.0 * 60.0 / STEM_TEMPO_BPM, 3)
    else:
        spectrum = spectral_report(out_path)
        row["dominant_hz"] = spectrum["dominant_hz"]
        row["band_rms_dbfs"] = spectrum["band_rms_dbfs"]
        row["total_rms_dbfs"] = spectrum["total_rms_dbfs"]
        row["purity_db"] = spectrum["purity_db"]
        row["peaks_hz"] = spectrum["peaks_hz"]
        if fixture == "stem_base":
            row["pitch_trio_ok"] = _pitch_trio_ok(spectrum["peaks_hz"])
            if not row["pitch_trio_ok"]:
                row["error"] = (
                    "no three peaks at the design 1:4:16 pitch ratios "
                    f"(peaks {spectrum['peaks_hz']})")
                return row
        else:  # single-channel variant: signal present and one dominant band
            if (spectrum["band_rms_dbfs"] is None
                    or spectrum["band_rms_dbfs"] <= SILENCE_RMS_DBFS
                    or spectrum["purity_db"] is None
                    or spectrum["purity_db"] < STEM_PURITY_MIN_DB):
                row["error"] = (
                    "stem signal missing or not band-concentrated: "
                    f"band {spectrum['band_rms_dbfs']} dBFS, purity {spectrum['purity_db']} dB")
                return row

    row["ok"] = True
    row["verdict"] = "ok"
    return row


def _stem_ratio_check(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Cross-variant check: the three stem dominants sit at the design ratios."""
    dominants = {
        row["fixture"]: row["dominant_hz"]
        for row in rows
        if row["fixture"] in STEM_PITCHES_HZ and row.get("dominant_hz")
    }
    check: dict[str, Any] = {"variant_dominants_hz": dominants, "ratios": {}, "ok": False}
    if len(dominants) != len(STEM_PITCHES_HZ):
        check["error"] = f"expected {len(STEM_PITCHES_HZ)} variant dominants, got {len(dominants)}"
        return check
    ordered = [dominants[name] for name in sorted(STEM_PITCHES_HZ)]
    ratios = {}
    for low, high in zip(ordered, ordered[1:]):
        ratios[f"{high:.0f}/{low:.0f}"] = round(high / low, 3)
    check["ratios"] = ratios
    check["ok"] = all(
        abs(value - STEM_PITCH_RATIO) <= STEM_PITCH_RATIO * STEM_PITCH_RATIO_TOLERANCE
        for value in ratios.values())
    if not check["ok"]:
        check["error"] = f"stem pitch ratios {ratios} deviate from design {STEM_PITCH_RATIO}"
    return check


def run_matrix(root: Path, out_root: Path) -> dict[str, Any]:
    """Render every fixture in every format and validate the outputs.

    Refuses up front while any FL Studio instance is running (the same boundary
    `fl_render.render` enforces). Renders land in a timestamped subdirectory of
    `out_root`; one JSONL row per (fixture, format) is appended to
    ``render_matrix_20261223.jsonl`` with {fixture, format, ok, bytes, rate,
    duration_s, lufs_i, true_peak, verdict, error} plus fixture-specific
    evidence. Returns a structured summary; ``ok`` is True only when every row
    passed and the cross-variant stem pitch ratios hold.
    """
    from . import fl_render

    root = Path(root)
    out_root = Path(out_root)
    result: dict[str, Any] = {
        "ok": False, "root": str(root), "out_root": str(out_root), "fl_instances": None,
        "rows": [], "errors": [], "limitations": list(_LIMITATIONS),
    }
    instances = fl_render.fl_instance_count()
    result["fl_instances"] = instances
    if instances:
        result["error"] = (
            f"FL Studio is running ({instances} instance(s)); close FL before running "
            "the render matrix. fl_render.render refuses while any FL instance runs.")
        return result

    try:
        fixtures = build_fixtures(root)
        variants = build_stem_variants(root)
        render_dir = out_root / f"render_matrix_{time.strftime('%Y%m%d_%H%M%S')}"
        render_dir.mkdir(parents=True, exist_ok=True)
        jsonl_path = out_root / RENDER_MATRIX_JSONL_NAME
        result["render_dir"] = str(render_dir)
        result["jsonl"] = str(jsonl_path)

        plan: list[tuple[str, Path]] = [("tails", fixtures["tails"]),
                                        ("stem_base", fixtures["stem_base"])]
        plan += [(name, variants[name]) for name in sorted(STEM_PITCHES_HZ)]
        all_ok = True
        with jsonl_path.open("a", encoding="utf-8", newline="\n") as sink:
            for fixture, flp_path in plan:
                for fmt in FORMATS:
                    row = _run_one(fixture, flp_path, fmt, render_dir, RENDER_TIMEOUT_SEC)
                    result["rows"].append(row)
                    sink.write(json.dumps(row) + "\n")
                    sink.flush()
                    if not row["ok"]:
                        result["errors"].append(f"{fixture}/{fmt}: {row['error']}")
                    all_ok = all_ok and row["ok"]

        result["stem_check"] = _stem_ratio_check(result["rows"])
        result["row_count"] = len(result["rows"])
        result["ok"] = all_ok and result["stem_check"]["ok"]
        return result
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
        return result


# ---------------------------------------------------------------------------


def main() -> int:
    """CLI: `fixtures` builds the fixtures offline; `run` needs FL closed."""
    import argparse

    parser = argparse.ArgumentParser(
        description="Render-matrix qualification (Batch 09). 'fixtures' builds "
                    "disposable FLP/WAV fixtures; 'run' renders the full matrix "
                    "and refuses while FL Studio is open.")
    parser.add_argument("command", choices=("fixtures", "run"))
    parser.add_argument("--root", default="evidence/batch09/render_fixtures",
                        help="fixture directory (built .flp/.wav files)")
    parser.add_argument("--out-root", default="evidence/batch09",
                        help="output directory for renders and the JSONL matrix")
    args = parser.parse_args()
    if args.command == "fixtures":
        summary: dict[str, Any] = build_fixtures(Path(args.root))
    else:
        summary = run_matrix(Path(args.root), Path(args.out_root))
    print(json.dumps(summary, indent=2, default=str))
    return 0 if summary.get("ok", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())
