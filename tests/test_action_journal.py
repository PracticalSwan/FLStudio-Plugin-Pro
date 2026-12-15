"""Tests for the in-session write journal and rollback workflows."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from anyio import run
from mcp.client import Client

from fl_studio_mcp import action_journal
from fl_studio_mcp.action_journal import ActionJournal
from fl_studio_mcp.server import build_app
from fl_studio_mcp.tools import mixer as mixer_tools


def test_journal_strategies_and_history_filters():
    j = ActionJournal(max_entries=10)
    j.mark_read_only("mixer_peaks")
    assert j.record("mixer_peaks", {}) is None
    assert j.record("fl_history", {}) is None

    e1 = j.record("mixer_set_volume_db", {"track": 1, "db": -3.0}, result={"volume_db": -3.0, "previous_db": 0.0})
    e2 = j.record("mixer_apply_intent", {"track": 1, "intent": "de_mud", "dry_run": True}, result={"ok": True, "dry_run": True})
    e3 = j.record("mixer_apply_intent", {"track": 1, "intent": "de_mud", "dry_run": False}, result={"ok": True, "checkpoint": "pre-intent-1"})
    e4 = j.record("mixer_load_effect", {"track": 2, "plugin": "Fruity Limiter"}, result={"ok": True, "loaded": [{"slot": 3}]})
    e5 = j.record("pattern_rename", {"index": 1, "name": "Verse"}, result={"ok": True})
    e6 = j.record("project_save", {}, result={"ok": True})
    e7 = j.record("mixer_route", {"src_track": 1, "dst_track": 99}, ok=False, error="out of range")
    e8 = j.record("plugin_next_preset", {"index": 0, "slot": -1, "location": "channel"}, result={"ok": True})

    assert e1.strategy == "manual" and e1.inverse is None
    assert e2.strategy == "noop"
    assert e3.strategy == "manual" and e3.checkpoint == "pre-intent-1"
    assert e4.strategy == "manual" and e4.inverse is None
    assert e5.strategy == "manual"
    assert e6.strategy == "manual"
    assert e7.strategy == "noop" and not e7.ok
    assert e8.strategy == "manual" and e8.inverse is None

    hist = j.history(limit=20, include_failed=False)
    assert hist["returned"] == 7
    assert hist["rollbackable_count"] == 0
    mixer_only = j.history(tool_prefix="mixer_")
    assert all(row["tool"].startswith("mixer_") for row in mixer_only["entries"])


def test_journal_rollback_executes_in_reverse_order(monkeypatch):
    identity = {"controller": "test", "project": 1}
    monkeypatch.setattr(action_journal, "current_workflow_identity", lambda: identity)
    calls = []
    native = {"bpm": 128}
    def call(action, **params):
        if action == "meta.ping":
            return {"identity": identity, "project_state": "ready"}
        assert action == "transport.setTempo"
        assert params["expected_tempo_milli"] == native["bpm"] * 1000
        previous = native["bpm"]
        native["bpm"] = params["bpm"]
        calls.append(params)
        return {"bpm": native["bpm"], "previous_bpm": previous}
    monkeypatch.setattr(action_journal, "get_client", lambda: SimpleNamespace(call=call))
    j = ActionJournal()
    older = j.record("transport_set_tempo", {"bpm": 127}, result={"previous_bpm": 126, "bpm": 127})
    j.record("transport_set_tempo", {"bpm": 128}, result={"previous_bpm": 127, "bpm": 128})
    preview = j.rollback(steps=2)
    assert all(row["actionable"] for row in preview["plan"]) and not calls
    result = j.rollback(entry_id=older.id, dry_run=False)
    assert result["ok"] and native["bpm"] == 126
    assert calls == [{"bpm": 127, "expected_tempo_milli": 128000},
                     {"bpm": 126, "expected_tempo_milli": 127000}]
    assert j.history(include_rolled_back=False)["returned"] == 0
    with pytest.raises(ValueError, match="not found"):
        j.rollback(entry_id=older.id)
    with pytest.raises(ValueError, match="either steps or entry_id"):
        j.rollback(steps=1, entry_id=1)


def test_journal_skips_fl_undo_when_disabled():
    j = ActionJournal()
    j.record("channel_set_name", {"index": 0, "name": "Lead"}, result={"ok": True})
    out = j.rollback(steps=1, dry_run=False, allow_fl_undo=False)
    assert not out["ok"] and out["results"][0]["skipped"] is True


def test_journal_partial_failure_retains_checkpoint_for_manual_recovery_and_empty_macro_is_noop(monkeypatch):
    monkeypatch.setattr(action_journal, "get_client", lambda: pytest.fail("automatic checkpoint restore"))
    j = ActionJournal()
    empty = j.record("mixer_auto_fix", {"dry_run": False}, result={"ok": True, "dry_run": False, "planned": []})
    assert empty.strategy == "noop"
    partial = j.record("mixer_apply_chain", {"track": 2}, result={"ok": False, "checkpoint": "pre-chain-partial", "error": "step 2 failed"})
    assert not partial.ok and partial.strategy == "manual" and partial.checkpoint == "pre-chain-partial"
    assert j.history()["rollbackable_count"] == 0
    result = j.rollback(dry_run=False)
    assert not result["ok"] and result["results"][0]["skipped"]


def test_journal_middleware_records_live_mcp_writes_only(monkeypatch):
    monkeypatch.setenv("FLMCP_TOOLSETS", "all")
    monkeypatch.delenv("FLMCP_DISABLE_TOOLS", raising=False)

    class StubClient:
        def call(self, action, **params):
            if action == "mixer.count":
                return {"count": 16}
            if action == "mixer.mute":
                return {"ok": True, "track": params["track"], "is_muted": params["muted"]}
            return {"ok": True}

    monkeypatch.setattr(mixer_tools, "get_client", StubClient)

    async def exercise():
        async with Client(build_app()) as client:
            # Read-only call must NOT enter journal.
            r1 = await client.call_tool("mixer_count", {})
            assert not r1.is_error
            # Write call MUST enter journal.
            r2 = await client.call_tool("mixer_mute", {"track": 1, "muted": True})
            assert not r2.is_error
            hist = (await client.call_tool("fl_history", {})).structured_content
            assert [e["tool"] for e in hist["entries"]] == ["mixer_mute"]
            assert hist["entries"][0]["ok"] is True

    run(exercise)


def test_journal_tool_lists_match_catalog_and_patch_morph_list_is_noop(monkeypatch):
    monkeypatch.setenv("FLMCP_TOOLSETS", "all,unsupported")
    monkeypatch.delenv("FLMCP_DISABLE_TOOLS", raising=False)
    catalog_names = {t.name for t in run(build_app().list_tools)}
    unknown = (action_journal._MANUAL_TOOLS | action_journal._NON_JOURNALED_TOOLS) - catalog_names
    assert not unknown, f"Stale tool names in action_journal: {sorted(unknown)}"

    j = ActionJournal()
    e_list = j.record("plugin_patch_morph", {"action": "list"}, result={"ok": True, "count": 0, "snapshots": []})
    e_snap = j.record("plugin_patch_morph", {"action": "snapshot", "name": "s1"}, result={"ok": True, "name": "s1"})
    e_eq_plan = j.record("mixer_fit_eq2_master", {"audio_path": "mix.wav", "target": "dnb", "apply": False}, result={"ok": True})
    e_eq_apply = j.record(
        "mixer_fit_eq2_master",
        {"audio_path": "mix.wav", "target": "dnb", "apply": True},
        result={"ok": True, "applied": True, "checkpoint": "pre-eq2-master-1"},
    )
    assert e_list.strategy == "noop"
    assert e_snap.strategy == "manual"
    assert e_eq_plan.strategy == "noop"
    assert e_eq_apply.strategy == "manual" and e_eq_apply.checkpoint == "pre-eq2-master-1"
    assert j.history()["rollbackable_count"] == 0


def test_legacy_global_undo_cannot_be_authorized_by_journal_flags(monkeypatch):
    monkeypatch.setattr(action_journal, "get_client", lambda: pytest.fail("global Undo dispatched"))
    j = ActionJournal()
    row = j.record("channel_set_name", {"index": 0, "name": "Lead"}, result={"ok": True})
    assert row.strategy == "manual"
    # Old persisted strategy labels must not re-enable the removed operation.
    row.strategy = "fl_undo"
    assert j.history()["rollbackable_count"] == 0
    preview = j.rollback(dry_run=True, allow_global_undo=True)
    assert not preview["plan"][0]["actionable"]
    assert preview["plan"][0]["reason"] == action_journal.MANUAL_ROLLBACK_REASON
    outcome = j.rollback(dry_run=False, allow_global_undo=True, allow_prior_session=True)
    assert not outcome["ok"] and outcome["skipped"] == [row.id] and not row.rolled_back


def test_rollback_stops_at_a_blocked_entry_unless_skip_blocked(monkeypatch):
    identity = {"controller": "test", "project": 1}
    monkeypatch.setattr(action_journal, "current_workflow_identity", lambda: identity)
    calls = []
    def call(action, **params):
        if action == "meta.ping":
            return {"identity": identity, "project_state": "ready"}
        calls.append((action, params))
        return {"previous_bpm": 127, "bpm": 126}
    monkeypatch.setattr(action_journal, "get_client", lambda: SimpleNamespace(call=call))
    j = ActionJournal()
    older = j.record("transport_set_tempo", {"bpm": 127}, result={"previous_bpm": 126, "bpm": 127})
    manual = j.record("project_save", {}, result={"ok": True})
    out = j.rollback(steps=2, dry_run=False)
    assert not out["ok"] and out["skipped"] == [manual.id]
    assert out["stopped_at"] == manual.id and out["not_attempted"] == [older.id] and calls == []
    out = j.rollback(steps=2, dry_run=False, skip_blocked=True)
    assert out["skipped"] == [manual.id] and older.rolled_back
    assert calls == [("transport.setTempo", {"bpm": 126, "expected_tempo_milli": 127000})]


def test_unreadable_journal_is_not_overwritten_and_merges_when_readable(monkeypatch, tmp_path):
    monkeypatch.delenv("FLMCP_JOURNAL_PATH", raising=False)
    path = tmp_path / "journal.json"
    first = ActionJournal(persist_path=path)
    for i in range(3):
        first.record("pattern_rename", {"index": i}, result={"ok": True})
    before = path.read_bytes()

    real_read = type(path).read_text
    locked = {"on": True}

    def read_text(self, *a, **k):
        if self == path and locked["on"]:
            raise PermissionError(32, "The process cannot access the file because it is being used")
        return real_read(self, *a, **k)

    monkeypatch.setattr(type(path), "read_text", read_text)
    j = ActionJournal(persist_path=path)  # restart while an AV scanner holds the file
    assert j._load_failed and "being used" in j._load_error and j.quarantined_path is None
    e_new = j.record("pattern_move", {"direction": 1}, result={"ok": True})
    assert e_new.id == 1  # nothing to number after yet
    assert path.read_bytes() == before  # still locked: the history is not replaced

    locked["on"] = False
    e_next = j.record("channel_set_name", {"index": 0, "name": "Kick"}, result={"ok": True})
    assert not j._load_failed
    data = json.loads(path.read_text(encoding="utf-8"))
    assert [row["id"] for row in data["entries"]] == [1, 2, 3, 4, 5] and data["next_id"] == 6
    assert [row["tool"] for row in data["entries"]] == ["pattern_rename"] * 3 + ["pattern_move", "channel_set_name"]
    assert (e_new.id, e_next.id) == (4, 5)
    prior = {e["id"]: e.get("from_prior_session", False) for e in j.history()["entries"]}
    assert prior == {1: True, 2: True, 3: True, 4: False, 5: False}
    assert j.record("pattern_rename", {}, result={"ok": True}).id == 6


def test_journal_is_memory_only_by_default(monkeypatch, tmp_path):
    monkeypatch.delenv("FLMCP_JOURNAL_PATH", raising=False)
    j = ActionJournal()
    assert j.persist_path is None
    j.record("pattern_rename", {"index": 1, "name": "A"}, result={"ok": True})
    assert not list(tmp_path.iterdir())


def test_journal_persists_across_restarts(monkeypatch, tmp_path):
    monkeypatch.delenv("FLMCP_JOURNAL_PATH", raising=False)
    identity = {"controller": "test", "project": 1}
    monkeypatch.setattr(action_journal, "current_workflow_identity", lambda: identity)
    path = tmp_path / "sub" / "journal.json"
    j = ActionJournal(persist_path=path)
    e1 = j.record("transport_set_tempo", {"bpm": 127}, result={"previous_bpm": 126, "bpm": 127})
    e2 = j.record("mixer_apply_chain", {"track": 1}, result={"ok": True, "checkpoint": "cp-7"})
    j.record("project_save", {}, result={"ok": True})
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["version"] == 1 and data["next_id"] == 4 and len(data["entries"]) == 3
    assert {p.name for p in path.parent.iterdir()} == {"journal.json", "journal.json.lock"}
    j2 = ActionJournal(persist_path=path)
    assert j2.history()["total_recorded"] == 3 and j2.history()["rollbackable_count"] == 1
    assert j2._entries[1].checkpoint == "cp-7"
    assert j2.record("pattern_rename", {"index": 1}, result={"ok": True}).id == 4
    calls = []
    def call(action, **params):
        calls.append(action)
        return {"identity": identity, "project_state": "ready"} if action == "meta.ping" else {"previous_bpm": 127, "bpm": 126}
    monkeypatch.setattr(action_journal, "get_client", lambda: SimpleNamespace(call=call))
    blocked = j2.rollback(entry_id=e1.id, dry_run=False, skip_blocked=True)
    assert not blocked["ok"] and calls == []
    assert any(r.get("reason") == action_journal.PRIOR_SESSION_REASON for r in blocked["results"])
    stopped = j2.rollback(entry_id=e1.id, dry_run=False, allow_prior_session=True)
    assert stopped["stopped_at"] == 4 and stopped["not_attempted"] == [3, 2, 1]
    done = j2.rollback(entry_id=e1.id, dry_run=False, allow_prior_session=True, skip_blocked=True)
    assert done["skipped"] == [4, 3, e2.id] and calls == ["meta.ping", "transport.setTempo"]
    j3 = ActionJournal(persist_path=path)
    assert {e["id"]: e["rolled_back"] for e in j3.history()["entries"]}[e1.id] is True
    assert not j3.mark_rolled_back(999)
    assert j3.clear() == 4
    assert json.loads(path.read_text(encoding="utf-8"))["entries"] == []
    assert ActionJournal(persist_path=path).record("pattern_rename", {}, result={"ok": True}).id == 5


def test_journal_env_var_enables_persistence(monkeypatch, tmp_path):
    path = tmp_path / "env_journal.json"
    monkeypatch.setenv("FLMCP_JOURNAL_PATH", str(path))
    j = ActionJournal()
    assert j.persist_path == path
    j.record("pattern_rename", {"index": 1, "name": "A"}, result={"ok": True})
    assert len(json.loads(path.read_text(encoding="utf-8"))["entries"]) == 1


def test_default_journal_path_lives_in_bridge_dir(monkeypatch, tmp_path):
    monkeypatch.setenv("FLMCP_BRIDGE_DIR", str(tmp_path))
    assert action_journal.default_journal_path() == tmp_path / "action_journal.json"


@pytest.mark.parametrize("content", [b"{not json", b"\xff\xfe\x00garbage", b'{"entries": 5}'])
def test_corrupt_journal_is_quarantined(monkeypatch, tmp_path, content):
    monkeypatch.delenv("FLMCP_JOURNAL_PATH", raising=False)
    path = tmp_path / "journal.json"
    path.write_bytes(content)
    j = ActionJournal(persist_path=path)
    assert j.history()["total_recorded"] == 0
    assert j.quarantined_path is not None and j.quarantined_path.read_bytes() == content
    assert not path.exists()
    j.record("pattern_rename", {"index": 1}, result={"ok": True})
    assert len(json.loads(path.read_text(encoding="utf-8"))["entries"]) == 1


def test_invalid_rows_are_skipped_on_load(monkeypatch, tmp_path):
    monkeypatch.delenv("FLMCP_JOURNAL_PATH", raising=False)
    path = tmp_path / "journal.json"
    good = {"id": 3, "timestamp": "t", "tool": "pattern_rename", "args": {}, "ok": True, "strategy": "fl_undo"}
    path.write_text(json.dumps({"version": 1, "next_id": 9, "entries": [
        good,
        {"id": "x", "tool": "a", "strategy": "fl_undo"},
        {"id": 4, "tool": "a", "strategy": "bogus"},
        {"id": 5, "tool": "a", "strategy": "inverse", "inverse": None},
        {"id": 6, "tool": "a", "strategy": "checkpoint"},
        {"id": 7, "tool": "a", "strategy": ["unhashable"]},
        "nope",
    ]}), encoding="utf-8")
    j = ActionJournal(persist_path=path)
    assert [e["id"] for e in j.history()["entries"]] == [3]
    assert j.quarantined_path is None
    assert j.record("pattern_rename", {}, result={"ok": True}).id == 9


def test_save_failure_never_raises(monkeypatch, tmp_path):
    monkeypatch.delenv("FLMCP_JOURNAL_PATH", raising=False)
    j = ActionJournal(persist_path=tmp_path / "journal.json")
    monkeypatch.setattr(action_journal.os, "replace",
                        lambda *a: (_ for _ in ()).throw(PermissionError("locked")))
    assert j.record("pattern_rename", {}, result={"ok": True}) is not None
    assert not [p for p in tmp_path.iterdir() if p.suffix == ".tmp"]


def test_mcp_fl_rollback_forwards_skip_blocked(monkeypatch):
    from fl_studio_mcp.tools import patterns as pattern_tools

    monkeypatch.setenv("FLMCP_TOOLSETS", "all")
    monkeypatch.delenv("FLMCP_DISABLE_TOOLS", raising=False)
    calls = []

    class StubClient:
        def call(self, action, **params):
            calls.append((action, params))
            return {"ok": True}

    monkeypatch.setattr(pattern_tools, "get_client", StubClient)
    monkeypatch.setattr(mixer_tools, "get_client", StubClient)
    monkeypatch.setattr(action_journal, "get_client", StubClient)

    async def exercise():
        async with Client(build_app()) as client:
            await client.call_tool("pattern_move", {"direction": 1})
            await client.call_tool("mixer_mute", {"track": 1, "muted": True})
            hist = (await client.call_tool("fl_history", {})).structured_content
            older_id = hist["entries"][-1]["id"]
            # Default skip_blocked=False stops at the newer blocked fl_undo (mixer_mute).
            stopped = (await client.call_tool(
                "fl_rollback", {"entry_id": older_id, "dry_run": False},
            )).structured_content
            assert stopped["ok"] is False and stopped["stopped_at"] == hist["entries"][0]["id"]
            assert older_id in stopped["not_attempted"]
            # Even explicit skipping cannot authorize an unguarded older inverse.
            continued = (await client.call_tool(
                "fl_rollback", {"entry_id": older_id, "dry_run": False, "skip_blocked": True},
            )).structured_content
            assert ("patterns.move", {"direction": -1}) not in calls
            assert older_id in continued.get("skipped", [])
            assert continued["ok"] is False

    run(exercise)
