"""Offline sample validation, import, and WAV transformation.

FLP projects reference samples by PATH (event 196 ``FL_SamplePath``); the live
API has no way to attach audio to a running FL Studio instance, so everything
in this module is offline-first: files are identified by magic bytes (never by
extension), imports copy (never move) into the per-user managed dir
``<user_data_dir>/fLMCP/imported_samples/``, and project attachment enriches a
COPY of the saved ``.flp`` via :func:`flp_builder.build_flp` copy-on-write.
No network access, no live bridge calls, no in-place edits of user media.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import math
import os
import re
import shutil
import stat
import struct
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import flp_builder, flp_parser, flp_writer, paths

SAMPLE_MAX_BYTES = 100 * 1024 * 1024  # 100 MiB import/validation ceiling
MIN_SAMPLE_RATE = 100  # Hz; anything lower cannot be replayed sensibly
MAX_SAMPLE_RATE = 768000  # Hz; covers high-speed field recorders up to 768 kHz
MAX_RIFF_CHUNKS = 4096  # mirrors fl_render's bound on pathological chunk spam

# FL Studio stores ~94% of factory WAVs as Ogg Vorbis/Opus wrapped in a RIFF
# container (fmt tag 0x674F / 0x6750). Structurally RIFF, but block-align and
# byte-rate fields are not PCM-consistent, so the walker relaxes those checks.
_OGG_WAV_TAGS = (0x674F, 0x6750)
_WAVE_SUBFORMAT_GUID_TAIL = b"\x00\x00\x10\x00\x80\x00\x00\xaa\x00\x38\x9b\x71"

_ARCHIVE_MAGICS: tuple[tuple[bytes, str], ...] = (
    (b"PK\x03\x04", "ZIP archive"),
    (b"PK\x05\x06", "ZIP archive (empty)"),
    (b"PK\x07\x08", "ZIP archive (spanned)"),
    (b"Rar!\x1a\x07", "RAR archive"),
    (b"7z\xbc\xaf\x27\x1c", "7z archive"),
    (b"MZ", "Windows executable"),
    (b"\x7fELF", "ELF executable"),
)

_DEST_NAME_ALLOWED = re.compile(r"[^A-Za-z0-9._()-]")
_WINDOWS_RESERVED = frozenset(
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)


# ---------------------------------------------------------------------------
# Strict RIFF walking (pattern reused from fl_render._output_looks_complete)
# ---------------------------------------------------------------------------


def _walk_riff(data: bytes) -> dict[str, Any]:
    """Walk every RIFF chunk boundary and return fmt/data facts, or raise."""
    if len(data) < 12 or data[:4] != b"RIFF":
        raise ValueError("Not a RIFF/WAVE container (bad magic bytes)")
    if data[8:12] != b"WAVE":
        raise ValueError(f"RIFF container form {data[8:12]!r} is not WAVE audio")
    riff_end = struct.unpack_from("<I", data, 4)[0] + 8
    if riff_end != len(data):
        raise ValueError(
            f"RIFF size field ({riff_end}) does not match file size ({len(data)}); "
            "the file is truncated or corrupt"
        )
    fmt: dict[str, int] | None = None
    fmt_offset: int | None = None
    data_chunk: dict[str, int] | None = None
    pos = 12
    for _ in range(MAX_RIFF_CHUNKS):
        if pos == riff_end:
            break
        if pos + 8 > riff_end:
            raise ValueError("Truncated RIFF chunk header")
        kind, length = struct.unpack_from("<4sI", data, pos)
        body = pos + 8
        nxt = body + length + (length & 1)
        if nxt > riff_end:
            raise ValueError(f"RIFF chunk {kind!r} overruns the container end")
        if kind == b"fmt ":
            if fmt is not None or length < 16:
                raise ValueError("Duplicate or undersized fmt chunk")
            tag, channels, rate, byte_rate, align, bits = struct.unpack_from("<HHIIHH", data, body)
            fmt = {
                "tag": tag,
                "channels": channels,
                "rate": rate,
                "byte_rate": byte_rate,
                "align": align,
                "bits": bits,
                "length": length,
            }
            fmt_offset = body
        elif kind == b"data":
            if data_chunk is not None:
                raise ValueError("Multiple data chunks in one WAVE file")
            data_chunk = {"size": length, "offset": body}
        pos = nxt
    else:
        raise ValueError("RIFF chunk count exceeds sanity bound; file is corrupt or hostile")
    if fmt is None:
        raise ValueError("RIFF/WAVE file has no fmt chunk")
    if data_chunk is None:
        raise ValueError("RIFF/WAVE file has no data chunk")
    return {
        "fmt": fmt,
        "fmt_offset": fmt_offset,
        "data_offset": data_chunk["offset"],
        "data_size": data_chunk["size"],
    }


def _check_rate(rate: int, what: str) -> None:
    if not MIN_SAMPLE_RATE <= rate <= MAX_SAMPLE_RATE:
        raise ValueError(
            f"{what} sample rate {rate} Hz is outside the supported range "
            f"{MIN_SAMPLE_RATE}..{MAX_SAMPLE_RATE}"
        )


def _validate_pcm_wav(data: bytes, walk: dict[str, Any]) -> dict[str, Any]:
    """Strict PCM/IEEE-float validation; block-align and byte-rate must agree."""
    fmt = walk["fmt"]
    tag, channels, rate = fmt["tag"], fmt["channels"], fmt["rate"]
    bits, align, byte_rate = fmt["bits"], fmt["align"], fmt["byte_rate"]
    effective = tag
    if tag == 0xFFFE:  # WAVE_FORMAT_EXTENSIBLE: trust the subformat GUID instead
        if fmt["length"] < 40:
            raise ValueError("WAVE_FORMAT_EXTENSIBLE fmt chunk is too short for a subformat GUID")
        fmt_offset = walk["fmt_offset"]
        guid_tag = struct.unpack_from("<H", data, fmt_offset + 24)[0]
        # KSDK GUID layout at +24: Data1 (4 bytes; its low H is the effective
        # tag), Data2, Data3, Data4. The 12-byte constant is GUID[4:16] - the
        # slice was off by two (it included Data1's high H), so EVERY
        # extensible WAV was refused (found by the 2026-12-23 audit loop).
        guid_tail = data[fmt_offset + 28 : fmt_offset + 40]
        if guid_tail != _WAVE_SUBFORMAT_GUID_TAIL:
            raise ValueError("WAVE_FORMAT_EXTENSIBLE subformat GUID is not PCM/IEEE float")
        effective = guid_tag
    if effective not in (1, 3):
        raise ValueError(
            f"WAV encoding tag 0x{tag:04X} is not plain PCM (0x0001) or IEEE float (0x0003); "
            "decode/convert the file first"
        )
    if not channels:
        raise ValueError("WAV fmt chunk declares zero channels")
    _check_rate(rate, "WAV")
    if not bits:
        raise ValueError("WAV fmt chunk declares zero bits per sample")
    expected_align = channels * ((bits + 7) // 8)
    if align != expected_align:
        raise ValueError(
            f"WAV block align {align} does not match channels*bytes-per-sample ({expected_align})"
        )
    if byte_rate != rate * align:
        raise ValueError(
            f"WAV byte rate {byte_rate} does not match rate*block-align ({rate * align})"
        )
    data_size = walk["data_size"]
    if data_size <= 0:
        raise ValueError("WAV data chunk is empty")
    if data_size % align:
        raise ValueError(f"WAV data chunk size {data_size} is not a whole number of frames")
    frames = data_size // align
    if frames <= 0:
        raise ValueError("WAV data chunk contains zero frames")
    return {
        "format": "wav",
        "sample_rate": rate,
        "channels": channels,
        "duration_seconds": frames / rate,
        "bits": bits,
        "fmt_tag": effective,
    }


def _validate_ogg_wav(walk: dict[str, Any]) -> dict[str, Any]:
    """Ogg-in-WAV: structural walk only; frame counts need a real decoder."""
    fmt = walk["fmt"]
    channels, rate = fmt["channels"], fmt["rate"]
    if not channels:
        raise ValueError("Ogg-in-WAV fmt chunk declares zero channels")
    _check_rate(rate, "Ogg-in-WAV")
    if walk["data_size"] <= 0:
        raise ValueError("Ogg-in-WAV data chunk is empty")
    return {"format": "ogg_wav", "sample_rate": rate, "channels": channels}


def _validate_flac(data: bytes) -> dict[str, Any]:
    if len(data) < 42:
        raise ValueError("FLAC file is too short to contain a STREAMINFO block")
    # Bit 7 of the first metadata-block header is the LAST-BLOCK flag, NOT a
    # STREAMINFO marker: real encodes set it only on the final block, so
    # testing `flags & 0x80` here refused every multi-block FLAC (found live
    # by the 2026-12-23 audit workflow on a genuine Wikimedia FLAC). The block
    # TYPE (low 7 bits) being 0 IS the STREAMINFO check - STREAMINFO is
    # mandatory first by the FLAC format spec.
    flags = data[4]
    if (flags & 0x7F) != 0 or int.from_bytes(data[5:8], "big") < 34:
        raise ValueError("FLAC first metadata block is not STREAMINFO")
    si = data[8:42]
    packed = int.from_bytes(si[10:18], "big")
    rate = packed >> 44
    channels = ((packed >> 41) & 0x07) + 1
    total_samples = packed & ((1 << 36) - 1)
    _check_rate(rate, "FLAC")
    out: dict[str, Any] = {"format": "flac", "sample_rate": rate, "channels": channels}
    if total_samples > 0:
        out["duration_seconds"] = total_samples / rate
    return out


def _validate_ogg(data: bytes) -> dict[str, Any]:
    if len(data) < 28:
        raise ValueError("Ogg file is too short to contain a first page header")
    if data[4] != 0:
        raise ValueError(f"Unsupported Ogg page version {data[4]}")
    out: dict[str, Any] = {"format": "ogg"}
    # Best-effort Vorbis identification header inside the first page: after the
    # 27-byte page header + 1 segment table byte, packet layout is 0x01 "vorbis"
    # (7 bytes) + version (4) + channels (1 at offset 39) + rate (4 at 40..43).
    if data[28:35] == b"\x01vorbis" and len(data) >= 44:
        channels = data[39]
        rate = struct.unpack_from("<I", data, 40)[0]
        if channels:
            out["channels"] = channels
        if rate:
            _check_rate(rate, "Ogg Vorbis")
            out["sample_rate"] = rate
    return out


def _looks_like_text(head: bytes) -> str | None:
    """Return a rejection reason if the leading bytes read as text/markup."""
    stripped = head.lstrip()
    if stripped.startswith(b"<"):
        return "starts with markup ('<'), looks like HTML/XML, not audio"
    try:
        text = head[:512].decode("utf-8")
    except UnicodeDecodeError:
        return None
    if text and all(ch.isprintable() or ch.isspace() for ch in text):
        return "decodes as plain text with no audio signature; not a supported audio format"
    return None


def _identify(data: bytes) -> dict[str, Any]:
    """Magic-byte identification plus format-specific structural validation."""
    head = data[:16]
    for magic, label in _ARCHIVE_MAGICS:
        if head.startswith(magic):
            raise ValueError(f"File is a {label}, not audio")
    if head[:4] == b"RIFF":
        walk = _walk_riff(data)
        if walk["fmt"]["tag"] in _OGG_WAV_TAGS:
            return _validate_ogg_wav(walk)
        return _validate_pcm_wav(data, walk)
    if head[:4] == b"fLaC":
        return _validate_flac(data)
    if head[:4] == b"OggS":
        return _validate_ogg(data)
    if head[:3] == b"ID3" and len(data) >= 10:
        return {"format": "mp3"}
    if len(head) >= 4 and head[0] == 0xFF and (head[1] & 0xE0) == 0xE0:
        version = (head[1] >> 3) & 0x03
        layer = (head[1] >> 1) & 0x03
        bitrate_index = (head[2] >> 4) & 0x0F
        if version == 1 or layer == 0 or bitrate_index == 0x0F:
            raise ValueError("MPEG frame header has reserved bits set; file is corrupt")
        return {"format": "mp3"}
    text_reason = _looks_like_text(head)
    if text_reason:
        raise ValueError(f"File {text_reason}")
    raise ValueError(
        f"Unrecognized file format (leading bytes {head[:8].hex(' ')}); "
        "supported: PCM/float WAV, Ogg-in-WAV (FL factory), Ogg, FLAC, MP3"
    )


def _read_bounded(path: Path) -> bytes:
    """Read a regular file whole, enforcing the 0-byte and 100 MiB bounds."""
    try:
        info = path.lstat()
    except OSError as exc:
        raise ValueError(f"Cannot stat sample file {path}: {exc}") from exc
    if not stat.S_ISREG(info.st_mode):
        raise ValueError(f"Sample path is not a regular file: {path}")
    size = info.st_size
    if size == 0:
        raise ValueError("Sample file is 0 bytes; nothing to import")
    if size > SAMPLE_MAX_BYTES:
        raise ValueError(
            f"Sample file is {size} bytes, above the {SAMPLE_MAX_BYTES}-byte limit "
            f"({SAMPLE_MAX_BYTES // (1024 * 1024)} MiB)"
        )
    with path.open("rb") as fh:
        data = fh.read(size + 1)  # one extra byte detects concurrent growth
    if len(data) != size:
        raise ValueError("Sample file changed size while being read; retry on a stable copy")
    return data


@contextlib.contextmanager
def destination_lock(dest: Path, *, stale_seconds: float = 30.0, wait_seconds: float = 5.0):
    """Cross-process lock for one destination name (O_CREAT|O_EXCL creation).

    Serializes the collision-check -> atomic-replace -> provenance window so
    two concurrent clients downloading/importing different content under the
    same sanitized name cannot both report success and leave the sidecar
    describing the loser's bytes. A lock file older than ``stale_seconds`` is
    stolen (the owner process died mid-write); a fresh lock held longer than
    ``wait_seconds`` refuses with an actionable error instead of blocking.
    The lock carries an owner token, so a holder that overstayed long enough
    to be stolen cannot unlink the new owner's active lock on exit. Age uses
    the wall clock (no cross-process monotonic source); a system clock jump
    forward can mark a fresh lock stale - the steal is harmless for content
    because the data window itself is hash-guarded.
    """
    lock_path = dest.with_name(dest.name + ".lock")
    token = f"{os.getpid()}:{time.time_ns()}\n".encode("ascii")
    deadline = time.monotonic() + wait_seconds
    fd = None
    # O_BINARY (Windows) keeps the token bytes verbatim; a text-mode fd would
    # translate the newline and the owner check below would never match.
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0)
    while True:
        try:
            fd = os.open(lock_path, flags)
            os.write(fd, token)
            break
        except FileExistsError:
            try:
                if max(0.0, time.time() - lock_path.stat().st_mtime) > stale_seconds:
                    # Steal: os.remove then immediately retry the exclusive
                    # create - only one racer can win the re-create.
                    os.unlink(lock_path)
                    continue
            except OSError:
                pass  # vanished; the create retry below decides the winner
            if time.monotonic() > deadline:
                raise ValueError(
                    f"destination is busy: another download/import holds {lock_path}")
            time.sleep(0.05)
    try:
        yield
    finally:
        os.close(fd)
        try:
            # Remove the lock only while we still own it; a stolen-overstay
            # holder must never unlink the new owner's active lock.
            if lock_path.read_bytes() == token:
                os.unlink(lock_path)
        except OSError:
            pass


def _validate_and_read(path: str | os.PathLike) -> tuple[dict[str, Any], bytes]:
    src = Path(path).expanduser().resolve()
    if not src.is_file():
        raise ValueError(f"Sample file not found: {src}")
    data = _read_bounded(src)
    info = _identify(data)
    info["path"] = str(src)
    info["size_bytes"] = len(data)
    info["sha256"] = hashlib.sha256(data).hexdigest()
    return info, data


def validate_sample(path: str | os.PathLike) -> dict[str, Any]:
    """Validate an audio file by magic bytes and structure (never extension).

    Accepts plain PCM/float WAV (strict full-chunk RIFF walk), FL Studio's
    Ogg-Vorbis-in-WAV (fmt tag 0x674F/0x6750), bare Ogg, FLAC, and MP3.
    Rejects 0-byte/truncated files, archives, executables, text-as-audio,
    unknown formats, empty audio, and anything above ``SAMPLE_MAX_BYTES``.

    Returns ``{"path", "format", "sample_rate"?, "channels"?,
    "duration_seconds"?, "size_bytes", "sha256"}``. Raises ``ValueError`` with
    an actionable message on every rejection.
    """
    info, _ = _validate_and_read(path)
    return {k: v for k, v in info.items() if k not in ("bits", "fmt_tag")}


# ---------------------------------------------------------------------------
# Managed import dir, safe names, atomic writes
# ---------------------------------------------------------------------------


def imported_samples_dir(user_data_dir: str | os.PathLike | None = None) -> Path:
    """Managed import destination: ``<user_data_dir>/fLMCP/imported_samples/``."""
    base = Path(user_data_dir).expanduser() if user_data_dir else paths.user_data_dir()
    return base / "fLMCP" / "imported_samples"


def _destination_name(raw_name: str) -> str:
    """Sanitize a source basename for the managed dir; reject traversal shapes."""
    if not raw_name or raw_name.strip() in ("", ".", ".."):
        raise ValueError(f"Unsafe destination name: {raw_name!r}")
    if any(ord(c) < 32 or ord(c) == 127 for c in raw_name):
        raise ValueError(f"Destination name contains control characters: {raw_name!r}")
    if ":" in raw_name:
        raise ValueError(f"Destination name contains a drive-letter colon: {raw_name!r}")
    if "%" in raw_name:
        raise ValueError(
            f"Destination name contains percent-encoding (%2e-style traversal risk): {raw_name!r}"
        )
    if ".." in raw_name:
        raise ValueError(f"Destination name contains a parent-directory shape: {raw_name!r}")
    name = _DEST_NAME_ALLOWED.sub("_", raw_name)
    if not name or set(name) <= {"."}:
        raise ValueError(f"Destination name sanitizes to nothing usable: {raw_name!r}")
    if name.split(".")[0].upper() in _WINDOWS_RESERVED:
        raise ValueError(f"Destination name is a reserved Windows device name: {raw_name!r}")
    return name


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _write_atomic(target: Path, data: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".flmcp-io-", suffix=".tmp", dir=str(target.parent))
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.replace(tmp_name, target)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _unlink_quiet(target: Path) -> bool:
    try:
        os.unlink(target)
        return True
    except OSError:
        return False


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sidecar_payload(info: dict[str, Any], source: Path) -> dict[str, Any]:
    return {
        "source_path": str(source),
        "retrieved_utc": _utc_now_iso(),
        "sha256": info["sha256"],
        "size_bytes": info["size_bytes"],
        "format": info["format"],
        "importer": "flmcp",
        "license": None,
        "author": None,
        "attached_projects": [],
    }


def _write_sidecar(prov_path: Path, payload: dict[str, Any]) -> None:
    _write_atomic(prov_path, (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode("utf-8"))


# ---------------------------------------------------------------------------
# Project attachment (offline copy-on-write via flp_builder)
# ---------------------------------------------------------------------------


def _run_attach(attach: dict[str, Any], dest: Path, dest_dir: Path) -> dict[str, Any]:
    if not isinstance(attach, dict):
        raise ValueError("attach must be a dict with at least 'flp_path'")
    flp_raw = attach.get("flp_path")
    if not flp_raw:
        raise ValueError("attach requires 'flp_path' (an existing .flp to enrich)")
    flp_path = Path(str(flp_raw)).expanduser().resolve()
    if not flp_path.is_file():
        raise ValueError(f"attach flp_path not found: {flp_path}")
    kind = str(attach.get("kind", "sampler")).strip().lower()
    if kind not in ("sampler", "audio_clip"):
        raise ValueError("attach kind must be 'sampler' or 'audio_clip'")
    channel_name = str(attach.get("channel_name") or dest.stem)
    try:
        mixer_track = int(attach.get("mixer_track", 0))
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"attach mixer_track must be an integer: {attach.get('mixer_track')!r}"
        ) from exc
    if not 0 <= mixer_track <= 500:
        raise ValueError(f"attach mixer_track must be 0..500, got {mixer_track}")

    if attach.get("output_path"):
        out_path = Path(str(attach["output_path"])).expanduser().resolve()
    else:
        out_path = flp_path.with_name(f"{flp_path.stem}.fLMCP-attached.flp")
    if out_path == flp_path:
        raise ValueError("Refusing to overwrite the source .flp; pick a distinct output_path")

    spec = {
        "name": channel_name,
        "kind": kind,
        "sample_path": str(dest),
        "mixer_track": mixer_track,
    }
    built = flp_builder.build_flp(
        output_path=str(out_path), source_path=str(flp_path), channels=[spec], dry_run=False
    )

    verified = flp_parser.inspect_flp(out_path)
    if not verified.get("ok"):
        raise ValueError(f"Attach verification failed (inspect_flp): {verified.get('error')}")
    channel = next(
        (c for c in verified.get("channels", []) if str(c.get("name")) == channel_name), None
    )
    if channel is None:
        raise ValueError(
            f"Attach verification failed: channel {channel_name!r} not found in output"
        )
    stored = channel.get("sample_path")
    if not stored or Path(stored) != dest:
        raise ValueError(
            f"Attach verification failed: channel sample_path {stored!r} != destination {dest}"
        )
    audit = flp_writer.audit_flp(out_path, search_dirs=[str(dest_dir)])
    if not audit.get("ok"):
        raise ValueError(f"Attach verification failed (audit_flp): {audit.get('error')}")
    resolved = [Path(f.get("resolved_path", "")).resolve() for f in audit.get("found_samples", [])]
    if dest.resolve() not in resolved:
        raise ValueError(
            "Attach verification failed: audit_flp did not resolve the imported sample"
        )

    return {
        "flp_source_path": str(flp_path),
        "flp_output_path": str(out_path),
        "channel_name": channel_name,
        "kind": kind,
        "mixer_track": mixer_track,
        "flp_bytes": built.get("bytes"),
        "verified": True,
        "audit_found_samples": audit["counts"]["found_samples"],
    }


def _record_attachment(prov_path: Path, payload: dict[str, Any], flp_out: str) -> None:
    """Append the enriched project to the sidecar's attached_projects."""
    stored = payload
    if prov_path.exists():
        try:
            stored = json.loads(prov_path.read_text(encoding="utf-8"))
            if not isinstance(stored, dict):
                raise ValueError("sidecar root is not an object")
        except (OSError, ValueError):
            stored = payload  # corrupt sidecar: rebuild from the current import
    projects = stored.setdefault("attached_projects", [])
    if flp_out not in projects:
        projects.append(flp_out)
    _write_sidecar(prov_path, stored)


