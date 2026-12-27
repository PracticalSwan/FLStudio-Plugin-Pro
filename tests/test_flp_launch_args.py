"""The resolver's launch-argument witness (added live 2026-12-27).

A project opened from FL's command line (double-click included) never enters
FL's recent-files list (registry-proven: HKCU kept only a stale prior-session
entry while the b14 project was loaded via argv), so `project_save` could not
resolve an in-place target for exactly that launch style - the live ChatGPT
session ended with the save refusing on a deleted recent-file candidate. These
pins keep the new witness strictly evidence-gated: existing on disk, and in
the extension-less-title branch still content-matched against the live
fingerprint."""

from __future__ import annotations

import os
import time
from pathlib import Path

from fl_studio_mcp import flp_builder, flp_transaction


def _make_project(path: Path, *, title: str = "Base") -> Path:
    flp_builder.build_flp(
        path,
        tempo=120.0,
        title=title,
        channels=[{"name": "Kick", "kind": "sampler", "mixer_track": 1}],
        patterns=[{"index": 1, "name": "Drums",
                   "notes": [{"channel": 0, "midi": 60, "start_bar": 0.0, "length_bars": 0.25}]}],
        dry_run=False,
    )
    return path


_FP = {"title": "Base", "channel_count": 1, "ppq": 96}


# --- extension-less title branch (the b14 incident shape) -------------------


def test_extensionless_launch_arg_resolves_when_recent_list_is_stale(tmp_path):
    proj = _make_project(tmp_path / "fresh_project.flp")
    stale = tmp_path / "gone" / "b13_house_start.flp"  # prior session's entry, deleted
    res = flp_transaction.resolve_live_project_path(
        window_title="Base - FL Studio 2026",
        recent_paths=[stale], live_fingerprint=dict(_FP),
        launch_args=[proj])
    assert res["ok"] is True
    assert Path(res["path"]) == proj.resolve()
    assert res["resolved_via"] == "launch_argv_content_match"
    assert "launched with" in res["note"]


def test_extensionless_launch_arg_without_fingerprint_still_refuses(tmp_path):
    proj = _make_project(tmp_path / "fresh_project.flp")
    res = flp_transaction.resolve_live_project_path(
        window_title="Base - FL Studio 2026", recent_paths=[],
        launch_args=[proj])
    assert res["ok"] is False
    assert res["reason"] == "no_saved_project_in_window_title"


def test_extensionless_launch_arg_identity_mismatch_is_ignored(tmp_path):
    proj = _make_project(tmp_path / "fresh_project.flp")
    res = flp_transaction.resolve_live_project_path(
        window_title="Base - FL Studio 2026", recent_paths=[],
        live_fingerprint={"title": "Something else", "channel_count": 1, "ppq": 96},
        launch_args=[proj])
    assert res["ok"] is False
    assert res["reason"] == "recent_project_missing_on_disk"


def test_extensionless_launch_arg_missing_on_disk_yields_missing_on_disk(tmp_path):
    # The argv file entered the pool (resolve() does not require existence), so
    # an empty result is a content-match failure, not an empty-pool refusal.
    res = flp_transaction.resolve_live_project_path(
        window_title="Base - FL Studio 2026", recent_paths=[],
        live_fingerprint=dict(_FP),
        launch_args=[tmp_path / "ghost.flp"])
    assert res["ok"] is False
    assert res["reason"] == "recent_project_missing_on_disk"


def test_extensionless_empty_recent_list_and_no_launch_args_still_refuses(tmp_path):
    res = flp_transaction.resolve_live_project_path(
        window_title="Base - FL Studio 2026", recent_paths=[],
        live_fingerprint=dict(_FP), launch_args=[])
    assert res["ok"] is False
    assert res["reason"] == "no_saved_project_in_window_title"


def test_extensionless_mru_match_and_launch_match_disagree_is_ambiguous(tmp_path):
    a = _make_project(tmp_path / "A.flp")
    b = _make_project(tmp_path / "B.flp")
    res = flp_transaction.resolve_live_project_path(
        window_title="Base - FL Studio 2026", recent_paths=[a],
        live_fingerprint=dict(_FP), launch_args=[b])
    assert res["ok"] is False
    assert res["error"] == "ambiguous_project"
    assert len(res["candidates"]) == 2


def test_extensionless_same_file_in_mru_and_launch_keeps_mru_provenance(tmp_path):
    proj = _make_project(tmp_path / "Beat.flp")
    res = flp_transaction.resolve_live_project_path(
        window_title="Base - FL Studio 2026", recent_paths=[proj],
        live_fingerprint=dict(_FP), launch_args=[proj])
    assert res["ok"] is True
    assert Path(res["path"]) == proj.resolve()
    assert res["resolved_via"] == "mru_content_match"


