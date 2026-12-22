"""Offline tests for sample_io: magic validation, managed import, attach, fades, stretch.

All fixtures are built in tmp_path from stdlib wave/struct bytes. No network,
no live FL Studio instance, no user directories touched (imports use the
``user_data_dir`` override).
"""

from __future__ import annotations

import hashlib
import json
import math
import struct
import wave
from pathlib import Path

import pytest
from fl_studio_mcp import flp_builder, flp_parser, flp_writer, sample_io


# ---------------------------------------------------------------------------
# Fixture builders
# ---------------------------------------------------------------------------


def _sine_pcm16(path: Path, seconds: float = 0.05, rate: int = 44100, channels: int = 1) -> int:
    n = int(seconds * rate)
    frames = bytearray()
    for i in range(n):
        v = int(12000 * math.sin(2 * math.pi * 440 * i / rate))
        frames += struct.pack("<" + "h" * channels, *([v] * channels))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(bytes(frames))
    return n


def _constant_pcm16(
    path: Path, n: int, rate: int = 44100, channels: int = 1, value: int = 12000
) -> int:
    frames = bytearray()
    for _ in range(n):
        frames += struct.pack("<" + "h" * channels, *([value] * channels))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(bytes(frames))
    return n


def _constant_float32(
    path: Path, n: int, rate: int = 48000, channels: int = 2, value: float = 0.5
) -> int:
    data = bytearray()
    for _ in range(n):
        data += struct.pack("<" + "f" * channels, *([value] * channels))
    fmt = struct.pack(
        "<4sIHHIIHH", b"fmt ", 16, 3, channels, rate, rate * channels * 4, channels * 4, 32
    )
    chunk = struct.pack("<4sI", b"data", len(data)) + bytes(data)
    blob = struct.pack("<4sI4s", b"RIFF", 4 + len(fmt) + len(chunk), b"WAVE") + fmt + chunk
    path.write_bytes(blob)
    return n


def _ogg_wav_bytes(tag: int = 0x674F) -> bytes:
    fmt = struct.pack("<4sIHHIIHHH", b"fmt ", 18, tag, 2, 44100, 88200, 2, 16, 0)
    chunk = struct.pack("<4sI", b"data", 64) + bytes(64)
    return struct.pack("<4sI4s", b"RIFF", 4 + len(fmt) + len(chunk), b"WAVE") + fmt + chunk


def _bare_ogg_bytes() -> bytes:
    packet = (
        b"\x01vorbis"
        + struct.pack("<I", 0)
        + bytes([2])
        + struct.pack("<I", 44100)
        + struct.pack("<iii", -1, -1, -1)
        + bytes([0x30, 0x01])
    )
    assert len(packet) == 30
    return (
        b"OggS"
        + b"\x00\x02"
        + b"\x00" * 8
        + b"\x01\x02\x03\x04"
        + b"\x00\x00\x00\x00"
        + b"\x00" * 4
        + b"\x01"
        + bytes([30])
        + packet
    )


def _flac_bytes(total: int = 4410, rate: int = 44100, channels: int = 2,
                padding_block: bool = False) -> bytes:
    packed = (rate << 44) | ((channels - 1) << 41) | ((16 - 1) << 36) | total
    si = bytearray(34)
    si[10:18] = packed.to_bytes(8, "big")
    # 0x80 on the first header means "last metadata block"; real encodes only
    # set it on the FINAL block, so a STREAMINFO-then-PADDING layout is the
    # normal multi-block shape (the 2026-12-23 audit found the validator
    # refused exactly that shape).
    first_flags = 0x00 if padding_block else 0x80
    blob = b"fLaC" + bytes([first_flags]) + (34).to_bytes(3, "big") + bytes(si)
    if padding_block:
        blob += bytes([0x81]) + (64).to_bytes(3, "big") + bytes(64)
    return blob


def _pcm8_wav(path: Path) -> bytes:
    fmt = struct.pack("<4sIHHIIHH", b"fmt ", 16, 1, 1, 8000, 8000, 1, 8)
    chunk = struct.pack("<4sI", b"data", 100) + bytes(100)
    blob = struct.pack("<4sI4s", b"RIFF", 4 + len(fmt) + len(chunk), b"WAVE") + fmt + chunk
    path.write_bytes(blob)
    return blob


