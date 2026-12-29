"""Offline round-trip fidelity tests for the FLP engine (Batch 07 row 1 audit).

Deterministic and offline: synthetic projects are built by the engine itself into
pytest temp dirs, there is no FL Studio contact, and the batch04 reference fixtures
are only ever copied to temp (the originals stay read-only). Pinned here:

- no-op enrich round trip byte identity (`build_flp` with no ops)
- edited round trips through `arrange_flp`, `build_flp` enrich, and a transaction
  commit, preserving unknown events, FL 26 extended (172) events, and plugin
  wrapper state (event 213) byte-for-byte
- copy/replace clip semantics
- version store rollback integrity (restore, re-apply, corrupt-archive refusal)
- save-conflict guards (disk change and FL unsaved-changes refusals)
- the offline undo cap (pending transaction limit)
- sample dependency auditing offline

The two strict-xfail audit findings recorded when this file was created (declared
channel-count shrink; silent duplicate-pattern drop) were promoted to hard
assertions in Batch 07 (`test_noop_enrich_preserves_declared_channel_count`,
`test_build_enrich_refuses_duplicate_pattern_index`).
"""
from __future__ import annotations

import hashlib
import shutil
import struct
from pathlib import Path

import pytest

from fl_studio_mcp import flp_builder, flp_parser, flp_transaction, flp_writer