def import_sample(
    path: str | os.PathLike,
    *,
    user_data_dir: str | os.PathLike | None = None,
    attach: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Validate a sample and COPY it (never move) into the managed import dir.

    The destination name is the sanitized basename (only ``[A-Za-z0-9._()-]``
    survives); traversal shapes (``..``, drive letters, control characters,
    percent-encoding) are refused. Re-importing identical bytes (same sha256)
    is an idempotent reuse; a same-name collision with different content is
    refused with both hashes. A provenance sidecar ``<dest>.prov.json`` records
    the source path, retrieval time, and hashes. ``attach`` optionally enriches
    a COPY of an existing project via ``flp_builder.build_flp``; if attachment
    fails on a freshly imported sample, that sample is rolled back (removed)
    so no half-verified state is left behind.

    Raises ``ValueError`` with an actionable message on every refusal.
    """
    src = Path(path).expanduser().resolve()
    info, _ = _validate_and_read(src)
    dest_dir = imported_samples_dir(user_data_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / _destination_name(src.name)
    prov_path = dest.with_name(dest.name + ".prov.json")

    with destination_lock(dest):
        reused = False
        if dest.exists():
            if dest.is_dir():
                raise ValueError(f"Destination exists as a directory: {dest}")
            if dest.stat().st_size != info["size_bytes"]:
                raise ValueError(_collision_message(dest, None, info["sha256"]))
            existing_hash = _hash_file(dest)
            if existing_hash == info["sha256"]:
                reused = True
            else:
                raise ValueError(_collision_message(dest, existing_hash, info["sha256"]))

        if not reused:
            fd, tmp_name = tempfile.mkstemp(prefix=".flmcp-import-", suffix=".tmp", dir=str(dest_dir))
            os.close(fd)
            try:
                shutil.copyfile(src, tmp_name)  # copy, never move
                copied_hash = _hash_file(Path(tmp_name))
                if copied_hash != info["sha256"]:
                    raise ValueError("Source file changed during import; retry on a stable copy")
                if dest.exists():
                    if _hash_file(dest) != info["sha256"]:
                        raise ValueError(_collision_message(dest, None, info["sha256"]))
                    reused = True
                if not reused:
                    os.replace(tmp_name, dest)
                else:
                    _unlink_quiet(Path(tmp_name))
            except Exception:
                _unlink_quiet(Path(tmp_name))
                raise

        if reused and prov_path.exists():
            try:
                payload = json.loads(prov_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                payload = _sidecar_payload(info, src)
            if not isinstance(payload, dict):
                payload = _sidecar_payload(info, src)
        else:
            payload = _sidecar_payload(info, src)
            _write_sidecar(prov_path, payload)

        attach_summary = None
        if attach is not None:
            try:
                attach_summary = _run_attach(attach, dest, dest_dir)
            except Exception as exc:
                note = ""
                if not reused:
                    removed = _unlink_quiet(dest) and _unlink_quiet(prov_path)
                    if not removed:
                        note = f" (rollback incomplete; imported file may remain at {dest})"
                raise ValueError(f"attach failed: {exc}{note}") from exc
            _record_attachment(prov_path, payload, attach_summary["flp_output_path"])

    summary: dict[str, Any] = {
        "ok": True,
        "source_path": str(src),
        "destination_path": str(dest),
        "sidecar_path": str(prov_path),
        "idempotent_reuse": reused,
        "format": info["format"],
        "size_bytes": info["size_bytes"],
        "sha256": info["sha256"],
        "attach": attach_summary,
    }
    for key in ("sample_rate", "channels", "duration_seconds"):
        if key in info:
            summary[key] = info[key]
    return summary


def _collision_message(dest: Path, existing_hash: str | None, incoming_hash: str) -> str:
    existing = existing_hash if existing_hash else "(different size)"
    return (
        f"Refusing to overwrite existing import with different content: {dest}\n"
        f"existing sha256={existing}, incoming sha256={incoming_hash}; "
        "rename the source file or remove the existing import"
    )


# ---------------------------------------------------------------------------
# Plain-WAV transforms (fade, time-stretch)
# ---------------------------------------------------------------------------


def _require_plain_wav(info: dict[str, Any], operation: str) -> dict[str, Any]:
    if info["format"] != "wav":
        raise ValueError(
            f"{operation} requires a plain PCM/float WAV file; this file is "
            f"{info['format']!r} (Ogg-in-WAV/Ogg/FLAC/MP3 must be converted first)"
        )
    return info


def _apply_fade_region(
    buf: bytearray, walk: dict[str, Any], start_frame: int, n_frames: int, mode: str
) -> None:
    """Scale one fade region in place; linear gains documented in fade_sample."""
    if n_frames <= 0:
        return
    channels = walk["fmt"]["channels"]
    is_int16 = walk["fmt"]["tag"] == 1 and walk["fmt"]["bits"] == 16
    code = "h" if is_int16 else "f"
    align = walk["fmt"]["align"]
    for f in range(n_frames):
        gain = (f + 1) / n_frames if mode == "in" else (n_frames - 1 - f) / n_frames
        offset = walk["data_offset"] + (start_frame + f) * align
        values = struct.unpack_from(f"<{channels}{code}", buf, offset)
        if is_int16:
            scaled = [max(-32768, min(32767, int(round(v * gain)))) for v in values]
            struct.pack_into(f"<{channels}h", buf, offset, *scaled)
        else:
            struct.pack_into(f"<{channels}f", buf, offset, *(v * gain for v in values))


def fade_sample(
    path: str | os.PathLike,
    *,
    fade_in: float = 0.0,
    fade_out: float = 0.0,
    output_path: str | os.PathLike | None = None,
) -> dict[str, Any]:
    """Apply linear fades to a plain 16-bit PCM or 32-bit float WAV.

    Writes a NEW file (never in-place; the source bytes are untouched).
    Fade-in gain over the first ``fade_in`` seconds is ``(i + 1) / n`` for
    frame ``i`` (first frame non-zero, last ramp frame reaches 1.0); fade-out
    gain is ``(n - 1 - i) / n`` (final frame reaches exactly 0). Regions are
    clamped to the file length and, when they overlap a short file, gains
    apply multiplicatively. Raises ``ValueError`` for non-PCM formats,
    unsupported sample widths, non-finite/negative durations, or an existing
    or source-equal output path.
    """
    src = Path(path).expanduser().resolve()
    info, data = _validate_and_read(src)
    _require_plain_wav(info, "fade_sample")
    for name, value in (("fade_in", fade_in), ("fade_out", fade_out)):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
            raise ValueError(f"{name} must be a finite number of seconds >= 0, got {value!r}")
        if not math.isfinite(value):
            raise ValueError(f"{name} must be a finite number of seconds, got {value!r}")
    if fade_in == 0 and fade_out == 0:
        raise ValueError("fade_in and fade_out are both 0; nothing to apply")

    walk = _walk_riff(data)
    fmt = walk["fmt"]
    # info["fmt_tag"] is the EFFECTIVE format code (WAVE_FORMAT_EXTENSIBLE
    # 0xFFFE resolved through its subformat GUID); the raw walked tag would
    # reject every extensible WAV that validate_sample accepts.
    effective_tag = info.get("fmt_tag", fmt["tag"])
    is_int16 = effective_tag == 1 and fmt["bits"] == 16
    is_float32 = effective_tag == 3 and fmt["bits"] == 32
    if not is_int16 and not is_float32:
        raise ValueError(
            f"fade_sample supports 16-bit PCM and 32-bit float WAV only; this file is "
            f"{fmt['bits']}-bit with encoding tag 0x{effective_tag:04X}"
        )
    rate = fmt["rate"]
    frames = walk["data_size"] // fmt["align"]
    fin = min(int(round(fade_in * rate)), frames) if fade_in > 0 else 0
    fout = min(int(round(fade_out * rate)), frames) if fade_out > 0 else 0

    buf = bytearray(data)
    _apply_fade_region(buf, walk, 0, fin, "in")
    _apply_fade_region(buf, walk, frames - fout, fout, "out")

    if output_path:
        out_path = Path(output_path).expanduser().resolve()
    else:
        out_path = src.with_name(f"{src.stem}.faded.wav")
    if out_path == src:
        raise ValueError("Refusing to fade in place: output_path must differ from the source file")
    if out_path.exists():
        raise ValueError(f"output_path already exists: {out_path}")
    _write_atomic(out_path, bytes(buf))

    result = validate_sample(out_path)
    if result["format"] != "wav":  # defensive; a patched RIFF must stay a WAV
        raise ValueError("Fade output failed validation")
    return {
        "output_path": str(out_path),
        "sha256": result["sha256"],
        "samples_faded_in": fin,
        "samples_faded_out": fout,
        "sample_rate": rate,
        "size_bytes": result["size_bytes"],
    }


def stretch_sample(
    path: str | os.PathLike,
    *,
    rate: float,
    output_path: str | os.PathLike | None = None,
) -> dict[str, Any]:
    """Time-stretch a plain WAV by ``rate`` (0.25..4.0; >1 is faster/shorter).

    Uses ``librosa.effects.time_stretch`` at the file's native sample rate and
    channel count, writes a NEW WAV (never in-place) with a matching PCM
    subtype, and validates the output the same way as ``validate_sample``.
    Raises ``ValueError`` for non-PCM input, out-of-bounds rates, existing or
    source-equal output paths, or a missing librosa install.
    """
    if isinstance(rate, bool) or not isinstance(rate, (int, float)) or not math.isfinite(rate):
        raise ValueError(f"rate must be a finite number, got {rate!r}")
    if not 0.25 <= rate <= 4.0:
        raise ValueError(f"rate must be within 0.25..4.0 (1.0 = unchanged), got {rate}")
    src = Path(path).expanduser().resolve()
    info, data = _validate_and_read(src)
    _require_plain_wav(info, "stretch_sample")

    try:
        import librosa
    except ImportError as exc:  # pinned dependency; defensive only
        raise ValueError(
            "stretch_sample requires librosa; install the project's pinned requirements "
            f"(pip install -r requirements.txt): {exc}"
        ) from exc
    try:
        import soundfile as sf
    except ImportError as exc:
        raise ValueError(f"stretch_sample requires soundfile (librosa dependency): {exc}") from exc

    walk = _walk_riff(data)
    fmt = walk["fmt"]
    # Same effective-tag rule as fade_sample: extensible (0xFFFE) WAVs carry
    # their real encoding in the subformat GUID, already resolved by the
    # validator into info["fmt_tag"].
    effective_tag = info.get("fmt_tag", fmt["tag"])
    if effective_tag == 3:
        subtype = "FLOAT" if fmt["bits"] == 32 else "DOUBLE"
    elif fmt["bits"] == 8:
        subtype = "PCM_U8"
    elif fmt["bits"] == 16:
        subtype = "PCM_16"
    elif fmt["bits"] == 24:
        subtype = "PCM_24"
    elif fmt["bits"] == 32:
        subtype = "PCM_32"
    else:
        raise ValueError(f"stretch_sample cannot map {fmt['bits']}-bit WAV to a WAV subtype")

    y, sr = librosa.load(io.BytesIO(data), sr=None, mono=False)
    in_frames = int(y.shape[-1]) if y.ndim else 0
    if in_frames <= 0:
        raise ValueError("Sample contains no audio frames; nothing to stretch")
    stretched = librosa.effects.time_stretch(y, rate=rate)
    out_frames = int(stretched.shape[-1])
    expected = in_frames / rate
    if abs(out_frames - expected) > max(2, expected * 0.02):
        raise ValueError(
            f"Time-stretch produced {out_frames} frames, expected about {expected:.0f} "
            f"(input {in_frames} frames at rate {rate}); output rejected"
        )

    if output_path:
        out_path = Path(output_path).expanduser().resolve()
    else:
        out_path = src.with_name(f"{src.stem}.stretched-{rate:g}.wav")
    if out_path == src:
        raise ValueError(
            "Refusing to stretch in place: output_path must differ from the source file"
        )
    if out_path.exists():
        raise ValueError(f"output_path already exists: {out_path}")
    sf_data = stretched.T if stretched.ndim > 1 else stretched
    sf.write(str(out_path), sf_data, sr, subtype=subtype, format="WAV")

    result = validate_sample(out_path)
    return {
        "output_path": str(out_path),
        "sha256": result["sha256"],
        "rate": float(rate),
        "sample_rate": result.get("sample_rate", sr),
        "format": result["format"],
        "size_bytes": result["size_bytes"],
        "input_duration_seconds": in_frames / sr,
        "output_duration_seconds": out_frames / sr,
    }