def _valid_wav(path: Path, name: str = "kick.wav") -> Path:
    target = path / name
    _sine_pcm16(target)
    return target


# ---------------------------------------------------------------------------
# validate_sample
# ---------------------------------------------------------------------------


def test_validate_pcm16_mono_roundtrip(tmp_path):
    src = tmp_path / "tone.wav"
    n = _sine_pcm16(src, seconds=0.05, rate=44100, channels=1)
    info = sample_io.validate_sample(src)
    assert info["format"] == "wav"
    assert info["sample_rate"] == 44100
    assert info["channels"] == 1
    assert info["duration_seconds"] == pytest.approx(n / 44100, rel=1e-6)
    assert info["size_bytes"] == src.stat().st_size
    assert info["sha256"] == hashlib.sha256(src.read_bytes()).hexdigest()
    assert info["path"] == str(src)


def test_validate_float32_stereo_48000(tmp_path):
    src = tmp_path / "pad.wav"
    n = _constant_float32(src, n=480, rate=48000, channels=2)
    info = sample_io.validate_sample(src)
    assert info["format"] == "wav"
    assert info["sample_rate"] == 48000
    assert info["channels"] == 2
    assert info["duration_seconds"] == pytest.approx(n / 48000, rel=1e-6)


def test_validate_does_not_trust_extension(tmp_path):
    lie = tmp_path / "invoice.txt"
    _sine_pcm16(lie)
    assert sample_io.validate_sample(lie)["format"] == "wav"
    lie2 = tmp_path / "song.wav"
    lie2.write_bytes(b"this is definitely not audio, just text")
    with pytest.raises(ValueError, match="plain text"):
        sample_io.validate_sample(lie2)


@pytest.mark.parametrize("tag", [0x674F, 0x6750])
def test_validate_ogg_in_wav_accepted(tmp_path, tag):
    src = tmp_path / "factory.wav"
    src.write_bytes(_ogg_wav_bytes(tag))
    info = sample_io.validate_sample(src)
    assert info["format"] == "ogg_wav"
    assert info["sample_rate"] == 44100
    assert info["channels"] == 2
    assert "duration_seconds" not in info  # compressed frame counts need a decoder


def test_validate_bare_ogg_accepted(tmp_path):
    src = tmp_path / "take.ogg"
    src.write_bytes(_bare_ogg_bytes())
    info = sample_io.validate_sample(src)
    assert info["format"] == "ogg"
    assert info["channels"] == 2
    assert info["sample_rate"] == 44100


def test_validate_flac_accepted(tmp_path):
    src = tmp_path / "take.flac"
    src.write_bytes(_flac_bytes())
    info = sample_io.validate_sample(src)
    assert info["format"] == "flac"
    assert info["sample_rate"] == 44100
    assert info["channels"] == 2
    assert info["duration_seconds"] == pytest.approx(0.1, rel=1e-6)


def test_validate_flac_accepts_multi_block_metadata(tmp_path):
    # Real encodes put VORBIS_COMMENT/SEEKTABLE/PADDING after STREAMINFO: the
    # first block header carries NO last-flag (0x00). The old `flags & 0x80`
    # check refused exactly this shape - caught live on a genuine Wikimedia
    # FLAC during the 2026-12-23 audit.
    src = tmp_path / "multi.flac"
    src.write_bytes(_flac_bytes(padding_block=True))
    info = sample_io.validate_sample(src)
    assert info["format"] == "flac"
    assert info["sample_rate"] == 44100


def test_validate_mp3_accepted(tmp_path):
    id3 = tmp_path / "id3.mp3"
    id3.write_bytes(b"ID3\x04\x00\x00\x00\x00\x00\x00" + b"\x00" * 16)
    assert sample_io.validate_sample(id3)["format"] == "mp3"
    raw = tmp_path / "raw.mp3"
    raw.write_bytes(b"\xff\xfb\x90\x44" + b"\x00" * 16)
    assert sample_io.validate_sample(raw)["format"] == "mp3"
    bad = tmp_path / "bad.mp3"
    bad.write_bytes(b"\xff\xf1\xff\xff" + b"\x00" * 16)  # layer+bitrate reserved bits
    with pytest.raises(ValueError, match="reserved bits"):
        sample_io.validate_sample(bad)


