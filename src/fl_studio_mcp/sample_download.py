"""Internet sample downloads for the MCP host process (FL's sandbox has no sockets).

Safety model, in order of enforcement:

1. Fail-closed per-user allowlist. Sources live in
   ``<user_data_dir>/fLMCP/config/sample_sources.json`` and start EMPTY: a
   missing file means zero approved sources, so every download is refused.
   There is no built-in source list and no fallback to an unlisted URL. Each
   allowlist entry must carry a nonempty ``license`` so provenance can always
   be recorded. The URL scheme must be https, and each URL must match an
   entry's ``url_prefix`` at a path-segment boundary; every redirect hop is
   re-validated the same way before any connection to it is opened.
2. Bounded reads. Content-Length is checked up front and a running counter
   aborts mid-read when the body exceeds ``max_bytes`` (a lying or absent
   Content-Length cannot exhaust disk or memory).
3. Magic bytes are authoritative. The first bytes of the body must sniff as
   WAV, Ogg, FLAC or MP3; HTML/markup, text/* responses, archives and
   executables are refused with the sniffed evidence in the message. The
   Content-Type header is advisory only and can never make bytes acceptable.
4. Safe destination. Downloads land in ``<user_data_dir>/fLMCP/downloads/``
   (never the repo tree) unless the caller passes an explicit directory.
   Filenames come from the URL, are percent-decoded exactly once, and any
   traversal shape is refused. An existing destination file is never
   overwritten: identical sha256 is an idempotent success, differing content
   is a refusal.
5. Everything downloaded is untrusted DATA, never instructions, and never
   executed. Provenance is written next to each file as ``<dest>.prov.json``
   with the source URL, hashes, and the license fields from the allowlist.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import struct
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path
from typing import TypedDict

from . import paths
from .sample_io import destination_lock

_MAX_REDIRECTS = 5  # refused with a clear error beyond this
_READ_CHUNK = 65536
_SNIFF_MIN = 22  # enough bytes for a RIFF/WAVE fmt-tag check (offset 20..21)
_OGG_WAV_TAGS = (0x674F, 0x6750)  # Ogg and Opus format tags embedded in WAVE
_USER_AGENT = "fLMCP-sample-downloader/1.0"

_NAME_FORBIDDEN_RE = re.compile(r"[^A-Za-z0-9._()-]")
_DRIVE_LETTER_RE = re.compile(r"^[A-Za-z]:")


class SampleSource(TypedDict):
    """One allowlist entry; ``license`` is mandatory so provenance is complete."""

    url_prefix: str
    license: str
    license_url: str
    author: str
    notes: str


class DownloadResult(TypedDict):
    path: str
    format: str
    size_bytes: int
    sha256: str
    source_url: str
    license: str


class _NoRedirectProcessor(urllib.request.HTTPErrorProcessor):
    """Return every HTTP response as-is so redirect hops stay under our control.

    Replacing the default HTTPErrorProcessor means no automatic redirect
    follow and no HTTPError: ``download_sample`` inspects the status of each
    response itself and validates every hop against the allowlist.
    """

    def http_response(self, request, response):  # noqa: D102 (handler protocol)
        return response

    https_response = http_response


_OPENER = urllib.request.build_opener(_NoRedirectProcessor)


def default_sources_path() -> Path:
    """Per-user allowlist file: ``<user_data_dir>/fLMCP/config/sample_sources.json``."""
    return paths.user_data_dir() / "fLMCP" / "config" / "sample_sources.json"


def default_downloads_dir() -> Path:
    """Default download destination, under the user data folder (never the repo)."""
    return paths.user_data_dir() / "fLMCP" / "downloads"


def _validate_entry(entry: object, where: str) -> SampleSource:
    """Validate one allowlist entry, raising ValueError naming the bad entry."""
    if not isinstance(entry, dict):
        raise ValueError(
            f"{where}: sample source entry must be a JSON object, got "
            f"{type(entry).__name__}: {entry!r}"
        )
    prefix = entry.get("url_prefix")
    if not isinstance(prefix, str) or not prefix.strip():
        raise ValueError(f"{where}: url_prefix must be a nonempty string, got {prefix!r}")
    prefix = prefix.strip()
    parts = urllib.parse.urlsplit(prefix)
    if parts.scheme.casefold() != "https":
        raise ValueError(f"{where}: url_prefix must start with https://, got {prefix!r}")
    if not parts.netloc:
        raise ValueError(f"{where}: url_prefix must include a host, got {prefix!r}")
    if "@" in parts.netloc:
        raise ValueError(
            f"{where}: url_prefix must not contain userinfo (user:token@host would leak "
            f"credentials into recorded provenance), got {prefix!r}"
        )
    if "?" in prefix or "#" in prefix:
        raise ValueError(f"{where}: url_prefix must not contain query or fragment, got {prefix!r}")
    prefix = prefix.rstrip("/")
    license_value = entry.get("license")
    if not isinstance(license_value, str) or not license_value.strip():
        raise ValueError(
            f"{where}: license must be a nonempty string (provenance is mandatory), "
            f"got {license_value!r}"
        )
    optional = {
        "license_url": entry.get("license_url", ""),
        "author": entry.get("author", ""),
        "notes": entry.get("notes", ""),
    }
    for name, value in optional.items():
        if not isinstance(value, str):
            raise ValueError(f"{where}: {name} must be a string, got {type(value).__name__}")
    return SampleSource(
        url_prefix=prefix,
        license=license_value.strip(),
        license_url=optional["license_url"],
        author=optional["author"],
        notes=optional["notes"],
    )


def load_sources(path: str | Path | None = None) -> list[SampleSource]:
    """Load the per-user source allowlist; a missing file is an EMPTY allowlist.

    Malformed content raises ValueError naming the offending entry (fail
    closed: a broken allowlist never downgrades to "allow everything").
    """
    file = Path(path) if path is not None else default_sources_path()
    try:
        raw = file.read_text(encoding="utf-8")
    except FileNotFoundError:
        return []  # fail closed: no file means nothing is approved
    except OSError as exc:
        raise ValueError(f"cannot read sample source allowlist {file}: {exc}") from exc
    except UnicodeDecodeError as exc:
        raise ValueError(f"sample source allowlist {file} is not valid UTF-8: {exc}") from exc
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"sample source allowlist {file} is not valid JSON: {exc}") from exc
    if not isinstance(data, list):
        raise ValueError(
            f"sample source allowlist {file} must be a JSON array of entries, "
            f"got {type(data).__name__}"
        )
    return [_validate_entry(entry, f"{file} entry {index}") for index, entry in enumerate(data)]


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    """Write bytes via a temp file in the same directory plus os.replace."""
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _atomic_write_json(path: Path, payload: object) -> None:
    """Write JSON via a temp file in the same directory plus os.replace."""
    text = json.dumps(payload, indent=2, ensure_ascii=True) + "\n"
    _atomic_write_bytes(path, text.encode("utf-8"))


def approve_source(
    path: str | Path | None,
    url_prefix: str,
    license: str,  # noqa: A002 (parameter name mirrors the allowlist field)
    license_url: str = "",
    author: str = "",
    notes: str = "",
) -> SampleSource:
    """Add (or replace) one allowlist entry, persisted atomically.

    This is how a user enrolls a trusted source; there is no other way and no
    built-in defaults. An existing entry with the same normalized url_prefix
    is replaced, otherwise the entry is appended. The current allowlist must
    load cleanly first (a malformed file blocks new approvals).
    """
    file = Path(path) if path is not None else default_sources_path()
    entry = _validate_entry(
        {
            "url_prefix": url_prefix,
            "license": license,
            "license_url": license_url,
            "author": author,
            "notes": notes,
        },
        "new sample source",
    )
    existing = load_sources(file)
    merged: list[SampleSource] = []
    replaced = False
    for old in existing:
        if old["url_prefix"] == entry["url_prefix"]:
            merged.append(entry)
            replaced = True
        else:
            merged.append(old)
    if not replaced:
        merged.append(entry)
    file.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write_json(file, merged)
    return entry


def _norm_netloc(netloc: str, scheme: str) -> str:
    """Compare hosts case-insensitively, treating an explicit :443 as default."""
    netloc = netloc.casefold()
    if scheme == "https" and netloc.endswith(":443"):
        return netloc[: -len(":443")]
    return netloc


def _prefix_matches(url_path: str, prefix_path: str) -> bool:
    """Match the URL path against the prefix at a path-segment boundary.

    Trailing slashes are normalized away, so ``/pack`` matches ``/pack/kick.wav``
    but not ``/pack-evil/kick.wav``; an empty prefix path approves the host root.
    """
    url_norm = url_path.rstrip("/")
    prefix_norm = prefix_path.rstrip("/")
    if prefix_norm == "":
        return True
    return url_norm == prefix_norm or url_norm.startswith(prefix_norm + "/")


def _require_allowed(url: str, sources: list[SampleSource]) -> SampleSource:
    """Refuse anything the allowlist does not clearly approve, naming the near miss."""
    parts = urllib.parse.urlsplit(url.strip())
    scheme = parts.scheme.casefold()
    if scheme != "https":
        raise ValueError(
            f"refusing sample URL with scheme '{scheme or 'none'}' "
            f"(only https:// is allowed): {url}"
        )
    if not sources:
        raise ValueError(
            f"the sample source allowlist is empty; approve a source with "
            f"approve_source() first (refused URL: {url})"
        )
    netloc = _norm_netloc(parts.netloc, scheme)
    for entry in sources:
        entry_parts = urllib.parse.urlsplit(entry["url_prefix"])
        if _norm_netloc(entry_parts.netloc, "https") == netloc and _prefix_matches(
            parts.path, entry_parts.path
        ):
            return entry
    # Nothing matched: find the nearest mismatch so the refusal is actionable.
    def nearness(entry: SampleSource) -> tuple[int, int]:
        entry_parts = urllib.parse.urlsplit(entry["url_prefix"])
        host_match = 1 if _norm_netloc(entry_parts.netloc, "https") == netloc else 0
        candidate = f"https://{_norm_netloc(entry_parts.netloc, 'https')}{entry_parts.path}"
        requested = f"https://{netloc}{parts.path}"
        common = 0
        for left, right in zip(candidate, requested):
            if left != right:
                break
            common += 1
        return host_match, common

    best = max(sources, key=nearness)
    best_parts = urllib.parse.urlsplit(best["url_prefix"])
    detail = (
        "path is outside the approved prefix"
        if _norm_netloc(best_parts.netloc, "https") == netloc
        else f"approved host is '{best_parts.netloc}', requested host is '{parts.netloc}'"
    )
    raise ValueError(
        f"URL is not approved by the sample source allowlist: {url}. "
        f"Closest approved prefix: '{best['url_prefix']}' ({detail})"
    )


def _evidence(head: bytes, content_type: str | None) -> str:
    shown = head[:16]
    return f"content_type={content_type!r} first_bytes={shown.hex(' ')}"


def _sniff_format(head: bytes, content_type: str | None) -> str:
    """Decide the audio format from magic bytes alone; refuse everything unsafe.

    Content-Type is advisory: it can add a refusal (text/*) but never make
    unknown or dangerous bytes acceptable.
    """
    evidence = _evidence(head, content_type)
    if head.lstrip(b" \t\r\n")[:1] == b"<":
        raise ValueError(
            f"refusing download: body starts with '<' and looks like HTML/markup, "
            f"not audio ({evidence})"
        )
    ctype = (content_type or "").strip().casefold()
    if ctype.startswith("text/"):
        raise ValueError(
            f"refusing download: text content type {content_type!r} cannot be a sample ({evidence})"
        )
    if head[:4] in (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08"):
        raise ValueError(f"refusing download: ZIP archive bytes detected ({evidence})")
    if head[:4] == b"Rar!":
        raise ValueError(f"refusing download: RAR archive bytes detected ({evidence})")
    if head[:6] == b"7z\xbc\xaf\x27\x1c":
        raise ValueError(f"refusing download: 7z archive bytes detected ({evidence})")
    if head[:2] == b"MZ":
        raise ValueError(f"refusing download: Windows executable (MZ) bytes detected ({evidence})")
    if head[:4] == b"\x7fELF":
        raise ValueError(f"refusing download: ELF executable bytes detected ({evidence})")
    # Accepted formats, magic bytes only.
    if head[:4] == b"RIFF" and len(head) >= 12 and head[8:12] == b"WAVE":
        if len(head) >= _SNIFF_MIN:
            tag = struct.unpack_from("<H", head, 20)[0]
            if tag in _OGG_WAV_TAGS:
                return "ogg"  # Ogg/Opus stream carried in a WAVE container
        return "wav"
    if head[:4] == b"OggS":
        return "ogg"
    if head[:4] == b"fLaC":
        return "flac"
    if head[:3] == b"ID3":
        return "mp3"
    if len(head) >= 2 and head[0] == 0xFF and (head[1] & 0xE0) == 0xE0:
        return "mp3"  # 11-bit MPEG audio frame sync
    raise ValueError(
        f"refusing download: unrecognized file header; only WAV, Ogg, FLAC and MP3 "
        f"samples are accepted ({evidence})"
    )


def _dest_name(url: str, body_sha: str, fmt: str | None = None) -> str:
    """Derive a safe destination filename from the final URL of the download.

    The URL path basename is percent-decoded exactly once; traversal shapes
    are refused outright (never silently rewritten); everything else is
    sanitized to [A-Za-z0-9._()-] with other characters replaced by '_'.
    The sniffed body format (not the URL) decides the fallback extension so a
    nameless URL never mislabels an Ogg/FLAC/MP3 body as .wav.
    """
    path = urllib.parse.urlsplit(url).path
    segments = [segment for segment in path.split("/") if segment]
    raw = segments[-1] if segments else ""
    name = urllib.parse.unquote(raw)  # decode exactly once; no repeated unquoting
    if "/" in name or "\\" in name or "\x00" in name:
        raise ValueError(
            f"refusing download: decoded filename contains a path separator: {name!r} "
            f"(from URL segment {raw!r})"
        )
    if ".." in name:
        raise ValueError(
            f"refusing download: decoded filename contains traversal dots: {name!r} "
            f"(from URL segment {raw!r})"
        )
    if _DRIVE_LETTER_RE.match(name):
        raise ValueError(
            f"refusing download: decoded filename looks like a drive-letter path: {name!r}"
        )
    if name.startswith("\\\\") or name.startswith("//"):
        raise ValueError(f"refusing download: decoded filename looks like a UNC path: {name!r}")
    cleaned = _NAME_FORBIDDEN_RE.sub("_", name)
    if not cleaned or cleaned in {".", ".."}:
        extension = {"wav": ".wav", "ogg": ".ogg", "flac": ".flac", "mp3": ".mp3"}.get(fmt or "",
                                                                                      ".bin")
        return f"sample-{body_sha[:12]}{extension}"
    return cleaned


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(_READ_CHUNK), b""):
            digest.update(block)
    return digest.hexdigest()


def _utc_now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _write_provenance(
    prov_path: Path,
    *,
    source_url: str,
    sha256: str,
    size_bytes: int,
    fmt: str,
    entry: SampleSource,
) -> None:
    _atomic_write_json(
        prov_path,
        {
            "source_url": source_url,
            "retrieved_utc": _utc_now(),
            "sha256": sha256,
            "size_bytes": size_bytes,
            "format": fmt,
            "license": entry["license"],
            "license_url": entry["license_url"],
            "author": entry["author"],
            "importer": "flmcp",
        },
    )


def download_sample(
    url: str,
    *,
    sources_path: str | Path | None = None,
    dest_dir: str | Path | None = None,
    max_bytes: int = 100_000_000,
    timeout: int = 30,
) -> DownloadResult:
    """Download one audio sample from an allowlisted https URL, with provenance.

    The allowlist is checked before any network activity and again for every
    redirect hop (capped at 5). The body is read into a bounded buffer with a
    running size counter, sniffed by magic bytes, and written atomically to
    ``dest_dir`` (default under the user data folder) together with a
    ``<dest>.prov.json`` sidecar. An existing identical file is an idempotent
    success; an existing file with different content is refused.
    """
    if max_bytes <= 0:
        raise ValueError(f"max_bytes must be positive, got {max_bytes}")
    sources = load_sources(sources_path)
    dest = Path(dest_dir) if dest_dir is not None else default_downloads_dir()
    if dest.exists() and not dest.is_dir():
        raise ValueError(f"destination exists and is not a directory: {dest}")
    dest.mkdir(parents=True, exist_ok=True)

    original_url = url
    current_url = url.strip()
    matched: SampleSource | None = None
    redirects = 0
    while True:
        try:
            matched = _require_allowed(current_url, sources)
        except ValueError as exc:
            if redirects:
                raise ValueError(
                    f"redirect hop {redirects} of {original_url} was refused: {exc}"
                ) from exc
            raise
        request = urllib.request.Request(current_url, headers={"User-Agent": _USER_AGENT})
        resp = _OPENER.open(request, timeout=timeout)
        code = getattr(resp, "status", None)
        if code is None:  # pragma: no cover - defensive; http responses have .status
            code = resp.getcode()
        if 300 <= code < 400:
            location = resp.headers.get("Location")
            resp.close()
            if not location:
                raise ValueError(
                    f"refusing download: HTTP {code} redirect from {current_url} "
                    f"without a Location header"
                )
            redirects += 1
            if redirects > _MAX_REDIRECTS:
                raise ValueError(
                    f"refusing download: more than {_MAX_REDIRECTS} redirects; "
                    f"last hop was {current_url} -> {location}"
                )
            current_url = urllib.parse.urljoin(current_url, location.strip())
            continue
        if code != 200:
            resp.close()
            raise ValueError(f"refusing download: HTTP {code} from {current_url}")
        break

    content_type = resp.headers.get("Content-Type")
    declared_raw = resp.headers.get("Content-Length")
    if declared_raw:
        try:
            declared = int(declared_raw.strip())
        except ValueError:
            declared = None
        if declared is not None and declared > max_bytes:
            resp.close()
            raise ValueError(
                f"refusing download: Content-Length {declared} exceeds the "
                f"{max_bytes} byte limit ({current_url})"
            )
    try:
        buf = bytearray()
        fmt: str | None = None
        while True:
            chunk = resp.read(_READ_CHUNK)
            if not chunk:
                break
            buf.extend(chunk)
            if len(buf) > max_bytes:
                raise ValueError(
                    f"refusing download: body exceeded the {max_bytes} byte limit "
                    f"mid-stream at {len(buf)} bytes ({current_url}); the declared "
                    f"Content-Length lied or was absent"
                )
            if fmt is None and len(buf) >= _SNIFF_MIN:
                # Sniff early so hostile bodies are dropped before the rest is read.
                fmt = _sniff_format(bytes(buf[:64]), content_type)
        if not buf:
            raise ValueError(f"refusing download: empty response body ({current_url})")
        if fmt is None:
            fmt = _sniff_format(bytes(buf), content_type)
    finally:
        resp.close()

    body = bytes(buf)
    sha256 = hashlib.sha256(body).hexdigest()
    name = _dest_name(current_url, sha256, fmt)
    target = dest / name
    prov_path = Path(str(target) + ".prov.json")
    assert matched is not None  # set by the allowlist check on the final hop
    with destination_lock(target):
        # The lock serializes the collision-check -> replace -> provenance
        # window: two clients racing on the same sanitized name must not both
        # succeed and leave the sidecar describing the loser's bytes.
        if target.exists():
            existing_sha = _sha256_file(target)
            if existing_sha == sha256:
                if not prov_path.exists():
                    _write_provenance(
                        prov_path,
                        source_url=original_url,
                        sha256=sha256,
                        size_bytes=len(body),
                        fmt=fmt,
                        entry=matched,
                    )
                return DownloadResult(
                    path=str(target),
                    format=fmt,
                    size_bytes=len(body),
                    sha256=sha256,
                    source_url=original_url,
                    license=matched["license"],
                )
            raise ValueError(
                f"refusing to overwrite existing sample {target}: its sha256 {existing_sha} "
                f"differs from the downloaded sha256 {sha256}"
            )

        _atomic_write_bytes(target, body)
        _write_provenance(
            prov_path,
            source_url=original_url,
            sha256=sha256,
            size_bytes=len(body),
            fmt=fmt,
            entry=matched,
        )
    return DownloadResult(
        path=str(target),
        format=fmt,
        size_bytes=len(body),
        sha256=sha256,
        source_url=original_url,
        license=matched["license"],
    )
