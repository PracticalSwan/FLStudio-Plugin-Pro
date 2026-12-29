"""Native save receipts require a separately verified persisted project."""
from pathlib import Path

import pytest

from fl_studio_mcp import fl_windows, flp_builder, flp_transaction
from fl_studio_mcp.tools import project
from test_fl_windows import Registrar


@pytest.mark.parametrize("persist", [True, False])
def test_save_verifies_actual_file_and_changed_flag(tmp_path, monkeypatch, persist):
    target = tmp_path / "work.flp"
    updated = tmp_path / "updated.flp"
    flp_builder.build_flp(target, tempo=120, dry_run=False)
    flp_builder.build_flp(updated, tempo=126, dry_run=False)
    original = target.read_bytes()
    changed = True

    class Client:
        def recovery_status(self):
            return {"status":"none"}
        def finish_verified_save(self, request_id, path, before, *, live_fingerprint=None):
            assert request_id == "123" and path == target
            assert before != flp_transaction._sha256_file(path) and not changed
            return {"ok":True,"status":"saved","path":str(path),
                    "sha256":flp_transaction._sha256_file(path),"verified":True}
        def call(self, action, **params):
            nonlocal changed
            if action == "meta.ping":
                return {"ok": True, "pid": 10}
            if action == "project.metadata":
                # The typed save fingerprints the live project so the
                # extension-less-title resolver can content-match its file.
                return {"title": "Base", "channel_count": 1, "pattern_count": 1,
                        "mixer_tracks": 18, "ppq": 96}
            if action == "project.changedFlag":
                return {"ok": True, "flag": int(changed)}
            assert action == "project.save"
            if persist:
                target.write_bytes(updated.read_bytes())
                changed = False
            return {"ok": False, "dispatched": True, "status": "dispatched", "request_id":"123"}

    monkeypatch.setattr(project, "get_client", Client)
    monkeypatch.setattr(fl_windows, "fl_main_window_title", lambda **kw: "work.flp - FL Studio 2026")
    monkeypatch.setattr(flp_transaction, "resolve_live_project_path",
                        lambda **kw: {"ok": True, "path": str(target)})
    reg = Registrar()
    project.register(reg)
    result = reg.tools["project_save"]()
    assert result["ok"] is persist
    if persist:
        assert result["status"] == "saved" and Path(result["path"]) == target
        assert result["sha256"] == flp_transaction._sha256_file(target)
        assert target.read_bytes() != original
    else:
        assert result["status"] == "unknown"
        assert target.read_bytes() == original