def test_extensionless_launch_arg_beats_missing_mru_only_candidate(tmp_path):
    # Recent list holds ONLY a deleted file; the launch argument is the one
    # existing, content-matching candidate and must win (was: refusal).
    proj = _make_project(tmp_path / "Beat.flp")
    res = flp_transaction.resolve_live_project_path(
        window_title="Base - FL Studio 2026",
        recent_paths=[tmp_path / "gone" / "Beat.flp"],
        live_fingerprint=dict(_FP), launch_args=[proj])
    assert res["ok"] is True and Path(res["path"]) == proj.resolve()


# --- named-title branch ------------------------------------------------------


def test_named_launch_arg_resolves_when_absent_from_recent_list(tmp_path):
    proj = _make_project(tmp_path / "MyBeat.flp")
    res = flp_transaction.resolve_live_project_path(
        window_title="MyBeat.flp - FL Studio 2026", recent_paths=[],
        launch_args=[proj])
    assert res["ok"] is True
    assert Path(res["path"]) == proj.resolve()
    assert res["resolved_via"] == "launch_argv_name_match"
    assert res["mru_rank"] is None


def test_named_launch_arg_beats_newest_missing_recent_entry(tmp_path):
    # The recent list's newest same-named entry is gone; the launch argument
    # proves which file is actually live, so no "missing on disk" refusal.
    proj = _make_project(tmp_path / "MyBeat.flp")
    older = _make_project(tmp_path / "older" / "MyBeat.flp")
    res = flp_transaction.resolve_live_project_path(
        window_title="MyBeat.flp - FL Studio 2026",
        recent_paths=[tmp_path / "gone" / "MyBeat.flp", older],
        launch_args=[proj])
    assert res["ok"] is True and Path(res["path"]) == proj.resolve()


def test_named_launch_arg_with_expected_save_ts_checks_mtime_skew(tmp_path):
    proj = _make_project(tmp_path / "MyBeat.flp")
    old = time.time() - 3600
    os.utime(proj, (old, old))
    res = flp_transaction.resolve_live_project_path(
        window_title="MyBeat.flp - FL Studio 2026", recent_paths=[],
        launch_args=[proj], expected_save_ts=time.time())
    assert res["ok"] is False and res["reason"] == "mtime_skew"


def test_named_launch_arg_with_expected_save_ts_within_skew_resolves(tmp_path):
    proj = _make_project(tmp_path / "MyBeat.flp")
    res = flp_transaction.resolve_live_project_path(
        window_title="MyBeat.flp - FL Studio 2026", recent_paths=[],
        launch_args=[proj], expected_save_ts=proj.stat().st_mtime)
    assert res["ok"] is True and Path(res["path"]) == proj.resolve()


def test_named_two_launch_args_same_name_is_ambiguous(tmp_path):
    a = _make_project(tmp_path / "one" / "MyBeat.flp")
    b = _make_project(tmp_path / "two" / "MyBeat.flp")
    res = flp_transaction.resolve_live_project_path(
        window_title="MyBeat.flp - FL Studio 2026", recent_paths=[],
        launch_args=[a, b])
    assert res["ok"] is False and res["error"] == "ambiguous_project"
    assert len(res["candidates"]) == 2


def test_named_launch_arg_different_name_is_ignored(tmp_path):
    proj = _make_project(tmp_path / "Other.flp")
    res = flp_transaction.resolve_live_project_path(
        window_title="MyBeat.flp - FL Studio 2026", recent_paths=[],
        launch_args=[proj])
    assert res["ok"] is False and res["reason"] == "not_in_recent_projects"


# --- regression: launch_args omitted keeps every old verdict -----------------


def test_no_launch_args_named_branch_unchanged(tmp_path):
    proj = _make_project(tmp_path / "MyBeat.flp")
    res = flp_transaction.resolve_live_project_path(
        window_title="MyBeat.flp - FL Studio 2026", recent_paths=[proj])
    assert res["ok"] is True and res["mru_rank"] == 0
    assert "resolved_via" not in res  # the plain MRU verdict carries no provenance key


def test_no_launch_args_extensionless_branch_unchanged(tmp_path):
    proj = _make_project(tmp_path / "SaveFlow.flp")
    res = flp_transaction.resolve_live_project_path(
        window_title="Base - FL Studio 2026", recent_paths=[proj],
        live_fingerprint=dict(_FP))
    assert res["ok"] is True and res["resolved_via"] == "mru_content_match"


def test_extensionless_case_variant_sources_stay_one_candidate(tmp_path):
    # ab7fe92 regression shape (bit once on ubuntu CI): the same file reaching
    # the resolver via case-variant strings (recent list vs launch args) must
    # stay ONE candidate with MRU provenance - never an ambiguous refusal.
    proj = _make_project(tmp_path / "Beat.flp")
    res = flp_transaction.resolve_live_project_path(
        window_title="Base - FL Studio 2026",
        recent_paths=[tmp_path / "Beat.flp"],
        live_fingerprint=dict(_FP), launch_args=[tmp_path / "beat.flp"])
    assert res["ok"] is True and Path(res["path"]) == proj.resolve()
    assert res["resolved_via"] == "mru_content_match"
