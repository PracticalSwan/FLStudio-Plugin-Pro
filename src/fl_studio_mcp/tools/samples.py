"""Sample validation, import and download tools (Batch 08).

All three paths are offline-first by design: FL's scripting API cannot set a
sample path or create channels live, so attachment happens on a saved `.flp`
copy via the transaction builder and the project is reopened afterwards.
Downloads run here, in the MCP host process (FL's sandbox has no sockets),
behind a fail-closed per-user source allowlist with magic-byte checking.
"""

from __future__ import annotations

from typing import Annotated, Any

from pydantic import Field

from ._meta import ToolRegistrar


def register(tools: ToolRegistrar) -> None:
    @tools.read("Validate Sample")
    def sample_validate(
        path: Annotated[str, Field(description="Path to an audio file to validate (WAV, Ogg-in-WAV, Ogg, FLAC, MP3).")],
    ) -> dict[str, Any]:
        """Sniff a file's real audio format from its bytes and report bounds plus a sha256.

        Extension is never trusted: the container is walked strictly, and archives,
        executables or HTML saved as audio are refused with the sniffed evidence.
        """
        from ..sample_io import validate_sample

        return validate_sample(path)

    @tools.write("Import Sample", destructive=False)
    def sample_import(
        path: Annotated[str, Field(description="Path to the audio file to import (validated first).")],
        user_data_dir: Annotated[str | None, Field(description="Explicit FL user-data directory (tests/explicit choices); default is this user's FL data dir.")] = None,
        attach_flp_path: Annotated[str | None, Field(description="Saved `.flp` to attach the sample to (copy-on-write; the source file is never modified).")] = None,
        attach_channel_name: Annotated[str, Field(description="Channel name for the attached sampler/audio-clip channel.")] = "Imported Sample",
        attach_mixer_track: Annotated[int, Field(description="Mixer track (1-based) routed for the attached channel.")] = 1,
        attach_kind: Annotated[str, Field(description="Channel kind for the attachment: 'sampler' or 'audio_clip'.")] = "sampler",
        attach_output_path: Annotated[str | None, Field(description="Where to write the attached project copy; default is `<stem>.fLMCP-attached.flp` next to the source project.")] = None,
    ) -> dict[str, Any]:
        """Validate an audio file and copy it into the managed per-user samples folder (never moving the original).

        Writes a `.prov.json` provenance sidecar next to the managed copy; re-importing identical
        content is idempotent, differing content at the same name is refused with both hashes.
        With `attach_flp_path`, also enriches a copy of that saved project via the FLP builder
        (round-trip verified) and audits that the sample resolves. There is no live channel API:
        reopen the attached project in FL Studio to hear it.
        """
        from ..sample_io import import_sample

        attach = None
        if attach_flp_path:
            attach = {"flp_path": attach_flp_path, "channel_name": attach_channel_name,
                      "mixer_track": attach_mixer_track, "kind": attach_kind,
                      "output_path": attach_output_path}
        return import_sample(path, user_data_dir=user_data_dir, attach=attach)

    @tools.write("Download Sample", destructive=False)
    def sample_download(
        url: Annotated[str, Field(description="HTTPS URL of the audio file. The URL (and every redirect hop) must match a source you approved with `sample_source_add`.")],
        dest_dir: Annotated[str | None, Field(description="Explicit destination directory; default is the managed per-user downloads folder.")] = None,
        max_bytes: Annotated[int, Field(description="Hard size cap enforced while streaming (default 100 MB).")] = 100_000_000,
    ) -> dict[str, Any]:
        """Download an audio sample from an approved source, with license provenance and integrity checks.

        Fails closed: no sources are approved by default. Content-type headers are advisory -
        magic bytes decide (archives, executables and HTML-as-audio are refused); the running byte
        counter aborts oversize downloads mid-stream; a `.prov.json` sidecar records source,
        license, sha256 and retrieval time. Downloaded files are data, never executed.
        """
        from ..sample_download import download_sample

        result = download_sample(url, dest_dir=dest_dir, max_bytes=max_bytes)
        return dict(result)

    @tools.write("Approve Sample Source", destructive=False)
    def sample_source_add(
        url_prefix: Annotated[str, Field(description="HTTPS URL prefix to approve, e.g. 'https://example.com/pack' (component-wise: /pack matches /pack/x.wav, not /pack-evil/...).")],
        license: Annotated[str, Field(description="The license this source distributes under (mandatory - downloads without a recorded license are refused by design).")],
        license_url: Annotated[str, Field(description="Where the license text lives (optional).")] = "",
        author: Annotated[str, Field(description="Pack or file author (optional).")] = "",
        notes: Annotated[str, Field(description="Free-form notes for future you (optional).")] = "",
        sources_path: Annotated[str | None, Field(description="Explicit allowlist file; default is the per-user `fLMCP/config/sample_sources.json`.")] = None,
    ) -> dict[str, Any]:
        """Approve one HTTPS URL prefix for `sample_download`, recording its license for provenance.

        Stored per user (nothing is hardcoded or shipped); the allowlist stays empty until you
        call this, and every download checks itself and all redirects against it.
        """
        from ..sample_download import approve_source

        return dict(approve_source(sources_path or None, url_prefix, license,
                                   license_url=license_url, author=author, notes=notes))

    @tools.write("Fade Sample", destructive=False)
    def sample_fade(
        path: Annotated[str, Field(description="Path to a plain PCM/float WAV file (Ogg/FLAC/MP3 are refused - convert first).")],
        fade_in: Annotated[float, Field(description="Fade-in length in seconds (0 = none).")] = 0.0,
        fade_out: Annotated[float, Field(description="Fade-out length in seconds (0 = none).")] = 0.0,
        output_path: Annotated[str | None, Field(description="Where to write the faded copy; required (the source is never modified).")] = None,
    ) -> dict[str, Any]:
        """Write a faded COPY of a plain WAV (struct-based, any channel count; 16-bit PCM and float).

        Offline sound design on the managed copy: Slicex/FPC-style clip edits are not scriptable
        in FL, so envelope work happens here before the sample is attached to a project.
        """
        from ..sample_io import fade_sample

        return fade_sample(path, fade_in=fade_in, fade_out=fade_out, output_path=output_path)

    @tools.write("Stretch Sample", destructive=False)
    def sample_stretch(
        path: Annotated[str, Field(description="Path to a plain PCM/float WAV file (Ogg/FLAC/MP3 are refused - convert first).")],
        rate: Annotated[float, Field(description="Tempo ratio: 2.0 = twice as fast (half duration); bounds 0.25..4.")],
        output_path: Annotated[str | None, Field(description="Where to write the stretched copy; required (the source is never modified).")] = None,
    ) -> dict[str, Any]:
        """Time-stretch a plain WAV to a copy (librosa at the file's native rate; subtype preserved).

        Offline stand-in for FL's non-scriptable sampler stretch: validate the result, then attach
        it to a project with `sample_import`.
        """
        from ..sample_io import stretch_sample

        return stretch_sample(path, rate=rate, output_path=output_path)
