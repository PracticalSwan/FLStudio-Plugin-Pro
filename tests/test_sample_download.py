"""Exercise sample downloads against a local loopback HTTP fixture server.

No external network is used: every request in this module hits a stdlib
``http.server`` bound to 127.0.0.1:0, or fails before connecting. The product
code enforces https:// everywhere, so an autouse fixture substitutes only the
TLS framing: approved https://loopback URLs are rewritten onto the plain-HTTP
fixture server at open time. Allowlist checks, redirect validation, sniffing
and size limits all run against real URLs end to end.
"""

from __future__ import annotations

import hashlib
import json
import struct
import sys
import threading
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from fl_studio_mcp import sample_download

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def _wav_bytes(data: bytes = b"\x00\x00\xfe\xff") -> bytes:
    """A minimal but well-formed PCM WAV file (44-byte canonical header)."""
    header = b"RIFF" + struct.pack("<I", 36 + len(data)) + b"WAVE"
    fmt = b"fmt " + struct.pack("<IHHIIHH", 16, 1, 1, 44100, 88200, 2, 16)
    data_chunk = b"data" + struct.pack("<I", len(data))
    return header + fmt + data_chunk + data


def _chunked_lie_response(payload: bytes, declared: int) -> bytes:
    """Raw HTTP/1.1 response that declares a small Content-Length but ships the
    body chunked, so a naive client trusts the header while the counter sees
    far more bytes (RFC 9112 forbids sending both; a hostile server would)."""
    out = b"\r\n".join([
        b"HTTP/1.1 200 OK",
        b"Content-Type: audio/wav",
        b"Content-Length: %d" % declared,
        b"Transfer-Encoding: chunked",
        b"Connection: close",
        b"",
        b"",
    ])
    index = 0
    while index < len(payload):
        part = payload[index:index + 997]
        out += b"%x\r\n%s\r\n" % (len(part), part)
        index += 997
    return out + b"0\r\n\r\n"


class _FixtureStore:
    """Routes (path -> response spec) and a request log for one test server."""

    def __init__(self, base_url: str) -> None:
        # base_url is in allowlist space (https://); the loopback opener shim
        # rewrites it onto the plain-HTTP server at open time.
        self.base_url = base_url
        self.routes: dict[str, dict] = {}
        self.requests: list[str] = []
        self.lock = threading.Lock()

    def route(
        self, path: str, *, status: int = 200, headers: dict | None = None, body: bytes = b""
    ) -> None:
        self.routes[path] = {"status": status, "headers": dict(headers or {}), "body": body}

    def raw(self, path: str, payload: bytes) -> None:
        self.routes[path] = {"raw": payload}


def _make_handler() -> type[BaseHTTPRequestHandler]:
    class _Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args: object) -> None:  # keep pytest output clean
            pass

        def do_GET(self) -> None:  # noqa: N802 (http.server naming)
            fixture: _FixtureStore = self.server.fixture  # type: ignore[attr-defined]
            with fixture.lock:
                fixture.requests.append(self.path)
            route = fixture.routes.get(self.path)
            if route is None:
                self.send_response(404)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if "raw" in route:
                self.close_connection = True
                self.wfile.write(route["raw"])
                return
            body = route["body"]
            self.send_response(route["status"])
            for name, value in route["headers"].items():
                self.send_header(name, value)
            if not any(name.casefold() == "content-length" for name in route["headers"]):
                self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    return _Handler


class _QuietServer(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address) -> None:
        exc = sys.exc_info()[1]
        if isinstance(exc, (ConnectionResetError, BrokenPipeError, TimeoutError)):
            return  # the downloader deliberately aborts mid-read in several tests
        super().handle_error(request, client_address)


@pytest.fixture
def sample_server():
    server = _QuietServer(("127.0.0.1", 0), _make_handler())
    port = server.server_address[1]
    fixture = _FixtureStore(f"https://127.0.0.1:{port}")
    server.fixture = fixture
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield fixture
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
        assert not thread.is_alive()


class _LoopbackTLSOpener:
    """Rewrite approved https://loopback URLs onto the plain-HTTP fixture.

    Only the TLS framing is substituted; allowlist space stays https:// so the
    product's scheme and prefix checks are exercised on real URLs.
    """

    def __init__(self, real) -> None:
        self._real = real

    def open(self, target, timeout=None):
        if not isinstance(target, urllib.request.Request):
            target = urllib.request.Request(target)
        parts = urllib.parse.urlsplit(target.full_url)
        if parts.scheme == "https" and (parts.hostname or "") in _LOOPBACK_HOSTS:
            rewritten = urllib.parse.urlunsplit(parts._replace(scheme="http"))
            target = urllib.request.Request(rewritten, headers=dict(target.header_items()))
        return self._real.open(target, timeout=timeout)