_BATCH04_FIXTURE = (
    Path(__file__).resolve().parents[1]
    / "evidence" / "batch04" / "batch04-original-restored-20261218_3.flp"
)


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def _event(key: int, value: bytes | int) -> bytes:
    if key < 192:
        val = int(value)
        return bytes([key]) + val.to_bytes(1 << (key // 64), "little", signed=val < 0)
    raw = bytes(value)
    n = len(raw)
    prefix = bytearray([key])
    while n >= 128:
        prefix.append((n & 127) | 128)
        n >>= 7
    return bytes(prefix) + bytes([n]) + raw


def _u16(text: str) -> bytes:
    return (text + "\0").encode("utf-16le")


def _raw_flp(body: bytes, channels: int = 1, ppq: int = 96) -> bytes:
    return (b"FLhd" + struct.pack("<IHHH", 6, 0, channels, ppq)
            + b"FLdt" + struct.pack("<I", len(body)) + body)


def _events(data: bytes) -> list[tuple[int, bytes]]:
    """Decoded `(key, payload)` pairs of the FLdt body, preserving payload bytes."""
    return [(k, bytes(p)) for k, p, _ in flp_parser._iter_raw_events(memoryview(data)[22:])]


def _clip_row(stride: int = 88, *, pattern: int = 1, track: int = 1, start: int = 0) -> bytes:
    row = bytearray(stride)
    struct.pack_into("<IHHIH", row, 0, start, 20480, 20480 + pattern, 384, 500 - track)
    row[16:32] = bytes.fromhex("7800400040648080ffffffffffffffff")
    if stride >= 72:
        struct.pack_into("<d", row, 64, 1.0)
    return bytes(row)


def _unknown_blobs() -> dict[str, bytes]:
    """Raw event blobs the parser has no semantics for, all well-formed."""
    return {
        # sized event with an undocumented key
        "vendor_blob": _event(249, b"VENDOR-FUTURE-BLOB" * 3),
        # 2-byte typed event with no handler
        "typed_unknown": _event(87, 0x2244),
        # FL 26 extended event (172 escape): id 0x11, typed storage class, 4-byte payload
        "ext_typed": bytes([172, 0x11, 0x00, 0x00, 192, 4]) + b"EXT!",
        # FL 26 extended event with the 1-byte storage class
        "ext_byte": bytes([172, 0x99, 0x00, 0x00, 0]) + b"\x7f",
    }


def _synthetic_project(tmp_path: Path) -> tuple[Path, bytes]:
    """A hand-built FLP whose header count matches its parsed channels.

    Contains unknown events at top level, inside a channel, and inside the
    arrangement; a Fruity Wrapper state chunk (event 213) with an ev-55 plugin
    path; a sample path; a named pattern with one note; and an arrangement with
    one clip and one named track.
    """
    unk = _unknown_blobs()
    plug_state = struct.pack("<IIQ", 10, 55, 11) + b"synth.vst3" + b"\x00" * 8 + b"STATE" * 4
    body = b"".join([
        _event(199, b"26.2.0.5858\0"), _event(156, 140000),
        unk["vendor_blob"], unk["typed_unknown"], unk["ext_typed"], unk["ext_byte"],
        _event(64, 0), _event(203, _u16("Synth")), _event(201, _u16("Fruity Wrapper")),
        _event(213, plug_state), _event(196, _u16("C:/pads/warm.wav")), _event(104, 1),
        unk["ext_typed"],  # extended event inside channel context
        _event(65, 1), _event(193, _u16("A")), _event(224, bytes(24)),
        _event(99, 0), _event(241, _u16("Main")),
        unk["vendor_blob"],  # unknown event inside the arrangement
        _event(233, _clip_row()),
        _event(238, struct.pack("<I", 1)), _event(239, _u16("Lane One")),
        _event(236, bytes(12)),
    ])
    src = tmp_path / "synthetic.flp"
    src.write_bytes(_raw_flp(body, channels=1))
    return src, plug_state


def _engine_project(tmp_path: Path) -> Path:
    """A project compiled by `flp_builder` with notes, clips, markers, and tracks."""
    out = tmp_path / "engine.flp"
    res = flp_builder.build_flp(
        out, tempo=128.0, title="Round Trip", author="fLMCP", genre="Audit",
        channels=[
            {"name": "Kick", "kind": "sampler", "sample_path": str(tmp_path / "kick.wav"),
             "mixer_track": 1, "color": "orange"},
            {"name": "Lead", "kind": "generator", "plugin": "FLEX", "mixer_track": 2},
        ],
        patterns=[{"index": 1, "name": "Drums", "notes": [
            {"channel": 0, "midi": 60, "start_bar": 0.0, "length_bars": 0.25, "velocity": 0.9},
            {"channel": 0, "midi": 62, "start_bar": 1.0, "length_bars": 0.5, "slide": True},
        ]}],
        sections=[{"name": "Drop", "bars": 8, "patterns": [1]}],
        track_names={"1": "Lane A"}, dry_run=False,
    )
    assert res["ok"], res
    return out


# ---------------------------------------------------------------------------
# no-op round trips
# ---------------------------------------------------------------------------

def test_noop_enrich_round_trip_is_byte_identical(tmp_path):
    src = _engine_project(tmp_path)
    original = src.read_bytes()

    out = tmp_path / "noop.flp"
    res = flp_builder.build_flp(out, source_path=src, dry_run=False)
    assert res["ok"] and res["mode"] == "enrich_copy"

    rebuilt = out.read_bytes()
    assert rebuilt == original  # byte identity
    assert _events(rebuilt) == _events(original)  # event stream identity
    before = flp_parser.inspect_flp(src)
    after = flp_parser.inspect_flp(out)
    for field in ("ppq", "tempo", "title", "fl_version"):
        assert before[field] == after[field]
    assert len(after["channels"]) == len(before["channels"])
    assert [p.get("note_count") for p in after["patterns"]] == [p.get("note_count") for p in before["patterns"]]
    assert [len(a["clips"]) for a in after["arrangements"]] == [len(a["clips"]) for a in before["arrangements"]]


def test_noop_enrich_preserves_declared_channel_count(tmp_path):
    # Batch 07 audit fix: the FLhd rewrite now keeps the DECLARED channel count
    # (max(declared, parsed + added)) instead of shrinking it to the parsed count.
    body = b"".join([
        _event(199, b"26.2.0.5858\0"),
        _event(64, 0), _event(203, _u16("Legacy")),
        _event(236, bytes(12)),
    ])
    src = tmp_path / "mismatch.flp"
    src.write_bytes(_raw_flp(body, channels=2))  # header declares 2, stream holds 1
    out = tmp_path / "noop.flp"
    flp_builder.build_flp(out, source_path=src, dry_run=False)
    rebuilt = out.read_bytes()
    assert struct.unpack_from("<H", rebuilt, 10)[0] == 2  # declared count kept
    assert rebuilt == src.read_bytes()  # a no-op enrich is a byte-identical copy


# ---------------------------------------------------------------------------
# edited round trips: unknown events, extended events, plugin state
# ---------------------------------------------------------------------------

def test_arrange_round_trip_preserves_unknown_events_and_plugin_state(tmp_path):
    src, plug_state = _synthetic_project(tmp_path)
    original = src.read_bytes()
    orig_events = _events(original)
    unk = _unknown_blobs()

    out = tmp_path / "arranged.flp"
    res = flp_writer.arrange_flp(
        src, out,
        placements=[{"pattern": 2, "track": 2, "start_bar": 5, "length_bars": 2}],
        markers=[{"name": "Drop", "bar": 9}],
        track_names={"1": "Renamed Lane"},
        dry_run=False,
    )
    assert res["ok"], res
    assert src.read_bytes() == original  # copy-on-write: source untouched

    rebuilt = out.read_bytes()
    new_events = _events(rebuilt)
    # Every event the edit did not target survives byte-for-byte, in order:
    # the clip event 233 is rewritten (clips added), track name 239 is replaced,
    # and 148/205 are the inserted marker events.
    kept_orig = [e for e in orig_events if e[0] not in (233, 239)]
    kept_new = [e for e in new_events if e[0] not in (233, 239, 148, 205)]
    assert kept_new == kept_orig

    # Unknown payloads survive verbatim, wherever they sat.
    for name, blob in unk.items():
        assert blob in rebuilt, f"unknown event lost: {name}"
    assert _event(213, plug_state) in rebuilt  # plugin wrapper state chunk

    parsed = flp_parser.inspect_flp(out)
    assert parsed["ok"] and not parsed["warnings"]
    arr = parsed["arrangements"][0]
    assert len(arr["clips"]) == 2 and arr["clips"][1]["pattern"] == 2
    assert arr["markers"] == [{"position_ticks": 8 * 384, "name": "Drop"}]
    assert arr["tracks"] == [{"index": 1, "name": "Renamed Lane"}]
    assert _u16("Lane One") not in rebuilt  # the old track name is gone


def test_arrange_places_48bar_clip_beyond_the_pattern_loop_cap(tmp_path):
    # The operator's 48-bar arrangement lives in ONE 512-step pattern (FL caps
    # pattern LOOP length at 512 steps = 32 bars, live-proven 2026-12-28; bar
    # 32+ is unreachable in pattern mode). The offline arrange path places a
    # clip whose length is an explicit tick field with NO such cap.
    src, _plug = _synthetic_project(tmp_path)
    original = src.read_bytes()
    out = tmp_path / "arranged48.flp"
    res = flp_writer.arrange_flp(
        src, out,
        placements=[{"pattern": 1, "track": 1, "start_bar": 1, "length_bars": 48}],
        dry_run=False,
    )
    assert res["ok"], res
    assert src.read_bytes() == original  # copy-on-write

    parsed = flp_parser.inspect_flp(out)
    assert parsed["ok"] and not parsed["warnings"]
    arr = parsed["arrangements"][0]
    # Select the NEW 48-bar clip (longest pattern-1 clip at bar 1), not any
    # pre-existing pattern-1 clip the fixture may carry.
    candidates = [c for c in arr["clips"] if c["pattern"] == 1
                  and c["position_ticks"] == 0]
    clip = max(candidates, key=lambda c: c["length_ticks"])
    assert clip["length_ticks"] == 48 * 4 * parsed["ppq"]  # far beyond the 512-step loop
    assert clip["position_ticks"] == 0
    # round-trip: a second parse of the written file reports the same clip
    reparsed = flp_parser.inspect_flp(out)
    assert reparsed["arrangements"][0]["clips"] == arr["clips"]


def test_edited_enrich_round_trip_rewrites_only_requested_events(tmp_path):
    src, plug_state = _synthetic_project(tmp_path)
    orig_events = _events(src.read_bytes())

    out = tmp_path / "enriched.flp"
    res = flp_builder.build_flp(
        out, source_path=src, tempo=150.0,
        channels=[{"name": "Added", "kind": "sampler", "sample_path": "C:/kits/x.wav",
                   "mixer_track": 3}],
        patterns=[{"index": 7, "name": "New", "notes": [
            {"channel": 2, "midi": 40, "start_bar": 0.0, "length_bars": 1.0}]}],
        dry_run=False,
    )
    assert res["ok"], res

    rebuilt = out.read_bytes()
    new_events = _events(rebuilt)
    missing = [e for e in orig_events if e not in new_events]
    assert missing == [(156, struct.pack("<I", 140000))], "only the tempo event may change"

    unk = _unknown_blobs()
    for name, blob in unk.items():
        assert blob in rebuilt, f"unknown event lost: {name}"
    assert _event(213, plug_state) in rebuilt

    parsed = flp_parser.inspect_flp(out)
    assert parsed["ok"] and parsed["tempo"] == 150.0
    assert len(parsed["channels"]) == 2
    assert parsed["channels"][1]["sample_path"] == "C:/kits/x.wav"
    by_index = {p["index"]: p for p in parsed["patterns"]}
    assert by_index[1]["name"] == "A" and by_index[1].get("note_count") == 1
    assert by_index[7]["name"] == "New" and by_index[7]["notes"][0]["midi"] == 40


def test_build_enrich_refuses_duplicate_pattern_index(tmp_path):
    # Batch 07 audit fix: enrichment refuses a requested pattern index the
    # project already has, exactly like the transaction path.
    proj = tmp_path / "base.flp"
    res = flp_builder.build_flp(
        proj, tempo=120.0,
        channels=[{"name": "Kick", "kind": "sampler", "mixer_track": 1}],
        patterns=[{"index": 1, "name": "Base", "notes": [
            {"channel": 0, "midi": 36, "start_bar": 0.0, "length_bars": 1.0}]}],
        dry_run=False,
    )
    assert res["ok"], res
    with pytest.raises(ValueError, match="already exists"):
        flp_builder.build_flp(
            tmp_path / "dup.flp", source_path=proj,
            patterns=[{"index": 1, "name": "Duplicate", "notes": [
                {"channel": 0, "midi": 40, "start_bar": 0.0, "length_bars": 1.0}]}],
            dry_run=False,
        )


def test_tx_commit_round_trip_preserves_unknown_events(tmp_path):
    src, plug_state = _synthetic_project(tmp_path)
    orig_events = _events(src.read_bytes())
    mgr = flp_transaction.FlpTransactionManager()

    tx = mgr.begin(src, label="audit edit")["tx_id"]
    mgr.queue(tx, "set_tempo", tempo=160.0)
    mgr.queue(tx, "add_placements", placements=[
        {"pattern": 3, "track": 3, "start_bar": 9, "length_bars": 2}])
    com = mgr.commit(tx, check_changed_fn=lambda: False, reopen_fn=None)
    assert com["ok"], com
    assert com["inplace"] is True

    rebuilt = src.read_bytes()
    new_events = _events(rebuilt)
    missing = [e for e in orig_events if e not in new_events]
    # The tempo event is rewritten and the clip event 233 gains a clip; everything
    # else (including every unknown event and the plugin state) survives verbatim.
    assert set(missing) == {(156, struct.pack("<I", 140000)),
                            (233, dict(orig_events)[233])}
    for name, blob in _unknown_blobs().items():
        assert blob in rebuilt, f"unknown event lost: {name}"
    assert _event(213, plug_state) in rebuilt

    parsed = flp_parser.inspect_flp(src)
    assert parsed["ok"] and parsed["tempo"] == 160.0
    arr = parsed["arrangements"][0]
    assert [c["pattern"] for c in arr["clips"]] == [1, 3]

    versions = mgr.list_versions(src)
    assert [v["id"] for v in versions["versions"]] == ["v0001", "v0002"]
    assert versions["head"] == "v0002" and versions["current_version_id"] == "v0002"


def test_track_rename_keeps_fl26_extended_event_between_track_events(tmp_path):
    unk = _unknown_blobs()
    body = b"".join([
        _event(199, b"26.2.0.5858\0"),
        _event(64, 0), _event(203, _u16("X")),
        _event(99, 0), _event(241, _u16("M")), _event(233, b""),
        _event(238, struct.pack("<I", 1)), unk["ext_typed"], _event(239, _u16("Old Name")),
        _event(236, bytes(12)),
    ])
    src = tmp_path / "ext_track.flp"
    src.write_bytes(_raw_flp(body))
    out = tmp_path / "ext_track_out.flp"

    res = flp_writer.arrange_flp(src, out, track_names={"1": "New Name"}, dry_run=False)
    assert res["ok"] and res["tracks_renamed"] == [1]

    rebuilt = out.read_bytes()
    assert unk["ext_typed"] in rebuilt  # the extended event between 238 and 239 survives
    assert _u16("Old Name") not in rebuilt and _u16("New Name") in rebuilt
    parsed = flp_parser.inspect_flp(out)
    assert parsed["arrangements"][0]["tracks"] == [{"index": 1, "name": "New Name"}]


# ---------------------------------------------------------------------------
# copy/replace clip semantics
# ---------------------------------------------------------------------------

def test_replace_clips_swaps_and_clears_arrangement_clips(tmp_path):
    body = b"".join([
        _event(199, b"26.2.0.5858\0"),
        _event(64, 0), _event(203, _u16("X")),
        _event(65, 1), _event(65, 2),
        _event(99, 0), _event(241, _u16("M")),
        _event(233, _clip_row(pattern=1) + _clip_row(pattern=2, track=2, start=384)),
        _event(236, bytes(12)),
    ])
    src = tmp_path / "clips.flp"
    src.write_bytes(_raw_flp(body))

    swapped = tmp_path / "swapped.flp"
    res = flp_writer.arrange_flp(
        src, swapped,
        placements=[{"pattern": 5, "track": 1, "start_bar": 9, "length_bars": 2}],
        replace_clips=True, dry_run=False,
    )
    assert res["ok"] and res["clips_before"] == 2 and res["clips_after"] == 1
    parsed = flp_parser.inspect_flp(swapped)
    clips = parsed["arrangements"][0]["clips"]
    assert [(c["pattern"], c["position_ticks"]) for c in clips] == [(5, 8 * 384)]

    cleared = tmp_path / "cleared.flp"
    res2 = flp_writer.arrange_flp(src, cleared, placements=[], replace_clips=True, dry_run=False)
    assert res2["ok"] and res2["clips_after"] == 0
    parsed2 = flp_parser.inspect_flp(cleared)
    assert parsed2["arrangements"][0]["clips"] == []


# ---------------------------------------------------------------------------
# version store integrity and rollback
# ---------------------------------------------------------------------------

def test_version_rollback_restores_and_reapplies_edits(tmp_path):
    proj = _engine_project(tmp_path)
    original = proj.read_bytes()
    mgr = flp_transaction.FlpTransactionManager()

    tx = mgr.begin(proj, label="add pat 2")["tx_id"]
    mgr.queue(tx, "add_patterns", patterns=[
        {"index": 2, "name": "Second", "notes": [
            {"channel": 1, "midi": 38, "start_bar": 0.0, "length_bars": 0.5}]}])
    com = mgr.commit(tx, check_changed_fn=lambda: False, reopen_fn=None)
    assert com["ok"], com
    edited = proj.read_bytes()
    assert edited != original

    # Rollback restores the pre-commit state (whose archive already holds those
    # bytes, so the current state is not re-archived).
    rb = mgr.rollback(proj, com["parent_version_id"], check_changed_fn=lambda: False, reopen_fn=None)
    assert rb["ok"] and rb["version_id"] == com["parent_version_id"]
    assert proj.read_bytes() == original
    assert rb["archived_current_as"] is None  # deduplicated: v0002 already holds it
    assert "Roll back to" in rb["undo_hint"]

    # The rollback itself is undone by rolling forward to the committed version.
    rb2 = mgr.rollback(proj, com["version_id"], check_changed_fn=lambda: False, reopen_fn=None)
    assert rb2["ok"] and proj.read_bytes() == edited

    events = mgr.list_versions(proj)["events"]
    assert [e["type"] for e in events] == ["commit", "rollback", "rollback"]


def test_rollback_refuses_corrupt_archive(tmp_path):
    proj = _engine_project(tmp_path)
    original = proj.read_bytes()
    mgr = flp_transaction.FlpTransactionManager()
    tx = mgr.begin(proj)["tx_id"]
    mgr.queue(tx, "set_tempo", tempo=175.0)
    com = mgr.commit(tx, check_changed_fn=lambda: False, reopen_fn=None)
    assert com["ok"], com
    edited = proj.read_bytes()

    archive = Path(com["archive_path"])
    archive.write_bytes(edited[:-4] + b"\x00" * 4)  # break the SHA-256

    with pytest.raises(ValueError, match="SHA-256"):
        mgr.rollback(proj, com["version_id"], check_changed_fn=lambda: False, reopen_fn=None)
    assert proj.read_bytes() == edited  # nothing was restored
    assert original != edited


# ---------------------------------------------------------------------------
# save-conflict guards (offline half of the unsaved/live-save conflict story)
# ---------------------------------------------------------------------------

def test_commit_refuses_when_file_changed_on_disk(tmp_path):
    proj = _engine_project(tmp_path)
    mgr = flp_transaction.FlpTransactionManager()

    tx = mgr.begin(proj)["tx_id"]
    mgr.queue(tx, "set_tempo", tempo=190.0)
    on_disk = proj.read_bytes()

    # A concurrent writer changes the project between begin() and commit().
    other = bytearray(on_disk)
    other[-1] ^= 0xFF
    proj.write_bytes(bytes(other))

    com = mgr.commit(tx, check_changed_fn=lambda: False, reopen_fn=None)
    assert com["ok"] is False and com["error"] == "concurrent_edit"
    assert com["reason"] == "project_changed_on_disk"
    assert tx not in [t["tx_id"] for t in mgr.pending()]  # transaction discarded
    assert proj.read_bytes() == bytes(other)  # the concurrent writer's bytes stand


def test_commit_refuses_unsaved_fl_changes_and_failed_checks(tmp_path):
    proj = _engine_project(tmp_path)
    mgr = flp_transaction.FlpTransactionManager()

    def _begin_queue():
        tx = mgr.begin(proj)["tx_id"]
        mgr.queue(tx, "set_tempo", tempo=195.0)
        return tx

    tx = _begin_queue()
    com = mgr.commit(tx, check_changed_fn=lambda: {"changed": True}, reopen_fn=None)
    assert com["ok"] is False and com["error"] == "concurrent_edit"
    assert com["reason"] == "fl_has_unsaved_changes"

    def _boom():
        raise RuntimeError("bridge down")

    tx = _begin_queue()
    com = mgr.commit(tx, check_changed_fn=_boom, reopen_fn=None)
    assert com["ok"] is False and com["reason"] == "changed_flag_check_failed: bridge down"

    # A clean changed-flag check lets the commit through.
    tx = _begin_queue()
    com = mgr.commit(tx, check_changed_fn=lambda: {"changed": False}, reopen_fn=None)
    assert com["ok"] and flp_parser.inspect_flp(proj)["tempo"] == 195.0


# ---------------------------------------------------------------------------
# offline undo limits
# ---------------------------------------------------------------------------

def test_pending_transaction_limit_is_the_offline_undo_cap(tmp_path):
    proj = _engine_project(tmp_path)
    mgr = flp_transaction.FlpTransactionManager()
    limit = flp_transaction.MAX_PENDING_TRANSACTIONS

    ids = [mgr.begin(proj, label=f"undo-{i}")["tx_id"] for i in range(limit)]
    assert len(mgr.pending()) == limit
    with pytest.raises(ValueError, match="Too many open transactions"):
        mgr.begin(proj, label="one too many")
    for tx_id in ids:
        mgr.abort(tx_id)
    assert mgr.pending() == []
    # Capacity is freed by aborts, and ops-per-transaction is bounded too.
    tx = mgr.begin(proj)["tx_id"]
    with pytest.raises(ValueError, match="at most"):
        for _ in range(flp_transaction.MAX_OPS_PER_TRANSACTION + 1):
            mgr.queue(tx, "set_tempo", tempo=120.0)
    mgr.abort(tx)


# ---------------------------------------------------------------------------
# sample dependencies (offline half: path storage, resolution, audit)
# ---------------------------------------------------------------------------

def test_sample_dependency_audit_and_path_preservation(tmp_path):
    good = tmp_path / "audit_kick_9f21.wav"
    good.write_bytes(b"RIFF....")  # existence is what the audit checks
    proj = tmp_path / "samples.flp"
    res = flp_builder.build_flp(
        proj, tempo=120.0,
        channels=[
            {"name": "Good", "kind": "sampler", "sample_path": str(good), "mixer_track": 1},
            {"name": "Gone", "kind": "sampler", "sample_path": str(tmp_path / "missing_9f21.wav"),
             "mixer_track": 2},
            {"name": "Float", "kind": "sampler"},  # no mixer routing -> flagged unrouted
        ],
        patterns=[{"index": 1, "name": "Placed"}, {"index": 2, "name": "Unused"}],
        placements=[{"pattern": 1, "track": 1, "start_bar": 1, "length_bars": 2}],
        dry_run=False,
    )
    assert res["ok"], res

    aud = flp_writer.audit_flp(proj)
    assert aud["ok"]
    assert aud["counts"]["found_samples"] == 1 and aud["counts"]["missing_samples"] == 1
    assert aud["missing_samples"][0]["name"] == "Gone"
    assert aud["counts"]["unrouted_channels"] == 1
    assert aud["unused_patterns"] == [{"index": 2, "name": "Unused"}]

    # Stored sample paths survive an arrange round trip verbatim (parse level).
    out = tmp_path / "samples_arranged.flp"
    arr = flp_writer.arrange_flp(
        proj, out, placements=[{"pattern": 2, "track": 2, "start_bar": 3, "length_bars": 1}],
        dry_run=False,
    )
    assert arr["ok"], arr
    parsed = flp_parser.inspect_flp(out)
    by_name = {c["name"]: c for c in parsed["channels"]}
    assert by_name["Good"]["sample_path"] == str(good)
    assert by_name["Gone"]["sample_path"] == str(tmp_path / "missing_9f21.wav")


# ---------------------------------------------------------------------------
# real reference fixture (read-only; copied to temp)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "fixture_name",
    ["batch04-original-restored-20261218_3.flp", "batch04-192ppq-3-4-20261217.flp"],
)
def test_real_batch04_fixture_round_trips(tmp_path, fixture_name):
    src = Path(__file__).resolve().parents[1] / "evidence" / "batch04" / fixture_name
    if not src.is_file():
        pytest.skip(f"batch04 reference fixture not present in this checkout: {fixture_name}")
    work = tmp_path / fixture_name
    shutil.copy2(src, work)  # the repo original is never written
    before_hash = hashlib.sha256(work.read_bytes()).hexdigest()

    info = flp_parser.inspect_flp(work)
    assert info["ok"] and not info["warnings"]

    # No-op enrich: byte identity on a real FL-written file.
    noop = tmp_path / f"noop_{fixture_name}"
    res = flp_builder.build_flp(noop, source_path=work, dry_run=False)
    assert res["ok"] and noop.read_bytes() == work.read_bytes()

    # One edited round trip: add a clip and a marker, then verify by parsing.
    arranged = tmp_path / f"arr_{fixture_name}"
    arr_res = flp_writer.arrange_flp(
        work, arranged,
        placements=[{"pattern": 1, "track": 12, "start_bar": 17, "length_bars": 4}],
        markers=[{"name": "Audit Cue", "bar": 17}],
        dry_run=False,
    )
    assert arr_res["ok"] and arr_res["clips_after"] == arr_res["clips_before"] + 1
    parsed = flp_parser.inspect_flp(arranged)
    assert parsed["ok"] and not parsed["warnings"]
    arr0 = parsed["arrangements"][0]
    assert any(c["position_ticks"] == 16 * parsed["ppq"] * 4 for c in arr0["clips"])
    assert any(m["name"] == "Audit Cue" for m in arr0["markers"])

    # The reference copy is unchanged after all of this.
    assert hashlib.sha256(work.read_bytes()).hexdigest() == before_hash


def _two_clip_project(tmp_path: Path) -> Path:
    """A project with two pattern clips on separate tracks and one marker."""
    res = flp_builder.build_flp(
        tmp_path / "base.flp", tempo=120.0,
        channels=[{"name": "Kick", "kind": "sampler", "mixer_track": 1}],
        patterns=[
            {"index": 1, "name": "A", "notes": [
                {"channel": 0, "midi": 36, "start_bar": 0.0, "length_bars": 1.0}]},
            {"index": 2, "name": "B", "notes": [
                {"channel": 0, "midi": 38, "start_bar": 0.0, "length_bars": 1.0}]},
        ],
        placements=[{"pattern": 1, "track": 1, "start_bar": 1, "length_bars": 2},
                    {"pattern": 2, "track": 2, "start_bar": 5, "length_bars": 4}],
        markers=[{"name": "Drop", "bar": 5}],
        dry_run=False,
    )
    assert res["ok"], res
    return tmp_path / "base.flp"


def _tx_commit_clips(mgr, src, ops):
    tx = mgr.begin(src, label="clip op")["tx_id"]
    for op, kwargs in ops:
        mgr.queue(tx, op, **kwargs)
    com = mgr.commit(tx, check_changed_fn=lambda: False, reopen_fn=None)
    assert com["ok"], com
    parsed = flp_parser.inspect_flp(src)
    assert parsed["ok"], parsed
    arr = parsed["arrangements"][0]
    return [(c["track"], c["position_ticks"], c.get("pattern"), c["length_ticks"])
            for c in arr["clips"]], arr.get("markers", [])


def test_delete_clip_removes_only_the_target(tmp_path):
    src = _two_clip_project(tmp_path)
    clips, _ = _tx_commit_clips(
        flp_transaction.FlpTransactionManager(),
        src, [("delete_clip", {"track": 2, "position_bars": 5})])
    assert clips == [(1, 0, 1, 768)]


def test_move_clip_repositions_without_duplicates(tmp_path):
    src = _two_clip_project(tmp_path)
    clips, _ = _tx_commit_clips(
        flp_transaction.FlpTransactionManager(),
        src, [("move_clip", {"track": 1, "position_bars": 1, "new_position_bars": 9})])
    assert sorted(clips) == [(1, 3072, 1, 768), (2, 1536, 2, 1536)]


def test_duplicate_clip_adds_a_copy(tmp_path):
    src = _two_clip_project(tmp_path)
    clips, _ = _tx_commit_clips(
        flp_transaction.FlpTransactionManager(),
        src, [("duplicate_clip", {"track": 1, "position_bars": 1, "new_position_bars": 3})])
    assert sorted(clips) == [(1, 0, 1, 768), (1, 768, 1, 768), (2, 1536, 2, 1536)]


def test_trim_clip_changes_length_only(tmp_path):
    src = _two_clip_project(tmp_path)
    clips, _ = _tx_commit_clips(
        flp_transaction.FlpTransactionManager(),
        src, [("trim_clip", {"track": 2, "position_bars": 5, "length_bars": 2})])
    assert sorted(clips) == [(1, 0, 1, 768), (2, 1536, 2, 768)]


def test_sequential_clip_edits_apply_in_queue_order(tmp_path):
    src = _two_clip_project(tmp_path)
    mgr = flp_transaction.FlpTransactionManager()
    clips, _ = _tx_commit_clips(mgr, src, [
        ("move_clip", {"track": 1, "position_bars": 1, "new_position_bars": 3}),
        ("trim_clip", {"track": 1, "position_bars": 3, "length_bars": 1}),
        ("duplicate_clip", {"track": 1, "position_bars": 3, "new_position_bars": 9}),
    ])
    assert sorted(clips) == [(1, 768, 1, 384), (1, 3072, 1, 384), (2, 1536, 2, 1536)]


def test_delete_clip_missing_target_raises(tmp_path):
    src = _two_clip_project(tmp_path)
    with pytest.raises(ValueError, match="expected exactly one clip"):
        _tx_commit_clips(
            flp_transaction.FlpTransactionManager(),
            src, [("delete_clip", {"track": 3, "position_bars": 5})])


def test_delete_marker_by_name(tmp_path):
    src = _two_clip_project(tmp_path)
    clips, markers = _tx_commit_clips(
        flp_transaction.FlpTransactionManager(),
        src, [("delete_marker", {"name": "Drop"})])
    assert clips == [(1, 0, 1, 768), (2, 1536, 2, 1536)]
    assert [m.get("name") for m in markers if m.get("name")] == []


def test_remove_markers_skip_pattern_context_names(tmp_path):
    """A name-targeted delete_marker must not drop a same-named PATTERN-local
    marker (ev 65 pattern context inside the arrangement block) -- audit round 2
    found the drop scan tracked only the arrangement cursor."""
    src = _two_clip_project(tmp_path)
    data = src.read_bytes()
    events = list(flp_parser._iter_raw_events(memoryview(data[22:])))
    inject = (flp_writer._encode_event(65, 9)
              + flp_writer._encode_event(148, 768)
              + flp_writer._encode_event(205, flp_writer._encode_string("Drop", True)))
    first_clip = next(i for i, (k, _p, _r) in enumerate(events) if k == 233)
    raws = (b"".join(bytes(r) for _k, _p, r in events[:first_clip]) + inject
            + b"".join(bytes(r) for _k, _p, r in events[first_clip:]))
    src.write_bytes(data[:18] + len(raws).to_bytes(4, "little") + raws)

    parsed = flp_parser.inspect_flp(src)
    assert parsed["ok"], parsed
    pat9 = next(p for p in parsed["patterns"] if p["index"] == 9)
    assert [m.get("name") for m in pat9.get("markers", [])] == ["Drop"]

    _tx_commit_clips(flp_transaction.FlpTransactionManager(),
                     src, [("delete_marker", {"name": "Drop"})])
    after = flp_parser.inspect_flp(src)
    arr = after["arrangements"][0]
    assert [m.get("name") for m in arr.get("markers", []) if m.get("name")] == []
    pat9 = next(p for p in after["patterns"] if p["index"] == 9)
    assert [m.get("name") for m in pat9.get("markers", [])] == ["Drop"]


def test_delete_marker_unmatched_name_names_the_marker(tmp_path):
    """An unmatched delete_marker must refuse the commit naming the missing
    marker, not the generic 'provide at least one ...' guard message."""
    src = _two_clip_project(tmp_path)
    mgr = flp_transaction.FlpTransactionManager()
    tx = mgr.begin(src, label="unmatched marker")["tx_id"]
    mgr.queue(tx, "delete_marker", name="NoSuchMarker")
    with pytest.raises(ValueError, match="NoSuchMarker"):
        mgr.commit(tx, check_changed_fn=lambda: False, reopen_fn=None)
    # The refused commit left the project untouched.
    assert flp_parser.inspect_flp(src)["arrangements"][0]["markers"]


@pytest.mark.parametrize("field", ["position_bars", "new_position_bars", "length_bars"])
@pytest.mark.parametrize("value", [10**400, 1e308, 100_000_000])
def test_clip_tick_overflow(field, value):
    op = "trim_clip" if field == "length_bars" else "move_clip"
    payload = {"track": 1, "position_bars": 1}
    if op == "move_clip":
        payload["new_position_bars"] = 2
    payload[field] = value
    with pytest.raises(ValueError, match="finite|32-bit"):
        clean = flp_transaction._validate_op(op, payload)
        flp_transaction._compile_kwargs([{"op": op, "payload": clean}])


@pytest.mark.parametrize("mode", ["compact", "all"])
def test_mcp_clip_preview(tmp_path, monkeypatch, mode):
    import json

    from anyio import run
    from mcp.client import Client

    from fl_studio_mcp.server import build_app

    monkeypatch.setenv("FLMCP_TOOLSETS", mode)
    project = _two_clip_project(tmp_path)
    original = project.read_bytes()
    ops = [
        ("move_clip", dict(track=1, position_bars=1, new_position_bars=3)),
        ("duplicate_clip", dict(track=1, position_bars=3, new_position_bars=9)),
        ("trim_clip", dict(track=1, position_bars=9, length_bars=1)),
        ("delete_clip", dict(track=2, position_bars=5)),
        ("delete_marker", dict(name="Drop")),
    ]

    async def exercise():
        async with Client(build_app()) as client:
            async def call(name, **args):
                if mode == "compact":
                    response = await client.call_tool("fl_project", {"action": "tx_" + name, "args": args})
                else:
                    response = await client.call_tool("project_tx_" + name, args)
                assert not response.is_error, response.content
                data = json.loads(response.content[0].text)
                assert data["ok"], data
                return data

            tx = (await call("begin", project_path=str(project)))["tx_id"]
            try:
                for op, payload in ops:
                    await call("queue", tx_id=tx, op=op, payload=payload)
                preview = await call("preview", tx_id=tx)
                assert preview["verified"] and not preview["base_changed_on_disk"]
                assert preview["ops"] == [op for op, _ in ops]
            finally:
                await call("abort", tx_id=tx)

    run(exercise)
    assert project.read_bytes() == original


def test_mixed_marker_deletion_refuses_partial_commit(tmp_path):
    project = _two_clip_project(tmp_path)
    original = project.read_bytes()
    manager = flp_transaction.FlpTransactionManager()
    tx = manager.begin(project)["tx_id"]
    for name in ("Drop", "Missing"):
        manager.queue(tx, "delete_marker", name=name)
    with pytest.raises(ValueError, match="Missing"):
        manager.commit(tx, check_changed_fn=lambda: False, reopen_fn=None)
    assert project.read_bytes() == original