def test_validate_rejects_truncated_wav(tmp_path):
    src = tmp_path / "cut.wav"
    _sine_pcm16(src)
    blob = src.read_bytes()
    (tmp_path / "cut.wav").write_bytes(blob[:-4])
    with pytest.raises(ValueError, match="truncated or corrupt"):
        sample_io.validate_sample(src)
    padded = tmp_path / "pad.wav"
    padded.write_bytes(blob + b"\x00" * 3)
    with pytest.raises(ValueError, match="truncated or corrupt"):
        sample_io.validate_sample(padded)


def test_validate_rejects_structurally_broken_wav(tmp_path):
    fmt = struct.pack("<4sIHHIIHH", b"fmt ", 16, 1, 1, 44100, 88200, 2, 16)
    # Missing fmt chunk
    only_data = struct.pack("<4sI", b"data", 8) + bytes(8)
    no_fmt = tmp_path / "no_fmt.wav"
    no_fmt.write_bytes(
        struct.pack("<4sI4s", b"RIFF", 4 + len(only_data), b"WAVE") + only_data
    )
    with pytest.raises(ValueError, match="no fmt chunk"):
        sample_io.validate_sample(no_fmt)
    # Missing data chunk
    no_data = tmp_path / "no_data.wav"
    no_data.write_bytes(struct.pack("<4sI4s", b"RIFF", 4 + len(fmt), b"WAVE") + fmt)
    with pytest.raises(ValueError, match="no data chunk"):
        sample_io.validate_sample(no_data)
    # Two data chunks
    d = struct.pack("<4sI", b"data", 8) + bytes(8)
    two = tmp_path / "two_data.wav"
    two.write_bytes(
        struct.pack("<4sI4s", b"RIFF", 4 + len(fmt) + 2 * len(d), b"WAVE") + fmt + d + d
    )
    with pytest.raises(ValueError, match="Multiple data chunks"):
        sample_io.validate_sample(two)
    # Zero frames
    empty = tmp_path / "empty.wav"
    zero_data = struct.pack("<4sI", b"data", 0)
    empty.write_bytes(
        struct.pack("<4sI4s", b"RIFF", 4 + len(fmt) + len(zero_data), b"WAVE") + fmt + zero_data
    )
    with pytest.raises(ValueError, match="data chunk is empty"):
        sample_io.validate_sample(empty)
    # RIFF but not WAVE (e.g. AVI form type)
    avi = tmp_path / "clip.wav"
    body = b"AVI " + b"\x00" * 16
    avi.write_bytes(struct.pack("<4sI", b"RIFF", 4 + len(body)) + body)
    with pytest.raises(ValueError, match="not WAVE audio"):
        sample_io.validate_sample(avi)


def test_validate_rejects_zero_byte_and_missing(tmp_path):
    empty = tmp_path / "empty.wav"
    empty.write_bytes(b"")
    with pytest.raises(ValueError, match="0 bytes"):
        sample_io.validate_sample(empty)
    with pytest.raises(ValueError, match="not found"):
        sample_io.validate_sample(tmp_path / "missing.wav")


@pytest.mark.parametrize(
    "magic,label",
    [
        (b"PK\x03\x04" + b"\x00" * 12, "ZIP archive"),
        (b"Rar!\x1a\x07\x01\x00" + b"\x00" * 8, "RAR archive"),
        (b"7z\xbc\xaf\x27\x1c\x00\x04" + b"\x00" * 8, "7z archive"),
        (b"MZ\x90\x00\x03\x00" + b"\x00" * 8, "Windows executable"),
        (b"\x7fELF\x02\x01\x01" + b"\x00" * 8, "ELF executable"),
    ],
)
def test_validate_rejects_archives_and_executables(tmp_path, magic, label):
    src = tmp_path / "payload.wav"
    src.write_bytes(magic)
    with pytest.raises(ValueError, match=label):
        sample_io.validate_sample(src)