@pytest.fixture(autouse=True)
def loopback_https(monkeypatch):
    monkeypatch.setattr(sample_download, "_OPENER", _LoopbackTLSOpener(sample_download._OPENER))


def _approved_prefix(server: _FixtureStore, prefix_path: str = "/pack") -> str:
    return server.base_url + prefix_path


def _approve(tmp_path, server: _FixtureStore, license_value: str = "CC-BY-4.0", **kwargs):
    sources = tmp_path / "config" / "sample_sources.json"
    sample_download.approve_source(
        sources,
        _approved_prefix(server),
        license=license_value,
        license_url="https://example.com/licenses/cc-by-4",
        author="Fixture Author",
        notes="test fixture",
        **kwargs,
    )
    return sources


def test_approved_wav_download_success_and_provenance(tmp_path, sample_server):
    body = _wav_bytes()
    sample_server.route("/pack/kick.wav", headers={"Content-Type": "audio/wav"}, body=body)
    sources = _approve(tmp_path, sample_server)
    downloads = tmp_path / "downloads"
    url = f"{sample_server.base_url}/pack/kick.wav"

    result = sample_download.download_sample(url, sources_path=sources, dest_dir=downloads)

    expected_sha = hashlib.sha256(body).hexdigest()
    assert result == {
        "path": str(downloads / "kick.wav"),
        "format": "wav",
        "size_bytes": len(body),
        "sha256": expected_sha,
        "source_url": url,
        "license": "CC-BY-4.0",
    }
    assert (downloads / "kick.wav").read_bytes() == body
    prov = json.loads((downloads / "kick.wav.prov.json").read_text(encoding="utf-8"))
    assert prov.pop("retrieved_utc").endswith("Z")
    assert prov == {
        "source_url": url,
        "sha256": expected_sha,
        "size_bytes": len(body),
        "format": "wav",
        "license": "CC-BY-4.0",
        "license_url": "https://example.com/licenses/cc-by-4",
        "author": "Fixture Author",
        "importer": "flmcp",
    }


def test_unapproved_host_refused_without_network(tmp_path, sample_server, monkeypatch):
    sources = _approve(tmp_path, sample_server)

    class _Forbidden:
        def open(self, *args, **kwargs):
            raise AssertionError("network was attempted before allowlist approval")

    monkeypatch.setattr(sample_download, "_OPENER", _Forbidden())
    with pytest.raises(ValueError, match="not approved by the sample source allowlist"):
        sample_download.download_sample(
            "https://downloads.evil.example/one.wav",
            sources_path=sources,
            dest_dir=tmp_path / "downloads",
        )
    assert sample_server.requests == []


def test_redirect_to_unapproved_host_refused_mid_chain(tmp_path, sample_server):
    sample_server.route(
        "/pack/hop1.wav",
        status=302,
        headers={"Location": "https://evil.example/steal.wav"},
        body=b"",
    )
    sources = _approve(tmp_path, sample_server)

    with pytest.raises(ValueError, match="evil.example"):
        sample_download.download_sample(
            f"{sample_server.base_url}/pack/hop1.wav",
            sources_path=sources,
            dest_dir=tmp_path / "downloads",
        )
    assert sample_server.requests == ["/pack/hop1.wav"]  # the redirect target was never contacted


def test_redirect_chain_within_same_prefix_allowed(tmp_path, sample_server):
    body = _wav_bytes()
    sample_server.route("/pack/a", status=302, headers={"Location": "/pack/b"}, body=b"")
    sample_server.route("/pack/b", status=302, headers={"Location": "/pack/final.wav"}, body=b"")
    sample_server.route("/pack/final.wav", headers={"Content-Type": "audio/wav"}, body=body)
    sources = _approve(tmp_path, sample_server)
    downloads = tmp_path / "downloads"

    result = sample_download.download_sample(
        f"{sample_server.base_url}/pack/a", sources_path=sources, dest_dir=downloads
    )

    assert result["sha256"] == hashlib.sha256(body).hexdigest()
    assert result["path"] == str(downloads / "final.wav")
    assert result["source_url"] == f"{sample_server.base_url}/pack/a"
    assert sample_server.requests == ["/pack/a", "/pack/b", "/pack/final.wav"]


