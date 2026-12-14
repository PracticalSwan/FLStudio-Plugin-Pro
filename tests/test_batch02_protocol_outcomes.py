"""Independent audit regressions for transport and batch receipts."""
import json
import time

import pytest

from fl_studio_mcp import __version__, protocol
from fl_studio_mcp.action_journal import ActionJournal
from fl_studio_mcp.bridge_client import BridgeClient, _read_object


@pytest.mark.parametrize("payload", [
    {"action": "test.echo", "params": {"value": float("nan")}},
    {"action": "test.echo", "params": {"value": float("inf")}},
    {"action": "test.echo", "id": 8},
    {"action": "test.echo", "protocol": 99},
    {"action": "test.echo", "params": {"nested": [{1: "numeric", "1": "string"}]}},
])
def test_invalid_command_encoding(payload):
    with pytest.raises(ValueError):
        protocol.encode_command(42, payload)


@pytest.mark.parametrize("raw", [
    '{"ok":true,"ok":false}', '{"x":NaN}', '{"x":1e999}',
])
def test_invalid_wire_objects_are_rejected(tmp_path, raw):
    file = tmp_path / "wire.json"
    file.write_text(raw, encoding="utf-8")
    assert _read_object(file) == {}


@pytest.mark.parametrize("patch", [
    {"protocol": float(protocol.PROTOCOL)}, {"bridge_version": "99.0.0"}, {"bridge_version": "1.0.0"},
    {"project_state": []}, {"project_state": {}}, {"project_state": None},
    {"project_state": True}, {"project_state": "unknown"}, {"pid": True},
    {"pid": 1 << 100}, {"ts": True}, {"ts": []}, {"ts": None},
    {"identity": {"controller": "test", "project": False}},
    {"identity": {"controller": "test", "project": 1 << 100}},
    {"identity": {"controller": [], "project": 0}},
])
def test_heartbeat_rejects_incompatible_version(tmp_path, patch):
    client = BridgeClient(bridge_dir=tmp_path)
    heartbeat = {"protocol": protocol.PROTOCOL, "bridge_version": __version__, "ts": time.time(),
                 "identity": {"controller": "test", "project": 0}, "project_state": "ready", "pid": 1}
    heartbeat.update(patch)
    client.heartbeat_file.write_text(json.dumps(heartbeat), encoding="utf-8")
    assert not client.is_connected()


@pytest.mark.parametrize("windows", [
    [(1, "TFruityLoopsMainForm", "First", 10), (2, "TFruityLoopsMainForm", "Second", 20)],
    [(1, "TFruityLoopsMainForm", "Other", 20)],
])
def test_ambiguous_live_window_blocks_controller_dispatch(tmp_path, monkeypatch, windows):
    from types import SimpleNamespace
    from fl_studio_mcp import fl_windows

    monkeypatch.setattr(fl_windows, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(fl_windows, "_user32", lambda: object())
    monkeypatch.setattr(fl_windows, "_windows", lambda *a, **kw: windows)
    client = BridgeClient(bridge_dir=tmp_path, timeout=0.1)
    heartbeat = {"protocol": protocol.PROTOCOL, "bridge_version": __version__,
                 "ts": time.time(), "identity": {"controller": "test", "project": 0},
                 "project_state": "ready", "pid": 10}
    client.heartbeat_file.write_text(json.dumps(heartbeat), encoding="utf-8")
    assert not client.is_connected()
    with pytest.raises(protocol.RPCError, match="instance|window"):
        client.call("transport.setTempo", bpm=128)
    assert not client.command_file.exists()


@pytest.mark.parametrize("tool,result", [
    ("automation_record_tempo", {"ok": True, "mode": "async", "scheduled": 2}),
    ("fl_batch", {"ok": True, "results": [
        {"ok": True, "result": {"ok": True, "mode": "async", "scheduled": 2}}]}),
])
def test_journal_pending_dispatch_is_not_completion_or_rollbackable(tool, result):
    journal = ActionJournal(persist=False)
    journal.record("pattern_rename", {}, result={"ok": True})
    entry = journal.record(tool, {}, result=result)
    assert entry is not None and not entry.ok and entry.status == "pending"
    assert journal.history()["entries"][0]["status"] == "pending"
    plan = journal.rollback(steps=2, dry_run=True, allow_global_undo=True)["plan"]
    assert plan[0]["id"] == entry.id and not plan[0]["actionable"]


@pytest.mark.parametrize("result", [
    {"ok": "false"},
    {"results": [{"ok": True, "result": 1}, {"ok": False, "error": "failure"}]},
    {"results": [{"ok": "false", "result": 1}]},
])
def test_batch_journal_rejects_incomplete_success(result):
    entry = ActionJournal(persist=False).record("fl_batch", {}, result=result)
    assert entry is not None and not entry.ok and entry.error


@pytest.mark.parametrize("first_action, expected", [
    ("transport.setTempo", "partial"),
    ("transport.status", "failed"),
])
def test_journal_preserves_writes_before_failed_read(first_action, expected, tmp_path):
    journal = ActionJournal(persist_path=tmp_path / "journal.json")
    first = journal.record("pattern_rename", {}, result={"ok": True})
    rows = [{"ok": True, "result": {"bpm": 126}}, {"ok": False, "error": "read failed"}]
    entry = journal.record("fl_batch", {"actions": [
        {"action": first_action}, {"action": "transport.status"},
    ]}, result={"ok": False, "results": rows})
    assert entry.status == expected
    reloaded = ActionJournal(persist_path=tmp_path / "journal.json")
    assert reloaded.history()["entries"][0]["batch_outcomes"] == ["returned", "error"]
    plan = journal.rollback(steps=2, dry_run=True, skip_blocked=True,
                            allow_global_undo=True)["plan"]
    assert plan[0]["id"] == (entry.id if expected == "partial" else first.id)
    if expected == "partial":
        assert not plan[0]["actionable"]
