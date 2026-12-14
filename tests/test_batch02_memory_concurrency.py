"""Project memory must not overwrite changes made since its initial read."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from fl_studio_mcp import project_memory as pm


def test_stale_snapshot_cannot_replace_newer_memory(tmp_path):
    project = tmp_path / "song.flp"
    first, second = pm.load_memory(project), pm.load_memory(project)
    pm.update_roles(first, {0: "kick"})
    pm.save_memory(first)
    pm.update_roles(second, {1: "bass"})
    with pytest.raises(OSError, match="changed since"):
        pm.save_memory(second)
    assert pm.load_memory(project)["channel_roles"]["0"]["role"] == "kick"
    fresh = pm.load_memory(project)
    pm.update_roles(fresh, {1: "bass"})
    pm.save_memory(fresh)
    assert set(pm.load_memory(project)["channel_roles"]) == {"0", "1"}


def test_concurrent_memory_saves_have_one_winner(tmp_path):
    project = tmp_path / "song.flp"
    barrier = Barrier(2)

    def write(index, role):
        memory = pm.load_memory(project)
        pm.update_roles(memory, {index: role})
        barrier.wait(timeout=5)
        try:
            pm.save_memory(memory)
            return True
        except OSError as exc:
            assert "changed since" in str(exc)
            return False

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(write, 0, "kick"), pool.submit(write, 1, "bass")]
        assert sum(f.result(timeout=10) for f in futures) == 1
    assert len(pm.load_memory(project)["channel_roles"]) == 1


def test_unpreserved_corrupt_memory_cannot_be_overwritten(tmp_path, monkeypatch):
    sidecar = tmp_path / "song.flmcp.json"
    sidecar.write_bytes(b"{broken")
    monkeypatch.setattr(pm.os, "replace", lambda *a: (_ for _ in ()).throw(PermissionError("locked")))
    memory = pm.load_memory(tmp_path / "song.flp")
    assert pm.READ_ERROR_KEY in memory
    with pytest.raises(OSError, match="initial load failed"):
        pm.save_memory(memory)
    assert sidecar.read_bytes() == b"{broken"