def test_validate_rejects_html_and_text(tmp_path):
    html = tmp_path / "page.wav"
    html.write_bytes(b"<html><body>no audio here</body></html>")
    with pytest.raises(ValueError, match="HTML/XML"):
        sample_io.validate_sample(html)
    spaced = tmp_path / "spaced.wav"
    spaced.write_bytes(b" \r\n\t<html>also markup</html>")
    with pytest.raises(ValueError, match="HTML/XML"):
        sample_io.validate_sample(spaced)
    text = tmp_path / "notes.wav"
    text.write_bytes(b"meeting notes: review the mixdown at 10am")
    with pytest.raises(ValueError, match="plain text"):
        sample_io.validate_sample(text)
    junk = tmp_path / "junk.wav"
    junk.write_bytes(bytes([0x01, 0x02, 0x03, 0x04] * 8))
    with pytest.raises(ValueError, match="Unrecognized file format"):
        sample_io.validate_sample(junk)


def test_validate_rejects_oversize(tmp_path, monkeypatch):
    monkeypatch.setattr(sample_io, "SAMPLE_MAX_BYTES", 64)
    src = tmp_path / "big.wav"
    _sine_pcm16(src, seconds=0.01)
    assert src.stat().st_size > 64
    with pytest.raises(ValueError, match="above the 64-byte limit"):
        sample_io.validate_sample(src)


# ---------------------------------------------------------------------------
# import_sample: copy, sidecar, idempotency, collisions, traversal
# ---------------------------------------------------------------------------


def test_import_copies_and_writes_sidecar(tmp_path):
    src = _valid_wav(tmp_path)
    result = sample_io.import_sample(src, user_data_dir=tmp_path / "ud")
    dest = Path(result["destination_path"])
    assert result["ok"] is True
    assert result["idempotent_reuse"] is False
    assert result["format"] == "wav"
    assert dest == tmp_path / "ud" / "fLMCP" / "imported_samples" / "kick.wav"
    assert dest.is_file() and dest.read_bytes() == src.read_bytes()
    assert src.is_file()  # copy, never move
    sidecar = json.loads(Path(result["sidecar_path"]).read_text(encoding="utf-8"))
    assert sidecar["source_path"] == str(src)
    assert sidecar["retrieved_utc"].endswith("Z")
    assert sidecar["sha256"] == result["sha256"]
    assert sidecar["size_bytes"] == result["size_bytes"]
    assert sidecar["format"] == "wav"
    assert sidecar["importer"] == "flmcp"
    assert sidecar["license"] is None
    assert sidecar["author"] is None
    assert sidecar["attached_projects"] == []
    assert result["sample_rate"] == 44100 and result["channels"] == 1


def test_import_idempotent_reuse_same_hash(tmp_path):
    src = _valid_wav(tmp_path)
    first = sample_io.import_sample(src, user_data_dir=tmp_path / "ud")
    sidecar_before = Path(first["sidecar_path"]).read_bytes()
    second = sample_io.import_sample(src, user_data_dir=tmp_path / "ud")
    assert second["destination_path"] == first["destination_path"]
    assert second["idempotent_reuse"] is True
    assert Path(second["sidecar_path"]).read_bytes() == sidecar_before


def test_import_collision_different_content_refused(tmp_path):
    src = _valid_wav(tmp_path)
    sample_io.import_sample(src, user_data_dir=tmp_path / "ud")
    other_dir = tmp_path / "pack2"
    other_dir.mkdir()
    _constant_pcm16(other_dir / "kick.wav", n=100, value=-9000)
    with pytest.raises(ValueError, match="different content") as exc:
        sample_io.import_sample(other_dir / "kick.wav", user_data_dir=tmp_path / "ud")
    msg = str(exc.value)
    assert "existing sha256=" in msg and "incoming sha256=" in msg


def test_import_sanitizes_spaces_and_keeps_managed_layout(tmp_path):
    src = _valid_wav(tmp_path, name="big kick (final).wav")
    result = sample_io.import_sample(src, user_data_dir=tmp_path / "ud")
    dest = Path(result["destination_path"])
    assert dest.name == "big_kick_(final).wav"
    assert dest.parent == tmp_path / "ud" / "fLMCP" / "imported_samples"