def test_oversize_content_length_refused(tmp_path, sample_server):
    sample_server.route(
        "/pack/big.wav",
        headers={"Content-Type": "audio/wav", "Content-Length": "2000"},
        body=b"x" * 64,
    )
    sources = _approve(tmp_path, sample_server)
    downloads = tmp_path / "downloads"

    with pytest.raises(ValueError, match="Content-Length 2000 exceeds"):
        sample_download.download_sample(
            f"{sample_server.base_url}/pack/big.wav",
            sources_path=sources,
            dest_dir=downloads,
            max_bytes=1024,
        )
    assert list(downloads.iterdir()) == []


def test_mid_stream_abort_on_lying_content_length(tmp_path, sample_server):
    payload = _wav_bytes(b"\x01\x02") + bytes(range(256)) * 8  # ~2.1 KB total
    sample_server.raw("/pack/lie.wav", _chunked_lie_response(payload, declared=64))
    sources = _approve(tmp_path, sample_server)
    downloads = tmp_path / "downloads"

    with pytest.raises(ValueError, match="mid-stream"):
        sample_download.download_sample(
            f"{sample_server.base_url}/pack/lie.wav",
            sources_path=sources,
            dest_dir=downloads,
            max_bytes=1024,
        )
    assert list(downloads.iterdir()) == []


def test_html_as_wav_refused(tmp_path, sample_server):
    page = b"<!DOCTYPE html><html><body>not a sample</body></html>"
    sample_server.route("/pack/page.wav", headers={"Content-Type": "text/html"}, body=page)
    sources = _approve(tmp_path, sample_server)

    with pytest.raises(ValueError, match="HTML/markup"):
        sample_download.download_sample(
            f"{sample_server.base_url}/pack/page.wav",
            sources_path=sources,
            dest_dir=tmp_path / "downloads",
        )
    assert list((tmp_path / "downloads").iterdir()) == []


def test_content_type_spoof_refused_by_magic_bytes(tmp_path, sample_server):
    exe = b"MZ" + b"\x90" * 64
    sample_server.route("/pack/fake.wav", headers={"Content-Type": "audio/wav"}, body=exe)
    sources = _approve(tmp_path, sample_server)

    with pytest.raises(ValueError) as excinfo:
        sample_download.download_sample(
            f"{sample_server.base_url}/pack/fake.wav",
            sources_path=sources,
            dest_dir=tmp_path / "downloads",
        )
    message = str(excinfo.value)
    assert "executable" in message and "MZ" in message
    assert "audio/wav" in message  # the header is recorded as evidence, never trusted
    assert list((tmp_path / "downloads").iterdir()) == []


def test_archive_bytes_refused(tmp_path, sample_server):
    sample_server.route(
        "/pack/pack.zip",
        headers={"Content-Type": "application/octet-stream"},
        body=b"PK\x03\x04" + b"\x00" * 32,
    )
    sources = _approve(tmp_path, sample_server)

    with pytest.raises(ValueError, match="ZIP archive"):
        sample_download.download_sample(
            f"{sample_server.base_url}/pack/pack.zip",
            sources_path=sources,
            dest_dir=tmp_path / "downloads",
        )
    assert list((tmp_path / "downloads").iterdir()) == []


def test_percent_encoded_traversal_filename_refused(tmp_path, sample_server):
    body = _wav_bytes()
    sample_server.route(
        "/pack/kick%2F..%2Fescape.wav", headers={"Content-Type": "audio/wav"}, body=body
    )
    sources = _approve(tmp_path, sample_server)
    downloads = tmp_path / "downloads"

    with pytest.raises(ValueError, match="path separator"):
        sample_download.download_sample(
            f"{sample_server.base_url}/pack/kick%2F..%2Fescape.wav",
            sources_path=sources,
            dest_dir=downloads,
        )
    assert list(downloads.rglob("*.wav")) == []  # nothing escaped anywhere