@pytest.mark.parametrize("windows", [
    [(1, fl_windows.MAIN_FORM_CLASS, "a.flp", 10),
     (2, fl_windows.MAIN_FORM_CLASS, "b.flp", 20)],
    [(1, fl_windows.MAIN_FORM_CLASS, "a.flp", 20)],
])
def test_save_refuses_wrong_or_ambiguous_controller_window(monkeypatch, windows):
    from types import SimpleNamespace

    monkeypatch.setattr(fl_windows, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(fl_windows, "_user32", lambda: object())
    monkeypatch.setattr(fl_windows, "_windows", lambda *_a, **_kw: windows)

    class Client:
        def recovery_status(self):
            return {"status":"none"}
        def call(self, action, **params):
            assert action == "meta.ping"
            return {"ok": True, "pid": 10}

    monkeypatch.setattr(project, "get_client", Client)
    monkeypatch.setattr(flp_transaction, "resolve_live_project_path",
                        lambda **kw: pytest.fail("ambiguous window must not resolve a path"))
    reg = Registrar()
    project.register(reg)
    assert reg.tools["project_save"]()["ok"] is False


def test_save_refuses_unidentified_target(monkeypatch):
    monkeypatch.setattr(fl_windows, "fl_main_window_title", lambda **kw: "Untitled")
    monkeypatch.setattr(flp_transaction, "resolve_live_project_path", lambda **kw: {"ok": False})

    class Client:
        def recovery_status(self):
            return {"status":"none"}
        def call(self, action, **params):
            assert action == "meta.ping"
            return {"ok": True, "pid": 10}

    monkeypatch.setattr(project, "get_client", Client)
    reg = Registrar()
    project.register(reg)
    assert reg.tools["project_save"]()["ok"] is False


def test_save_extensionless_title_completes_verification(tmp_path, monkeypatch):
    """Round-2 audit P1 (2026-12-23): the post-dispatch loop and the save
    completion must resolve with the SAME live fingerprint as the dispatch.
    With an unchanged extension-less title they previously re-resolved without
    it, hit `unsaved_project`, reported a persisted save as `unknown` and left
    the dispatched receipt jamming the recovery gate."""
    target = tmp_path / "SaveFlow.flp"
    updated = tmp_path / "updated.flp"
    flp_builder.build_flp(
        target, tempo=120.0, title="Base",
        channels=[{"name": "Kick", "kind": "sampler", "mixer_track": 1}],
        patterns=[{"index": 1, "name": "Drums",
                   "notes": [{"channel": 0, "midi": 60, "start_bar": 0.0,
                              "length_bars": 0.25}]}],
        dry_run=False)  # same identity class as test_flp_transaction._make_project
    flp_builder.build_flp(
        updated, tempo=120.0, title="Base",
        channels=[{"name": "Kick", "kind": "sampler", "mixer_track": 1}],
        patterns=[{"index": 1, "name": "Drums",
                   "notes": [{"channel": 0, "midi": 60, "start_bar": 0.0,
                              "length_bars": 0.25}]},
                  {"index": 2, "name": "Extra",
                   "notes": [{"channel": 0, "midi": 67, "start_bar": 1.0,
                              "length_bars": 0.25}]}],
        dry_run=False)  # new bytes, but title/channels/ppq stable for the match
    original = target.read_bytes()
    changed = True
    completion_fingerprints = []
    title = "SaveFlow disposable - FL Studio 2026"  # FL 26.2.1: never gains `.flp`

    class Client:
        def recovery_status(self):
            return {"status": "none"}
        def finish_verified_save(self, request_id, path, before, *, live_fingerprint=None):
            assert live_fingerprint is not None, "completion must carry the live fingerprint"
            completion_fingerprints.append(live_fingerprint)
            return {"ok": True, "status": "saved", "path": str(path),
                    "sha256": flp_transaction._sha256_file(path), "verified": True}
        def call(self, action, **params):
            nonlocal changed
            if action == "meta.ping":
                return {"ok": True, "pid": 10}
            if action == "project.metadata":
                return {"title": "Base", "channel_count": 1, "pattern_count": 1,
                        "mixer_tracks": 18, "ppq": 96}
            if action == "project.changedFlag":
                return {"ok": True, "flag": int(changed)}
            assert action == "project.save"
            target.write_bytes(updated.read_bytes())  # native persist; title/channels/ppq stable
            changed = False
            return {"ok": False, "dispatched": True, "status": "dispatched", "request_id": "123"}

    monkeypatch.setattr(project, "get_client", Client)
    monkeypatch.setattr(fl_windows, "fl_main_window_title", lambda **kw: title)
    # The real tool reads FL's MRU; inject exactly one content-matching
    # candidate (updated.flp also matches structurally and would be ambiguous).
    monkeypatch.setattr(flp_transaction, "_recent_mru_entries",
                        lambda **kw: [(target, frozenset({0}))])
    reg = Registrar()
    project.register(reg)
    result = reg.tools["project_save"]()
    assert result["ok"] is True and result["status"] == "saved", result
    assert target.read_bytes() != original
    assert completion_fingerprints[0]["title"] == "Base"


def test_save_named_title_survives_transient_metadata_error(tmp_path, monkeypatch):
    """A title that names its `.flp` never consults the live fingerprint, so a
    transient project.metadata failure must not block an ordinary save."""
    target = tmp_path / "work.flp"
    updated = tmp_path / "updated.flp"
    flp_builder.build_flp(target, tempo=120, dry_run=False)
    flp_builder.build_flp(updated, tempo=126, dry_run=False)
    changed = True

    class Client:
        def recovery_status(self):
            return {"status": "none"}
        def finish_verified_save(self, request_id, path, before, *, live_fingerprint=None):
            assert live_fingerprint is None  # named path: no fingerprint read
            return {"ok": True, "status": "saved", "path": str(path),
                    "sha256": flp_transaction._sha256_file(path), "verified": True}
        def call(self, action, **params):
            nonlocal changed
            if action == "meta.ping":
                return {"ok": True, "pid": 10}
            if action == "project.metadata":
                raise RuntimeError("bridge busy")
            if action == "project.changedFlag":
                return {"ok": True, "flag": int(changed)}
            assert action == "project.save"
            target.write_bytes(updated.read_bytes())
            changed = False
            return {"ok": False, "dispatched": True, "status": "dispatched", "request_id": "77"}

    monkeypatch.setattr(project, "get_client", Client)
    monkeypatch.setattr(fl_windows, "fl_main_window_title",
                        lambda **kw: "work.flp - FL Studio 2026")
    monkeypatch.setattr(flp_transaction, "resolve_live_project_path",
                        lambda **kw: {"ok": True, "path": str(target)})
    reg = Registrar()
    project.register(reg)
    result = reg.tools["project_save"]()
    assert result["ok"] is True and result["status"] == "saved"


@pytest.mark.parametrize("case", ["same", "switched", "late"])
def test_save_noop_requires_operator_disposition_but_late_write_verifies(tmp_path, monkeypatch, case):
    """An unchanged file cannot authenticate operator intent or a fresh save target."""
    target = tmp_path / "work.flp"
    updated = tmp_path / "updated.flp"
    other = tmp_path / "other.flp"
    flp_builder.build_flp(target, tempo=120, title="OnDisk", dry_run=False)
    flp_builder.build_flp(updated, tempo=126, title="OnDisk", dry_run=False)
    flp_builder.build_flp(other, tempo=110, title="Other", dry_run=False)
    original = target.read_bytes()
    other_original = other.read_bytes()
    calls = {"setTempo": 0, "save": 0, "ack": 0, "finish": 0, "clock": 0}

    class Client:
        def recovery_status(self):
            if calls["save"]:
                return {"status": "unknown", "action": "project.save", "request_id": "124"}
            return {"status": "none"}

        def finish_verified_save(self, request_id, path, before, *, live_fingerprint=None):
            calls["finish"] += 1
            assert case == "late" and request_id == "124" and path == target
            assert before != flp_transaction._sha256_file(path)
            return {"ok": True, "status": "saved", "path": str(path),
                    "sha256": flp_transaction._sha256_file(path), "verified": True}

        def acknowledge_recovery(self, request_id, *, operator_disposition):
            calls["ack"] += 1
            return {"status": "operator_acknowledged"}

        def call(self, action, **params):
            if action == "meta.ping":
                return {"ok": True, "pid": 10}
            if action == "transport.status":
                return {"ok": True, "is_playing": False, "is_recording": False, "bpm": 120.0}
            if action == "transport.setTempo":
                calls["setTempo"] += 1
                return {"ok": True, "bpm": params["bpm"]}
            if action == "project.metadata":
                return {"title": "Base", "channel_count": 1, "pattern_count": 1,
                        "mixer_tracks": 18, "ppq": 96}
            if action == "project.changedFlag":
                return {"ok": True, "flag": 0}
            assert action == "project.save", action
            calls["save"] += 1
            if calls["save"] > 1:
                (other if case == "switched" else target).write_bytes(updated.read_bytes())
            return {"ok": False, "dispatched": True, "status": "dispatched",
                    "request_id": str(123 + calls["save"])}

    def monotonic():
        calls["clock"] += 1
        if calls["clock"] == 2 and case == "late":
            target.write_bytes(updated.read_bytes())
        return calls["clock"] * 4.0

    monkeypatch.setattr(project, "get_client", Client)
    monkeypatch.setattr(project.time, "monotonic", monotonic)
    monkeypatch.setattr(fl_windows, "fl_main_window_title",
                        lambda **kw: "Other - FL Studio 2026" if case == "switched" and calls["save"]
                        else "Fresh session - FL Studio 2026")
    monkeypatch.setattr(flp_transaction, "resolve_live_project_path",
                        lambda **kw: {"ok": True, "path": str(other if kw["window_title"].startswith("Other") else target)})
    reg = Registrar()
    project.register(reg)
    result = reg.tools["project_save"]()
    assert calls["setTempo"] == 0 and calls["save"] == 1 and calls["ack"] == 0
    assert other.read_bytes() == other_original
    if case == "late":
        assert result["ok"] is True and result["status"] == "saved"
        assert calls["finish"] == 1 and target.read_bytes() == updated.read_bytes()
    else:
        assert result["ok"] is False and result["status"] == "unknown"
        assert calls["finish"] == 0 and target.read_bytes() == original