def test_import_refuses_traversal_shaped_names(tmp_path):
    dotted = tmp_path / "a..b.wav"
    _sine_pcm16(dotted)
    with pytest.raises(ValueError, match="parent-directory"):
        sample_io.import_sample(dotted, user_data_dir=tmp_path / "ud")
    percent = tmp_path / "evil%2e%2e.wav"
    _sine_pcm16(percent)
    with pytest.raises(ValueError, match="percent-encoding"):
        sample_io.import_sample(percent, user_data_dir=tmp_path / "ud")


def test_destination_name_rejects_drive_unc_control_and_reserved():
    with pytest.raises(ValueError, match="drive-letter"):
        sample_io._destination_name("C:evil.wav")
    with pytest.raises(ValueError, match="drive-letter"):
        sample_io._destination_name("note.wav:hidden")
    with pytest.raises(ValueError, match="control characters"):
        sample_io._destination_name("bad\x01name.wav")
    with pytest.raises(ValueError, match="reserved Windows"):
        sample_io._destination_name("CON.wav")
    with pytest.raises(ValueError, match="Unsafe destination name"):
        sample_io._destination_name("..")
    assert sample_io._destination_name("Amen Break v2.wav") == "Amen_Break_v2.wav"


def test_import_rejects_invalid_samples_before_copying(tmp_path):
    bad = tmp_path / "bad.wav"
    bad.write_bytes(b"PK\x03\x04 not audio")
    ud = tmp_path / "ud"
    with pytest.raises(ValueError, match="ZIP archive"):
        sample_io.import_sample(bad, user_data_dir=ud)
    assert not (ud / "fLMCP" / "imported_samples").exists()


# ---------------------------------------------------------------------------
# import_sample(attach=...): offline copy-on-write project enrichment
# ---------------------------------------------------------------------------


def _project(tmp_path: Path) -> Path:
    proj = tmp_path / "proj.flp"
    flp_builder.build_flp(
        str(proj), channels=[{"name": "Base", "kind": "sampler", "mixer_track": 1}], dry_run=False
    )
    return proj


def test_attach_sampler_channel_verifies_inspect_and_audit(tmp_path):
    src = _valid_wav(tmp_path)
    proj = _project(tmp_path)
    result = sample_io.import_sample(
        src,
        user_data_dir=tmp_path / "ud",
        attach={"flp_path": str(proj), "channel_name": "Kick", "mixer_track": 2, "kind": "sampler"},
    )
    attach = result["attach"]
    assert attach["verified"] is True
    assert attach["kind"] == "sampler" and attach["mixer_track"] == 2
    out = Path(attach["flp_output_path"])
    assert out.name == "proj.fLMCP-attached.flp"
    assert out != proj and proj.is_file()  # source .flp untouched
    info = flp_parser.inspect_flp(out)
    assert info["ok"] is True
    channel = next(c for c in info["channels"] if c["name"] == "Kick")
    assert Path(channel["sample_path"]) == Path(result["destination_path"])
    assert channel["mixer_track"] == 2
    audit = flp_writer.audit_flp(out)
    assert audit["counts"]["found_samples"] >= 1
    assert audit["counts"]["missing_samples"] == 0
    sidecar = json.loads(Path(result["sidecar_path"]).read_text(encoding="utf-8"))
    assert str(out) in sidecar["attached_projects"]


def test_attach_audio_clip_kind(tmp_path):
    src = _valid_wav(tmp_path)
    proj = _project(tmp_path)
    result = sample_io.import_sample(
        src,
        user_data_dir=tmp_path / "ud",
        attach={"flp_path": str(proj), "channel_name": "Sting", "kind": "audio_clip"},
    )
    info = flp_parser.inspect_flp(result["attach"]["flp_output_path"])
    channel = next(c for c in info["channels"] if c["name"] == "Sting")
    assert Path(channel["sample_path"]) == Path(result["destination_path"])