def test_idempotent_redownload_and_collision_refused(tmp_path, sample_server):
    first = _wav_bytes(b"\x01")
    sample_server.route("/pack/loop.wav", headers={"Content-Type": "audio/wav"}, body=first)
    sources = _approve(tmp_path, sample_server)
    downloads = tmp_path / "downloads"
    url = f"{sample_server.base_url}/pack/loop.wav"

    result1 = sample_download.download_sample(url, sources_path=sources, dest_dir=downloads)
    prov_path = downloads / "loop.wav.prov.json"
    prov_before = prov_path.read_text(encoding="utf-8")

    result2 = sample_download.download_sample(url, sources_path=sources, dest_dir=downloads)
    assert result1 == result2  # identical content is an idempotent success
    assert (downloads / "loop.wav").read_bytes() == first
    assert prov_path.read_text(encoding="utf-8") == prov_before  # provenance not rewritten

    second = _wav_bytes(b"\x02")
    sample_server.route("/pack/loop.wav", headers={"Content-Type": "audio/wav"}, body=second)
    with pytest.raises(ValueError) as excinfo:
        sample_download.download_sample(url, sources_path=sources, dest_dir=downloads)
    message = str(excinfo.value)
    assert "refusing to overwrite" in message
    assert hashlib.sha256(first).hexdigest() in message
    assert hashlib.sha256(second).hexdigest() in message
    assert (downloads / "loop.wav").read_bytes() == first  # the original file is untouched


def test_load_sources_refuses_bad_entries(tmp_path):
    missing_license = tmp_path / "missing_license.json"
    missing_license.write_text(
        json.dumps([{"url_prefix": "https://example.com/samples", "author": "A"}]),
        encoding="utf-8",
    )
    with pytest.raises(ValueError) as excinfo:
        sample_download.load_sources(missing_license)
    assert "license" in str(excinfo.value) and "entry 0" in str(excinfo.value)

    plain_http = tmp_path / "plain_http.json"
    plain_http.write_text(
        json.dumps([{"url_prefix": "http://example.com/samples", "license": "CC0"}]),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="https://"):
        sample_download.load_sources(plain_http)


def test_approve_source_persists_and_is_honored(tmp_path, sample_server):
    sources = tmp_path / "config" / "sample_sources.json"
    assert sample_download.load_sources(sources) == []  # missing file = empty allowlist

    entry = sample_download.approve_source(
        sources, _approved_prefix(sample_server), license="CC0-1.0"
    )
    assert entry["license"] == "CC0-1.0"
    loaded = sample_download.load_sources(sources)
    assert len(loaded) == 1
    assert loaded[0]["url_prefix"] == _approved_prefix(sample_server)

    sample_download.approve_source(sources, _approved_prefix(sample_server), license="CC-BY-4.0")
    loaded = sample_download.load_sources(sources)
    assert len(loaded) == 1  # same prefix merges (replaces), never duplicates
    assert loaded[0]["license"] == "CC-BY-4.0"

    body = _wav_bytes()
    sample_server.route("/pack/ok.wav", headers={"Content-Type": "audio/wav"}, body=body)
    result = sample_download.download_sample(
        f"{sample_server.base_url}/pack/ok.wav",
        sources_path=sources,
        dest_dir=tmp_path / "downloads",
    )
    assert result["license"] == "CC-BY-4.0"  # the updated entry is honored end to end


def test_missing_allowlist_fails_closed(tmp_path, sample_server):
    body = _wav_bytes()
    sample_server.route("/pack/any.wav", headers={"Content-Type": "audio/wav"}, body=body)
    missing = tmp_path / "nowhere" / "sample_sources.json"

    assert sample_download.load_sources(missing) == []
    with pytest.raises(ValueError, match="allowlist is empty"):
        sample_download.download_sample(
            f"{sample_server.base_url}/pack/any.wav",
            sources_path=missing,
            dest_dir=tmp_path / "downloads",
        )
    assert sample_server.requests == []  # refusal happened before any connection


def test_redirect_chain_refused_at_the_cap(tmp_path, sample_server):
    # Seven same-prefix hops: the downloader follows at most _MAX_REDIRECTS,
    # refuses with the cap error, never reaches the 7th hop or the final file,
    # and leaves nothing behind in the destination directory.
    hops = [f"/pack/hop{n}" for n in range(1, 8)]
    chain = hops + ["/pack/final.wav"]
    for current, nxt in zip(hops, chain[1:]):
        sample_server.route(current, status=302, headers={"Location": nxt}, body=b"")
    sources = _approve(tmp_path, sample_server)
    downloads = tmp_path / "downloads"

    with pytest.raises(ValueError, match="more than 5 redirects"):
        sample_download.download_sample(
            f"{sample_server.base_url}/pack/hop1",
            sources_path=sources,
            dest_dir=downloads,
        )
    assert list(downloads.iterdir()) == []  # no file, no sidecar
    assert sample_server.requests == hops[:6]  # the 7th hop was never contacted
