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
        def finish_verified_save(self, request_id, path, before):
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