def test_attach_default_channel_name_and_explicit_output_path(tmp_path):
    src = _valid_wav(tmp_path)
    proj = _project(tmp_path)
    explicit_out = tmp_path / "enriched.flp"
    result = sample_io.import_sample(
        src,
        user_data_dir=tmp_path / "ud",
        attach={"flp_path": str(proj), "output_path": str(explicit_out)},
    )
    assert Path(result["attach"]["flp_output_path"]) == explicit_out
    assert result["attach"]["channel_name"] == "kick"  # dest stem


def test_attach_missing_flp_refused(tmp_path):
    src = _valid_wav(tmp_path)
    with pytest.raises(ValueError, match="flp_path not found"):
        sample_io.import_sample(
            src, user_data_dir=tmp_path / "ud", attach={"flp_path": str(tmp_path / "no.flp")}
        )
    with pytest.raises(ValueError, match="kind must be"):
        sample_io.import_sample(
            src,
            user_data_dir=tmp_path / "ud",
            attach={"flp_path": str(_project(tmp_path)), "kind": "synth"},
        )


def test_attach_failure_rolls_back_fresh_import(tmp_path):
    src = _valid_wav(tmp_path)
    garbage = tmp_path / "garbage.flp"
    garbage.write_bytes(b"definitely not an flp")
    ud = tmp_path / "ud"
    with pytest.raises(ValueError, match="attach failed"):
        sample_io.import_sample(src, user_data_dir=ud, attach={"flp_path": str(garbage)})
    dest = ud / "fLMCP" / "imported_samples" / "kick.wav"
    assert not dest.exists()
    assert not dest.with_name(dest.name + ".prov.json").exists()
    assert garbage.is_file() and src.is_file()


# ---------------------------------------------------------------------------
# fade_sample
# ---------------------------------------------------------------------------


def _read_pcm16(path: Path, channels: int = 1) -> list[int]:
    with wave.open(str(path), "rb") as w:
        raw = w.readframes(w.getnframes())
    return list(struct.unpack("<" + "h" * (len(raw) // 2), raw))


def test_fade_shapes_linear_ramps_on_pcm16(tmp_path):
    src = tmp_path / "tone.wav"
    n = _constant_pcm16(src, n=8820, rate=44100)  # 0.2 s constant amplitude
    fin_expected = 4410  # 0.1 s fade-in, fade-out
    result = sample_io.fade_sample(src, fade_in=0.1, fade_out=0.1)
    assert result["samples_faded_in"] == fin_expected
    assert result["samples_faded_out"] == fin_expected
    out = Path(result["output_path"])
    assert out.name == "tone.faded.wav"
    assert out != src and src.read_bytes() != out.read_bytes()
    values = _read_pcm16(out)
    assert len(values) == n
    # Fade-in gain is (i+1)/n: first sample near zero, ramp reaches full by frame fin.
    assert abs(values[0]) <= 12000 / fin_expected + 1
    assert abs(values[fin_expected - 1] - 12000) <= 1
    mid = fin_expected // 2
    assert abs(values[mid] - int(round(12000 * (mid + 1) / fin_expected))) <= 2
    # Fade-out gain is (n-1-i)/n: final sample is exactly zero.
    assert values[-1] == 0
    fade_out_first = values[n - fin_expected]
    assert abs(fade_out_first - int(round(12000 * (fin_expected - 1) / fin_expected))) <= 2


def test_fade_stereo_float32(tmp_path):
    src = tmp_path / "pad.wav"
    n = _constant_float32(src, n=4800, rate=48000, channels=2)
    result = sample_io.fade_sample(src, fade_in=0.02, fade_out=0.02)
    assert result["samples_faded_in"] == 960 and result["samples_faded_out"] == 960
    info = sample_io.validate_sample(result["output_path"])
    assert info["format"] == "wav" and info["channels"] == 2
    data = Path(result["output_path"]).read_bytes()
    data_offset = data.index(b"data") + 8
    values = struct.unpack_from("<" + "f" * (2 * n), data, data_offset)
    assert values[0] == pytest.approx(0.5 / 960, abs=1e-6)
    assert values[-1] == 0.0
    # First sample of the fade-out region: gain (960-1-0)/960.
    assert values[2 * (n - 960)] == pytest.approx(0.5 * 959 / 960, abs=1e-6)


def test_fade_clamps_to_file_length_and_uses_new_file(tmp_path):
    src = tmp_path / "short.wav"
    n = _constant_pcm16(src, n=200, rate=44100)
    result = sample_io.fade_sample(src, fade_in=10.0, fade_out=10.0)
    assert result["samples_faded_in"] == n
    assert result["samples_faded_out"] == n
    values = _read_pcm16(Path(result["output_path"]))
    assert values[-1] == 0
    # source untouched
    with wave.open(str(src), "rb") as w:
        raw = w.readframes(w.getnframes())
    assert list(struct.unpack("<" + "h" * (len(raw) // 2), raw)) == [12000] * n


def test_fade_refuses_non_pcm_and_unsupported_width(tmp_path):
    ogg_src = tmp_path / "factory.wav"
    ogg_src.write_bytes(_ogg_wav_bytes())
    with pytest.raises(ValueError, match="plain PCM/float WAV"):
        sample_io.fade_sample(ogg_src, fade_in=0.01)
    flac_src = tmp_path / "take.flac"
    flac_src.write_bytes(_flac_bytes())
    with pytest.raises(ValueError, match="plain PCM/float WAV"):
        sample_io.stretch_sample(flac_src, rate=1.5)
    mp3_src = tmp_path / "take.mp3"
    mp3_src.write_bytes(b"ID3\x03\x00\x00\x00\x00\x00\x00")
    with pytest.raises(ValueError, match="plain PCM/float WAV"):
        sample_io.fade_sample(mp3_src, fade_out=0.01)
    eight_bit = tmp_path / "old.wav"
    _pcm8_wav(eight_bit)
    with pytest.raises(ValueError, match="16-bit PCM and 32-bit float"):
        sample_io.fade_sample(eight_bit, fade_in=0.01)


def test_fade_refuses_zero_fades_in_place_and_existing_output(tmp_path):
    src = tmp_path / "tone.wav"
    _constant_pcm16(src, n=200)
    with pytest.raises(ValueError, match="both 0"):
        sample_io.fade_sample(src)
    with pytest.raises(ValueError, match="in place"):
        sample_io.fade_sample(src, fade_in=0.01, output_path=src)
    existing = tmp_path / "taken.wav"
    existing.write_bytes(b"occupied")
    with pytest.raises(ValueError, match="already exists"):
        sample_io.fade_sample(src, fade_in=0.01, output_path=existing)
    with pytest.raises(ValueError, match="finite number"):
        sample_io.fade_sample(src, fade_in=-0.5)


# ---------------------------------------------------------------------------
# stretch_sample
# ---------------------------------------------------------------------------


def test_stretch_changes_duration_within_tolerance(tmp_path):
    src = tmp_path / "tone.wav"
    _sine_pcm16(src, seconds=0.5, rate=44100)
    fast = sample_io.stretch_sample(src, rate=2.0)
    assert fast["sample_rate"] == 44100
    assert fast["output_duration_seconds"] == pytest.approx(0.25, rel=0.05)
    out = Path(fast["output_path"])
    assert out.name == "tone.stretched-2.wav"
    info = sample_io.validate_sample(out)
    assert info["format"] == "wav"
    assert info["duration_seconds"] == pytest.approx(0.25, rel=0.05)
    slow = sample_io.stretch_sample(src, rate=0.5)
    assert slow["output_duration_seconds"] == pytest.approx(1.0, rel=0.05)


def test_stretch_refuses_out_of_bounds_rates(tmp_path):
    src = tmp_path / "tone.wav"
    _sine_pcm16(src, seconds=0.05)
    for bad in (0.2, 4.5, -1.0, float("nan")):
        with pytest.raises(ValueError, match="rate"):
            sample_io.stretch_sample(src, rate=bad)


def test_stretch_refuses_in_place_and_existing_output(tmp_path):
    src = tmp_path / "tone.wav"
    _sine_pcm16(src, seconds=0.05)
    existing = tmp_path / "gone.wav"
    existing.write_bytes(b"occupied")
    with pytest.raises(ValueError, match="already exists"):
        sample_io.stretch_sample(src, rate=1.5, output_path=existing)
    with pytest.raises(ValueError, match="in place"):
        sample_io.stretch_sample(src, rate=1.5, output_path=src)
