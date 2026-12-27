"""Tests for the file-based piano-roll bridge fallbacks (no FL / no MIDI)."""

from __future__ import annotations

import copy
import json
import os
import runpy
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from fl_studio_mcp import __version__, file_bridge
from test_fl_windows import Registrar


def test_open_piano_roll_without_channel_is_noop():
    r = file_bridge.open_piano_roll(channel=None)
    assert r["opened"] is False
    assert "channel" in r["reason"].lower()


def test_stage_and_run_reports_missing_pyscript(monkeypatch, tmp_path):
    # Point the piano-roll dir at an empty temp dir so is_installed() is False.
    monkeypatch.setitem(file_bridge.__dict__, "PR_DIR", tmp_path)
    r = file_bridge.stage_and_run([{"action": "clear"}])
    assert r["ok"] is False
    assert "not installed" in r["error"].lower()


def test_clear_request_queue_writes_empty_list(monkeypatch, tmp_path):
    req = tmp_path / "fLMCP_request.json"
    monkeypatch.setitem(file_bridge.__dict__, "REQUEST_FILE", req)
    file_bridge.clear_request_queue()
    assert req.read_text(encoding="utf-8").strip() == "[]"


def test_keystroke_delegates_to_file_bridge():
    # keystroke.py should no longer own its own copy of the paths.
    from fl_studio_mcp import keystroke
    assert keystroke.state_file() == file_bridge.STATE_FILE
    assert keystroke.request_file() == file_bridge.REQUEST_FILE


def _score_controller(monkeypatch, tmp_path, *, channel=0, pattern=1):
    from fl_studio_mcp import bridge_client, fl_windows

    client = bridge_client.BridgeClient(bridge_dir=tmp_path)
    selected = {"selected_channel": channel, "selected_pattern": pattern}
    heartbeat = {"identity": {"controller": f"{os.getpid()}:test", "project": 0},
                 "pid": os.getpid(), "project_state": "ready", "last_id": 0}

    def call(action, **params):
        if action == "ui.openPianoRoll":
            selected.update(selected_channel=params["channel"], selected_pattern=params["pattern"])
            return {"ok": True, "channel": params["channel"], "target_method": "event_editor"}
        if action == "project.metadata":
            return dict(selected)
        assert action == "meta.ping"
        return {**heartbeat, "ok": True}

    monkeypatch.setattr(client, "call", call)
    monkeypatch.setattr(client, "_require_heartbeat", lambda *_: heartbeat)
    monkeypatch.setattr(bridge_client, "get_client", lambda: client)
    monkeypatch.setattr(fl_windows, "supports_bound_piano_roll_trigger", lambda: True)
    monkeypatch.setattr(fl_windows, "bound_piano_roll_visible", lambda *_: True)
    return client, heartbeat, selected


def _staged(monkeypatch, tmp_path, *, menu_ok, hotkey, state, reason="no piano roll is open"):
    import json
    (tmp_path / "ComposeWithLLM.pyscript").write_text("")
    for name, value in (("PR_DIR", tmp_path), ("REQUEST_FILE", tmp_path / "fLMCP_request.json"),
                        ("STATE_FILE", tmp_path / "fLMCP_state.json")):
        monkeypatch.setitem(file_bridge.__dict__, name, value)
    from fl_studio_mcp import fl_windows, keystroke

    _score_controller(monkeypatch, tmp_path)
    monkeypatch.setattr(file_bridge, "_matching_piano_roll_script", lambda: True)
    def trigger(script, folder, *, expected_pid, publish):
        assert expected_pid == os.getpid() and not file_bridge.REQUEST_FILE.exists()
        publish()
        return {"ok": True, "steps": 5} if menu_ok else {"ok": False, "reason": reason}

    monkeypatch.setattr(fl_windows, "run_piano_roll_script", trigger)
    monkeypatch.setattr(keystroke, "send_hotkey_windows", lambda: hotkey)

    def wait_for_state(wait, expected_request_id):
        if state is None:
            return None
        lease = file_bridge._read_json(file_bridge.REQUEST_FILE)
        file_bridge._write_json(file_bridge.REQUEST_FILE, [])
        return {**state, **{key: lease[key] for key in ("mutation_protocol", "target", "identity")},
                "request_id": expected_request_id, "pid": os.getpid(), "script_build": __version__}

    monkeypatch.setattr(file_bridge, "wait_for_state", wait_for_state)
    result = file_bridge.stage_and_run([{"action": "clear"}], wait_sec=0.1, channel=0, pattern=1)
    return result, json.loads((tmp_path / "fLMCP_request.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("receipt", [
    {"request_id": "current"},
    {"request_id": "current", "noteCount": 1, "notes": [], "errors": [],
     "action_count": 1, "completed_actions": 1, "ppq": 96, "applied_count": 0},
    {"request_id": "current", "noteCount": 0, "notes": [], "errors": [],
     "action_count": 1, "completed_actions": 0, "ppq": 96, "applied_count": 0},
])
def test_matching_request_id_does_not_prove_completion(tmp_path, monkeypatch, receipt):
    monkeypatch.setitem(file_bridge.__dict__, "PR_DIR", tmp_path)
    file_bridge.STATE_FILE.write_text(json.dumps(receipt), encoding="utf-8")
    assert file_bridge.wait_for_state(0.02, expected_request_id="current") is None


@pytest.mark.parametrize("time_quarters", [10**500, float("inf"), float("nan"), -1])
def test_receipt_rejects_out_of_range_note_time(time_quarters):
    receipt = {"request_id": "current", "noteCount": 1, "notes": [{
        "midi": 60, "time_quarters": time_quarters, "duration_quarters": 1,
        "time_bars": 0, "duration_bars": 0.25,
    }], "errors": [], "action_count": 1, "completed_actions": 1, "ppq": 96, "applied_count": 0}
    assert not file_bridge._valid_receipt(receipt, "current", 1)


def test_stage_rejects_incomplete_matching_receipt(monkeypatch, tmp_path):
    result, _ = _staged(monkeypatch, tmp_path, menu_ok=True, hotkey=False, state={"noteCount": 0})
    assert not result["ok"]


def test_stage_and_run_prefers_the_tools_menu(monkeypatch, tmp_path):
    result, _ = _staged(monkeypatch, tmp_path, menu_ok=True, hotkey=True, state={
        "noteCount": 0, "notes": [], "errors": [], "action_count": 1,
        "completed_actions": 1, "ppq": 96, "applied_count": 0,
    })
    assert result["ok"] is True
    assert result["trigger"] == "tools_menu"
    assert result["hotkey_sent"] is False


def test_stage_and_run_empties_the_queue_when_the_script_did_not_answer(monkeypatch, tmp_path):
    result, queue = _staged(monkeypatch, tmp_path, menu_ok=False, hotkey=True, state=None)
    assert result["ok"] is False
    assert result["trigger"] is None
    assert queue == []
    assert "Inspect the original Piano Roll before retrying" in result["note"]


def test_stage_and_run_discards_the_queue_after_failed_trigger(monkeypatch, tmp_path):
    result, queue = _staged(monkeypatch, tmp_path, menu_ok=False, hotkey=False, state=None)
    assert result["ok"] is False
    assert result["trigger"] is None
    assert queue == [] and result["status"] == "unknown"
    assert "no piano roll is open" in result["note"]


def test_runtime_data_folder_override_and_script_location(tmp_path, monkeypatch):
    import runpy
    import sys
    from pathlib import Path
    from types import SimpleNamespace
    from fl_studio_mcp import paths
    from fl_studio_mcp.tools import meta
    for name in ("OneDrive", "Relocated"):
        monkeypatch.setenv("FLMCP_USER_DATA_DIR", str(tmp_path/name))
        assert file_bridge.PR_DIR == paths.piano_roll_dir()
        file_bridge.clear_request_queue()
        assert file_bridge.REQUEST_FILE.read_text() == "[]"
        assert file_bridge.STATE_FILE.parent == paths.piano_roll_dir()
        assert meta._piano_roll_status()["pyscript_dir"] == str(paths.piano_roll_dir())
    source = Path(__file__).parents[1]/"fl_bridge/piano_roll/ComposeWithLLM.pyscript"
    installed = file_bridge.PR_DIR/source.name
    installed.write_bytes(source.read_bytes())
    monkeypatch.setitem(sys.modules, "flpianoroll", SimpleNamespace())
    script = runpy.run_path(str(installed))
    assert Path(script["REQUEST"]) == file_bridge.REQUEST_FILE
    assert Path(script["STATE"]) == file_bridge.STATE_FILE


def test_explicit_audio_target_failure_does_not_queue_edit(tmp_path, monkeypatch):
    monkeypatch.setenv("FLMCP_USER_DATA_DIR", str(tmp_path))
    file_bridge.PR_DIR.mkdir(parents=True)
    (file_bridge.PR_DIR/"ComposeWithLLM.pyscript").touch()
    _score_controller(monkeypatch, tmp_path)
    monkeypatch.setattr(file_bridge, "_matching_piano_roll_script", lambda: True)
    monkeypatch.setattr(file_bridge, "open_piano_roll", lambda *a: {"opened": False, "reason": "offline"})
    result = file_bridge.stage_and_run([{"action": "clear"}], channel=1, require_target=True)
    assert not result["ok"] and result["staged_actions"] == 0
    assert not file_bridge.REQUEST_FILE.exists()

@pytest.mark.parametrize("reason", [
    "Allow Accessibility for the calling app.",
    "Open FL Studio and its Piano Roll, then retry the shortcut.",
])
def test_manual_queue_preserves_trigger_hint(tmp_path, monkeypatch, reason):
    result, queue = _staged(monkeypatch, tmp_path, menu_ok=False, hotkey=False, state=None, reason=reason)
    assert reason in result["note"] and queue == []
    assert ("Accessibility" in result["note"]) == ("Accessibility" in reason)


def test_native_note_edits_follow_project_meter_and_preserve_neighbors(tmp_path, monkeypatch):
    import copy
    import runpy
    import sys
    from pathlib import Path
    from types import SimpleNamespace

    class Note:
        velocity = release = fcut = fres = pan = .5
        slide = porta = muted = selected = False
        color = pitchofs = 0
        def clone(self):
            return copy.copy(self)
    notes = []
    class Score:
        PPQ, tsnum, tsden = 96, 7, 2  # FL's 7/8 meter
        noteCount = property(lambda self: len(notes))
        getNote = staticmethod(notes.__getitem__)
        addNote = staticmethod(notes.append)
    monkeypatch.setitem(sys.modules, "flpianoroll", SimpleNamespace(score=Score(), Note=Note))
    source = Path(__file__).parents[1]/"fl_bridge/piano_roll/ComposeWithLLM.pyscript"
    installed = tmp_path / source.name
    installed.write_bytes(source.read_bytes())
    script = runpy.run_path(str(installed))
    dispatch = script["_dispatch"]
    dispatch({"action": "add_chord", "time_bars": 1, "duration_bars": .5, "slide": True,
              "color": 99, "release": .7, "notes": [{"midi": 60}, {"midi": 62}]})
    dispatch({"action": "add_notes", "notes": [{"midi": 60, "time": 1, "duration": 1}]})
    assert [(n.time, n.length) for n in notes] == [(336, 168), (336, 168), (96, 96)]
    unchanged = [vars(n).copy() for n in notes[1:]]
    dispatch({"action": "edit_notes", "filters": {"midi_min": 60, "midi_max": 62,
              "start_bars": 1, "end_bars": 2, "color": 15, "matches": [{"midi": 60, "time_bars": 1}]},
              "updates": {"transpose": -1, "velocity_delta": 2, "time_delta_bars": .5,
                          "duration_bars": .25, "muted": True, "porta": True, "fcut": -1,
                          "fres": 2, "pan": .25, "pitchofs": 200}})
    assert [vars(n) for n in notes[1:]] == unchanged
    dispatch({"action": "duplicate", "source_time_bars": 1.5, "length_bars": .25, "dest_time_bars": 3})
    script["_export_state"]()
    import json
    state = json.loads((tmp_path/"fLMCP_state.json").read_text())
    first, _, _, clone = state["notes"]
    assert (first["midi"], first["time_bars"], first["duration_bars"]) == (59, 1.5, .25)
    for key, value in dict(muted=True, slide=True, porta=True, color=15, velocity=1, fcut=0,
                           fres=1, pitchofs=120, pan=.25, release=.7).items():
        assert first[key] == clone[key] == value
    dispatch({"action": "edit_notes", "filters": {"matches": []}, "updates": {"color": 9}})
    assert notes[0].color == 15
    # Approximate matching is now explicit.
    dispatch({"action": "edit_notes", "filters": {"matches": [{"midi": 59, "time_bars": 1.503, "tolerance_ticks": 6}]},
              "updates": {"color": 7}})
    assert notes[0].color == 7
    dispatch({"action": "edit_notes", "updates": {"color": 2}})
    assert all(n.color == 2 for n in notes)


def test_generator_emits_project_bars_without_controller(monkeypatch):
    from fl_studio_mcp.tools import generators
    monkeypatch.setattr(generators, "stage_and_run", lambda actions, **kw: (actions, kw))
    actions, target = generators._emit_notes_to_piano_roll(
        [{"midi": 64, "time": 1.5, "duration": .5}], channel=3, pattern=2)
    assert actions == [{"action": "clear"}, {"action": "add_notes", "notes": [
        {"midi": 64, "time_bars": 1.5, "duration_bars": .5, "velocity": .8}]}]
    assert target == {"channel": 3, "pattern": 2, "require_target": True}


def test_timeline_selection_roundtrip_and_missing_api(tmp_path, monkeypatch):
    import json
    import runpy
    import sys
    from pathlib import Path
    from types import SimpleNamespace
    from unittest.mock import Mock

    import pytest

    from fl_studio_mcp import fl_windows
    from fl_studio_mcp.tools import piano_roll

    source = Path(__file__).parents[1] / "fl_bridge/piano_roll/ComposeWithLLM.pyscript"
    installed = tmp_path / source.name
    installed.write_bytes(source.read_bytes())
    monkeypatch.setitem(file_bridge.__dict__, "PR_DIR", tmp_path)
    score = SimpleNamespace(PPQ=96, tsnum=7, tsden=2, noteCount=0)
    monkeypatch.setitem(sys.modules, "flpianoroll", SimpleNamespace(score=score))
    script = runpy.run_path(str(installed))

    _score_controller(monkeypatch, tmp_path, channel=3, pattern=2)

    def trigger(*_, publish, **kwargs):
        publish()
        script["apply"]()
        return {"ok": True, "steps": 4}

    monkeypatch.setattr(fl_windows, "run_piano_roll_script", trigger)
    open_target = Mock(return_value={"opened": True, "channel": 3, "pattern": 2})
    monkeypatch.setattr(file_bridge, "open_piano_roll", open_target)
    registered = {}
    registrar = SimpleNamespace(
        read=lambda *a, **k: lambda func: func,
        write=lambda *a, **k: lambda func: registered.setdefault(func.__name__, func),
    )
    piano_roll.register(registrar)
    select = registered["piano_roll_set_timeline_selection"]
    result = select(0.25, 1.5, channel=3, pattern=2)
    assert not result["ok"] and "not supported" in result["error"] and result["hint"]
    score.setTimelineSelection = Mock()
    score.getTimelineSelection = Mock(return_value=(84, 504))
    result = select(0.25, 1.5, channel=3, pattern=2)
    assert result["ok"] and (result["start_tick"], result["end_tick"]) == (84, 504)
    score.setTimelineSelection.assert_called_once_with(84, 504)
    open_target.assert_called_with(3, 2)
    assert result["state"]["time_signature"] == [7, 8]
    with pytest.raises(ValueError, match="finite bars"):
        select(1, .5)
    assert json.loads((tmp_path / "fLMCP_request.json").read_text()) == []


def test_drum_and_voice_tools_forward_explicit_piano_roll_routing(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import Mock

    from fl_studio_mcp.tools import generators, voice

    registered = {}
    registrar = SimpleNamespace(
        read=lambda *a, **k: lambda func: func,
        write=lambda *a, **k: lambda func: registered.setdefault(func.__name__, func),
    )
    voice.register(registrar)
    generators.register(registrar)
    stage = Mock(return_value={"ok": True})
    monkeypatch.setattr(voice, "stage_and_run", stage)
    monkeypatch.setattr(generators, "stage_and_run", stage)
    note = {"midi": 60, "start_sec": 0.5, "duration_sec": 0.25}
    monkeypatch.setattr(voice, "_check_deps", lambda *a, **k: None)
    monkeypatch.setattr(voice, "record_wav", lambda *a, **k: "mic.wav")
    monkeypatch.setattr(voice, "_transcribe", lambda *a, **k: [voice.Note(**note, velocity=1, confidence=1)])
    for name, args in (
        ("voice_to_piano_roll", {}), ("voice_notes_to_piano_roll", {"notes": [note]}),
        ("gen_emit_drum_pattern_notes", {}),
    ):
        assert registered[name](channel=4, pattern=3, **args)["ok"]
        _, kwargs = stage.call_args
        assert (kwargs["channel"], kwargs["pattern"]) == (4, 3)
        assert kwargs["require_target"]


@pytest.fixture
def native_piano_roll(tmp_path, monkeypatch):
    class Note:
        velocity = release = pan = fcut = fres = .5
        muted = selected = porta = slide = False
        color = pitchofs = 0

        def clone(self):
            return copy.copy(self)

    class Score:
        PPQ, tsnum, tsden = 96, 4, 4
        noteCount = property(lambda self: len(self.notes))

        def __init__(self):
            original = Note()
            original.number, original.time, original.length, original.color = 55, 96, 24, 11
            original.muted, original.selected = True, True
            self.notes = [original]
            self.fail_pitch = None

        def getNote(self, index):
            return self.notes[index]

        def deleteNote(self, index):
            self.notes.pop(index)

        def addNote(self, note):
            if note.number == self.fail_pitch:
                raise RuntimeError("native insert failed")
            self.notes.append(note)

    score = Score()
    native = SimpleNamespace(score=score, Note=Note)
    monkeypatch.setitem(sys.modules, "flpianoroll", native)
    source = Path(__file__).parents[1] / "fl_bridge/piano_roll/ComposeWithLLM.pyscript"
    installed = tmp_path / source.name
    installed.write_bytes(source.read_bytes())
    monkeypatch.setitem(file_bridge.__dict__, "PR_DIR", tmp_path)
    script = runpy.run_path(str(installed))
    _score_controller(monkeypatch, tmp_path)
    return native, script


def test_drum_failed_target_preserves_open_score(native_piano_roll, monkeypatch):
    from fl_studio_mcp import fl_windows
    from fl_studio_mcp.tools import generators

    native, script = native_piano_roll
    original = native.score.notes[:]
    trigger = Mock(side_effect=lambda *_: script["apply"]() or {"ok": True})
    monkeypatch.setattr(fl_windows, "run_piano_roll_script", trigger)
    select = Mock(return_value={"opened": False, "reason": "target unavailable"})
    monkeypatch.setattr(file_bridge, "open_piano_roll", select)
    registrar = Registrar()
    generators.register(registrar)
    result = registrar.tools["gen_emit_drum_pattern_notes"](channel=2, pattern=3, clear_first=True)
    assert not result["ok"] and result["staged_actions"] == 0
    select.assert_called_once_with(2, 3)
    trigger.assert_not_called()
    assert not file_bridge.REQUEST_FILE.exists() and native.score.notes == original


@pytest.mark.parametrize(("tool", "params", "target"), [
    ("piano_roll_clear", {"channel": 1}, (1, 1)),
    ("piano_roll_delete_notes", {"pattern": 2, "notes": [{"midi": 55, "time_bars": .25}]}, (0, 2)),
])
def test_direct_edit_refuses_failed_explicit_target(native_piano_roll, monkeypatch, tool, params, target):
    from fl_studio_mcp import fl_windows
    from fl_studio_mcp.tools import piano_roll

    native, _ = native_piano_roll
    original = native.score.notes[0]
    trigger = Mock()
    select = Mock(return_value={"opened": False, "reason": "target unavailable"})
    monkeypatch.setattr(fl_windows, "run_piano_roll_script", trigger)
    monkeypatch.setattr(file_bridge, "open_piano_roll", select)
    registrar = Registrar()
    piano_roll.register(registrar)
    result = registrar.tools[tool](**params)
    assert result == {"ok": False, "error": "target unavailable", "staged_actions": 0}
    select.assert_called_once_with(*target)
    trigger.assert_not_called()
    assert native.score.notes == [original] and not file_bridge.REQUEST_FILE.exists()


def test_failed_import_cannot_run_later_on_another_score(native_piano_roll, tmp_path, monkeypatch):
    from fl_studio_mcp import fl_windows, keystroke, midi_io
    from fl_studio_mcp.tools import piano_roll

    native, script = native_piano_roll
    score_a = native.score
    score_b = type(score_a)()
    scores = {(0, 1): score_a, (1, 2): score_b}

    def select_target(channel, pattern):
        native.score = scores[channel, pattern]
        return {"opened": True, "channel": channel, "pattern": pattern}

    select = Mock(side_effect=select_target)
    monkeypatch.setattr(file_bridge, "open_piano_roll", select)
    def attempted_trigger(*_, publish=None, **kwargs):
        if publish is None:
            # Pre-capture export run: refuse without touching the queue.
            return {"ok": False, "reason": "export unavailable"}
        publish()
        return {"ok": False, "reason": "trigger interrupted"}

    trigger = Mock(side_effect=attempted_trigger)
    monkeypatch.setattr(fl_windows, "run_piano_roll_script", trigger)
    monkeypatch.setattr(keystroke, "send_hotkey_windows", lambda: False)
    input_path, output_path = tmp_path / "input.mid", tmp_path / "output.mid"
    midi_io.write_midi(input_path, [{"midi": 60, "color": 5}])
    output_path.write_bytes(b"existing destination")
    registrar = Registrar()
    piano_roll.register(registrar)
    load = registrar.tools["piano_roll_import_midi"]
    pending = load(str(input_path), channel=0, pattern=1, clear_first=True)
    assert not pending["ok"] and pending["staged_actions"] == 1
    assert pending["status"] == "unknown"
    assert json.loads(file_bridge.REQUEST_FILE.read_text()) == []
    native.score = score_b
    script["apply"]()
    assert [(n.number, n.color) for n in score_a.notes] == [(55, 11)]
    assert [(n.number, n.color) for n in score_b.notes] == [(55, 11)]
    assert output_path.read_bytes() == b"existing destination"
    select.assert_called_once_with(0, 1)
    # One bound (mutation) trigger run; the unbound pre-capture export never
    # publishes through the trigger.
    mutation_runs = [c for c in trigger.call_args_list if c.kwargs.get("publish") is not None]
    assert len(mutation_runs) == 1


def test_legacy_piano_roll_actions_cannot_switch_scores_in_a_single_batch():
    with pytest.raises(ValueError, match="Run legacy Piano Roll actions individually"):
        with file_bridge.guard_piano_roll_actions(("pianoroll.clear", "ui.openPianoRoll")):
            pytest.fail("A legacy edit and a target change must not share a batch")


@pytest.mark.parametrize(("clear_first", "fail_pitch"), [(False, 60), (False, 62), (True, 62)])
def test_midi_import_rolls_back_native_insert_failure(
        native_piano_roll, tmp_path, monkeypatch, clear_first, fail_pitch):
    from fl_studio_mcp import fl_windows, midi_io
    from fl_studio_mcp.tools import piano_roll

    native, script = native_piano_roll
    original = native.score.notes[0]
    before = [vars(n).copy() for n in native.score.notes]
    native.score.fail_pitch = fail_pitch
    deletes = Mock(wraps=native.score.deleteNote)
    native.score.deleteNote = deletes
    def trigger(*_, publish, **kwargs):
        publish()
        script["apply"]()
        return {"ok": True}

    monkeypatch.setattr(fl_windows, "run_piano_roll_script", trigger)
    path = tmp_path / "notes.mid"
    midi_io.write_midi(path, [{"midi": 60, "color": 4}, {"midi": 62, "time": 1}])
    registrar = Registrar()
    piano_roll.register(registrar)
    result = registrar.tools["piano_roll_import_midi"](str(path), channel=0, pattern=1, clear_first=clear_first)
    assert not result["ok"] and result["import_note_count"] == 0
    assert "native insert failed" in result["error"]
    assert ("original notes restored" if clear_first else "original notes preserved") in result["error"]
    assert result["state"]["applied_count"] == 0
    assert result["state"]["errors"][0]["action"] == "import_notes"
    assert [vars(n) for n in native.score.notes] == before
    if not clear_first:
        assert native.score.notes[0] is original
        if fail_pitch == 60:
            deletes.assert_not_called()
        else:
            deletes.assert_called_once_with(1)
    assert json.loads(file_bridge.REQUEST_FILE.read_text()) == []


def test_consumed_import_with_delayed_state_blocks_next_import(native_piano_roll, tmp_path, monkeypatch):
    from fl_studio_mcp import fl_windows, midi_io
    from fl_studio_mcp.tools import piano_roll

    native, script = native_piano_roll
    first_path, second_path = tmp_path / "first.mid", tmp_path / "second.mid"
    midi_io.write_midi(first_path, [{"midi": 64}])
    midi_io.write_midi(second_path, [{"midi": 70}])
    registrar = Registrar()
    piano_roll.register(registrar)
    load = registrar.tools["piano_roll_import_midi"]
    delayed = None

    def trigger(*_, publish, **kwargs):
        nonlocal delayed
        publish()
        delayed = script["_process_queue"]()
        return {"ok": True}

    monkeypatch.setattr(fl_windows, "run_piano_roll_script", trigger)
    monkeypatch.setattr(piano_roll, "stage_and_run",
                        lambda actions, **kwargs: file_bridge.stage_and_run(actions, wait_sec=0, **kwargs))
    first = load(str(first_path), channel=0, pattern=1, clear_first=True)
    assert not first["ok"] and first["state"] is None
    assert json.loads(file_bridge.REQUEST_FILE.read_text()) == []

    script["_export_state"](delayed)
    stale = file_bridge.read_state()
    assert (stale["request_id"], stale["applied_count"]) == (first["request_id"], 1)
    second = load(str(second_path), channel=0, pattern=1, clear_first=True)
    assert not second["ok"] and "Unresolved mutation request" in second["error"]
    assert [n.number for n in native.score.notes] == [64]


def test_expired_piano_roll_request_cannot_mutate_score(native_piano_roll):
    import time

    native, script = native_piano_roll
    before = list(native.score.notes)
    file_bridge.REQUEST_FILE.write_text(json.dumps({
        "request_id": "expired", "expires_at": time.time() - 1,
        "actions": [{"action": "clear"}],
    }))
    script["apply"]()
    assert native.score.notes == before
    assert json.loads(file_bridge.REQUEST_FILE.read_text()) == []


def test_native_piano_roll_rejects_wrong_process(native_piano_roll):
    import os
    import time

    native, script = native_piano_roll
    original = list(native.score.notes)
    file_bridge.REQUEST_FILE.write_text(json.dumps({
        "request_id": "wrong-process", "expires_at": time.time() + 3,
        "identity": {"controller": f"{os.getpid()+1}:test", "project": 0},
        "mutation_protocol": file_bridge.MUTATION_PROTOCOL, "target": {"channel": 0, "pattern": 1},
        "actions": [{"action": "clear"}],
    }))
    script["apply"]()
    assert native.score.notes == original
    receipt = file_bridge.read_state()
    assert receipt["request_id"] == "wrong-process" and receipt["completed_actions"] == 0
    assert "PID" in receipt["errors"][0]["error"]
    assert json.loads(file_bridge.REQUEST_FILE.read_text()) == []


def test_unbound_score_edit_never_stages_or_triggers(native_piano_roll, monkeypatch):
    from fl_studio_mcp import fl_windows

    trigger = Mock(return_value={"ok": False})
    publish = Mock(wraps=file_bridge._write_json)
    monkeypatch.setattr(fl_windows, "run_piano_roll_script", trigger)
    monkeypatch.setattr(file_bridge, "_write_json", publish)
    result = file_bridge.stage_and_run([{"action": "clear"}])
    assert not result["ok"] and result.get("staged_actions") == 0
    publish.assert_not_called()
    trigger.assert_not_called()


def test_score_write_does_not_queue_before_the_expected_menu(native_piano_roll, monkeypatch):
    from fl_studio_mcp import bridge_client, fl_windows

    trigger = Mock(return_value={"ok": False, "reason": "Piano Roll window changed"})
    monkeypatch.setattr(fl_windows, "run_piano_roll_script", trigger)
    result = file_bridge.stage_and_run([{"action": "clear"}], channel=0, pattern=1)
    assert result["status"] == "rejected" and result["staged_actions"] == 0
    assert not file_bridge.REQUEST_FILE.exists()
    assert bridge_client.get_client().recovery_status()["status"] == "rejected"


def test_failed_piano_roll_publication_leaves_no_unknown_callback(native_piano_roll, monkeypatch):
    from fl_studio_mcp import bridge_client, fl_windows

    def trigger(*_, publish, **kwargs):
        try:
            publish()
        except PermissionError:
            return {"ok": False, "reason": "synthetic queue sharing violation"}
        pytest.fail("Queue unexpectedly published")

    monkeypatch.setattr(file_bridge, "_write_json", Mock(side_effect=PermissionError))
    monkeypatch.setattr(fl_windows, "run_piano_roll_script", trigger)
    result = file_bridge.stage_and_run([{"action": "clear"}], channel=0, pattern=1)
    assert result["status"] == "rejected" and not file_bridge.REQUEST_FILE.exists()
    assert bridge_client.get_client().recovery_status()["status"] == "rejected"


@pytest.mark.parametrize("switch_after_callback", [False, True])
def test_piano_roll_partial_and_target_change_block_replay(native_piano_roll, monkeypatch, switch_after_callback):
    from fl_studio_mcp import bridge_client, fl_windows

    native, script = native_piano_roll
    client = bridge_client.get_client()
    original_call = client.call
    switched = False

    def call(action, **params):
        result = original_call(action, **params)
        if switched and action == "project.metadata":
            result["selected_pattern"] = 2
        return result

    def trigger(*_, publish, **kwargs):
        nonlocal switched
        publish()
        script["apply"]()
        switched = switch_after_callback
        return {"ok": True}

    monkeypatch.setattr(client, "call", call)
    monkeypatch.setattr(fl_windows, "run_piano_roll_script", trigger)
    # Distinct operations, not the now-transactional clear+add pair.
    actions = [{"action": "transpose", "semitones": 1},
               {"action": "add_notes", "notes": [{"midi": 61}]}]
    native.score.fail_pitch = None if switch_after_callback else 61
    result = file_bridge.stage_and_run(actions, channel=0, pattern=1)
    expected = "unknown" if switch_after_callback else "partial"
    assert not result["ok"] and result["status"] == expected
    assert client.recovery_status()["status"] == expected
    assert not file_bridge.stage_and_run([{"action": "clear"}], channel=0, pattern=1)["ok"]


def test_unbound_manual_script_request_cannot_clear_a_score(native_piano_roll):
    import time

    native, script = native_piano_roll
    file_bridge.REQUEST_FILE.write_text(json.dumps({
        "request_id": "unbound", "expires_at": time.time() + 3,
        "actions": [{"action": "clear"}],
    }))
    script["apply"]()
    assert [n.number for n in native.score.notes] == [55]
    assert file_bridge.read_state()["completed_actions"] == 0


def test_piano_roll_reservation_blocks_another_clients_midi_mutation(tmp_path, monkeypatch):
    from fl_studio_mcp.bridge_client import BridgeClient, RPCError

    identity = {"controller": "100:controller", "project": 5}
    first = BridgeClient(bridge_dir=tmp_path)
    second = BridgeClient(bridge_dir=tmp_path)
    heartbeat = {"identity": identity, "project_state": "ready", "last_id": 0}
    monkeypatch.setattr(first, "_require_heartbeat", lambda *_: heartbeat)
    record = first.reserve_piano_roll(identity, {"channel": 0, "pattern": 1})
    assert second.recovery_status()["status"] == "pending"
    with pytest.raises(RPCError, match="Unresolved mutation request"):
        second.call("transport.setTempo", bpm=125)
    assert second.recovery_status() == record and not first.command_file.exists()
    first.finish_piano_roll(record, "unknown")
    assert second.recovery_status()["status"] == "unknown"


def test_dead_piano_roll_client_keeps_receipt_and_requires_explicit_recovery(tmp_path, monkeypatch):
    import subprocess

    from fl_studio_mcp.bridge_client import BridgeClient, RPCError

    monkeypatch.setattr(file_bridge, "PR_DIR", tmp_path, raising=False)
    identity = {"controller": "100:controller", "project": 5}
    heartbeat = {"identity": identity, "project_state": "ready", "last_id": 0}
    program = """
import json, os, sys
from pathlib import Path
from fl_studio_mcp.bridge_client import BridgeClient
root = Path(sys.argv[1])
beat = json.loads(sys.argv[2])
client = BridgeClient(bridge_dir=root)
client._require_heartbeat = lambda *_: beat
record = client.reserve_piano_roll(beat['identity'], {'channel': 0, 'pattern': 1})
(root / 'fLMCP_request.json').write_text(json.dumps(record))
os._exit(23)
"""
    result = subprocess.run([sys.executable, "-c", program, str(tmp_path), json.dumps(heartbeat)], timeout=10)
    assert result.returncode == 23
    client = BridgeClient(bridge_dir=tmp_path)
    request_id = client.recovery_status()["request_id"]
    assert client.recovery_status()["status"] == "pending"
    monkeypatch.setattr(client, "_require_heartbeat", lambda *_: heartbeat)
    transport = {"is_playing": True, "is_recording": False}
    monkeypatch.setattr(client, "_wait_for_response", lambda *_: {"ok": True, "result": transport})
    # Piano Roll receipts now attempt automatic verification: the idle-transport
    # fence refuses first and the stale lease is neutralized for the readback.
    with pytest.raises(RPCError, match="Fresh native readback"):
        client.acknowledge_recovery(request_id)
    assert file_bridge._read_json(file_bridge.REQUEST_FILE) == []
    with pytest.raises(RPCError, match="Fresh native readback"):
        client.acknowledge_recovery(request_id, operator_disposition="operator_acknowledged")
    assert client.recovery_status()["status"] == "pending"
    transport["is_playing"] = False
    # A record with no verification data still fails closed after the probe.
    with pytest.raises(RPCError, match="No automatic readback"):
        client.acknowledge_recovery(request_id)
    record = client.acknowledge_recovery(request_id, operator_disposition="operator_acknowledged")
    assert record["status"] == "operator_acknowledged"
    assert file_bridge._read_json(file_bridge.REQUEST_FILE) == []


@pytest.mark.parametrize("after_dispatch", [False, True])
def test_piano_roll_selection_mismatch_is_not_success(native_piano_roll, monkeypatch, after_dispatch):
    import os
    from fl_studio_mcp import bridge_client, fl_windows

    native, script = native_piano_roll
    identity = {"controller": f"{os.getpid()}:test", "project": 0}
    selected = {"selected_channel": 0 if after_dispatch else 1, "selected_pattern": 1}
    class Client:
        def call(self, action):
            return ({"identity": identity, "pid": os.getpid(), "project_state": "ready"}
                    if action == "meta.ping" else dict(selected))

    monkeypatch.setattr(bridge_client, "current_workflow_identity", lambda: identity)
    monkeypatch.setattr(bridge_client, "get_client", Client)
    monkeypatch.setattr(fl_windows, "supports_bound_piano_roll_trigger", lambda: True)
    monkeypatch.setattr(file_bridge, "open_piano_roll",
                        lambda *_: {"opened": True, "channel": 0, "pattern": 1})
    def trigger(*_, expected_pid, publish):
        assert expected_pid == os.getpid()
        publish()
        script["apply"]()
        selected["selected_pattern"] = 2
        return {"ok": True}
    dispatch = Mock(side_effect=trigger)
    monkeypatch.setattr(fl_windows, "run_piano_roll_script", dispatch)
    result = file_bridge.stage_and_run([{"action": "export_only"}], channel=0, pattern=1)
    assert not result["ok"]
    if after_dispatch:
        dispatch.assert_called_once()
        assert result["status"] == "unknown" and not result["target_selection_verified"]
    else:
        dispatch.assert_not_called()
        assert result["staged_actions"] == 0
    assert [n.number for n in native.score.notes] == [55]


@pytest.mark.parametrize("menu_ok", [False, True])
def test_targeted_read_binds_process_and_defers_queue_publication(native_piano_roll, monkeypatch, menu_ok):
    from fl_studio_mcp import bridge_client, fl_windows

    native, script = native_piano_roll
    monkeypatch.setattr(bridge_client, "current_workflow_identity", lambda: None)

    def trigger(*_, **kwargs):
        assert kwargs.get("expected_pid") == os.getpid()
        assert not file_bridge.REQUEST_FILE.exists()
        if not menu_ok:
            return {"ok": False, "reason": "target menu unavailable"}
        kwargs["publish"]()
        envelope = file_bridge._read_json(file_bridge.REQUEST_FILE)
        assert envelope["identity"] == {"controller": f"{os.getpid()}:test", "project": 0}
        assert envelope["actions"] == [{"action": "export_only"}]
        script["apply"]()
        return {"ok": True}

    monkeypatch.setattr(fl_windows, "run_piano_roll_script", trigger)
    result = file_bridge.stage_and_run([{"action": "export_only"}], channel=0, pattern=1)
    assert result["ok"] is menu_ok
    assert result["target_selection_verified"] is menu_ok
    if menu_ok:
        assert result["state"]["noteCount"] == 1
        assert file_bridge._read_json(file_bridge.REQUEST_FILE) == []
    else:
        assert result["staged_actions"] == 0 and result["status"] == "rejected"
        assert not file_bridge.REQUEST_FILE.exists()
    assert [n.number for n in native.score.notes] == [55]


@pytest.mark.parametrize("action", ["export_only", "clear"])
@pytest.mark.parametrize("change", ["channel", "pattern", "generation", "loading", "queue"])
def test_piano_roll_rechecks_target_and_queue_at_publication(native_piano_roll, monkeypatch, tmp_path, action, change):
    from fl_studio_mcp import fl_windows

    native, script = native_piano_roll
    client, heartbeat, selected = _score_controller(monkeypatch, tmp_path)
    original_queue = {"request_id": "other", "actions": [{"action": "export_only"}]}

    def trigger(*_, publish, **kwargs):
        if change == "channel":
            selected["selected_channel"] = 1
        elif change == "pattern":
            selected["selected_pattern"] = 2
        elif change == "generation":
            heartbeat["identity"] = {**heartbeat["identity"], "project": 1}
        elif change == "loading":
            heartbeat["project_state"] = "loading"
        else:
            file_bridge._write_json(file_bridge.REQUEST_FILE, original_queue)
        try:
            publish()
        except (ValueError, OSError):
            return {"ok": False, "reason": "Target or queue changed before publication"}
        script["apply"]()
        return {"ok": True}

    monkeypatch.setattr(fl_windows, "run_piano_roll_script", trigger)
    result = file_bridge.stage_and_run([{"action": action}], channel=0, pattern=1)
    assert not result["ok"] and result["status"] == "rejected"
    assert result["staged_actions"] == 0
    assert [n.number for n in native.score.notes] == [55]
    if change == "queue":
        assert file_bridge._read_json(file_bridge.REQUEST_FILE) == original_queue
    else:
        assert not file_bridge.REQUEST_FILE.exists()
    if action == "clear":
        assert client.recovery_status()["status"] == "rejected"


@pytest.mark.parametrize("action", ["export_only", "clear"])
@pytest.mark.parametrize("change", ["loading", "pid", "coerced_selection"])
def test_piano_roll_invalid_post_callback_binding_is_unknown(native_piano_roll, monkeypatch, tmp_path, action, change):
    from fl_studio_mcp import fl_windows

    _, script = native_piano_roll
    client, heartbeat, selected = _score_controller(monkeypatch, tmp_path)

    def trigger(*_, publish, **kwargs):
        publish()
        script["apply"]()
        if change == "loading":
            heartbeat["project_state"] = "loading"
        elif change == "pid":
            heartbeat["pid"] = os.getpid() + 1
        else:
            selected["selected_channel"] = False
        return {"ok": True}

    monkeypatch.setattr(fl_windows, "run_piano_roll_script", trigger)
    result = file_bridge.stage_and_run([{"action": action}], channel=0, pattern=1)
    assert not result["ok"] and result["status"] == "unknown"
    assert not result["target_selection_verified"] and result["staged_actions"] == 1
    assert file_bridge._read_json(file_bridge.REQUEST_FILE) == []
    if action == "clear":
        assert client.recovery_status()["status"] == "unknown"


def test_piano_roll_discards_legacy_list_queue(native_piano_roll):
    _, script = native_piano_roll
    file_bridge.REQUEST_FILE.write_text(json.dumps([{"action": "add_notes", "notes": [{"midi": 70}]}]))
    script["apply"]()
    assert [note["midi"] for note in file_bridge.read_state()["notes"]] == [55]
    assert "request_id" not in file_bridge.read_state()
    assert json.loads(file_bridge.REQUEST_FILE.read_text()) == []


def test_legacy_time_division_uses_sixteenth_steps_for_all_bar_operations(native_piano_roll):
    native, script = native_piano_roll
    native.score.tsden = 3  # Four beats of three sixteenth-note steps occupy 288 ticks.
    native.score.setTimelineSelection = Mock()
    native.score.getTimelineSelection = Mock(return_value=(288, 576))
    dispatch = script["_dispatch"]
    dispatch({"action": "add_notes", "notes": [{"midi": 65, "time_bars": 1, "duration_bars": .5}]})
    added = native.score.notes[-1]
    assert (added.time, added.length) == (288, 144)
    dispatch({"action": "edit_notes", "filters": {"midi": 65}, "updates": {"time_delta_bars": .5}})
    assert added.time == 432
    assert dispatch({"action": "set_timeline_selection", "start_bars": 1, "end_bars": 2})[
        "timeline_selection"]["ok"]
    native.score.setTimelineSelection.assert_called_once_with(288, 576)
    script["_export_state"]()
    assert file_bridge.read_state()["quarters_per_bar"] == 3


def test_batch04_sorted_append_failure_preserves_original(native_piano_roll):
    native, script = native_piano_roll
    score = native.score
    original = score.notes[0]
    before = vars(original).copy()
    add = score.addNote

    def sorted_add(note):
        add(note)
        score.notes.sort(key=lambda n: n.time)

    score.addNote = sorted_add
    score.fail_pitch = 62
    with pytest.raises(RuntimeError, match="original notes preserved"):
        script["_import_notes"]({"notes": [{"midi": 60, "time": 0}, {"midi": 62}]})
    assert score.notes == [original]
    assert vars(original) == before


@pytest.mark.parametrize("ppq", [96, 192, 480])
def test_batch04_exact_match_preserves_adjacent_notes(native_piano_roll, ppq):
    native, script = native_piano_roll
    native.score.PPQ = ppq
    native.score.notes.clear()
    script["_add_notes"]({"notes": [{"midi": 60, "time": t / ppq, "duration": 1 / ppq}
                                  for t in (1, 5)]})
    script["_delete_notes"]({"notes": [{"midi": 60, "time_ticks": 1}]})
    assert [(n.number, n.time) for n in native.score.notes] == [(60, 5)]


def test_batch04_invalid_replacement_timing_preserves_score(native_piano_roll):
    native, script = native_piano_roll
    original = native.score.notes[:]
    with pytest.raises(ValueError):
        script["_import_notes"]({"clear_first": True, "notes": [
            {"midi": 60, "time": 0}, {"midi": 61, "time_bars": 2147483647}]})
    assert native.score.notes == original


def test_batch04_receipt_rejects_zero_duration():
    receipt = {"request_id": "current", "noteCount": 1, "notes": [{
        "midi": 60, "time_quarters": 1, "duration_quarters": 0,
        "time_bars": .25, "duration_bars": 0,
    }], "errors": [], "action_count": 1, "completed_actions": 1, "ppq": 96, "applied_count": 0}
    assert not file_bridge._valid_receipt(receipt, "current", 1)


@pytest.mark.parametrize("ppq,tsnum,tsden", [(96, 4, 4), (192, 7, 2), (480, 3, 4)])
def test_batch04_overlap_and_explicit_ambiguity(native_piano_roll, ppq, tsnum, tsden):
    native, script = native_piano_roll
    score = native.score
    score.PPQ, score.tsnum, score.tsden = ppq, tsnum, tsden
    score.notes.clear()
    script["_add_notes"]({"notes": [
        {"midi": 60, "time": 1 / ppq, "duration": 2 / ppq, "color": 3},
        {"midi": 60, "time": 1 / ppq, "duration": 4 / ppq, "color": 4},
        {"midi": 60, "time": 5 / ppq, "duration": 1 / ppq, "color": 4},
    ]})
    before = [vars(n).copy() for n in score.notes]
    target = {"midi": 60, "time_ticks": 1}
    with pytest.raises(ValueError, match="Ambiguous"):
        script["_delete_notes"]({"notes": [target]})
    with pytest.raises(ValueError, match="Ambiguous"):
        script["_edit_notes"]({"filters": {"matches": [target]}, "updates": {"color": 2}})
    assert [vars(n) for n in score.notes] == before
    assert script["_edit_notes"]({"filters": {"matches": [{**target, "duration_ticks": 4}]},
                                  "updates": {"color": 2}}) == 1
    assert [n.color for n in score.notes] == [3, 2, 4]
    assert script["_delete_notes"]({"notes": [{**target, "allow_multiple": True}]}) == 2
    assert [(n.time, n.length) for n in score.notes] == [(5, 1)]


def test_batch04_transform_readback_failure_not_success(native_piano_roll):
    native, script = native_piano_roll
    # Simulate an accepted native assignment that silently fails.
    original = native.score.notes[0]

    class IgnorePitch(type(original)):
        @property
        def number(self):
            return 55

        @number.setter
        def number(self, value):
            pass

        def clone(self):
            return copy.copy(original)

    native.score.notes[0] = IgnorePitch()
    native.score.notes[0].__dict__.update(vars(original))
    with pytest.raises(RuntimeError, match="readback mismatch"):
        script["_transpose"]({"semitones": 12})


def test_batch04_subtick_and_end_overflow_fail_before_replace(native_piano_roll):
    native, script = native_piano_roll
    score = native.score
    original = score.notes[:]
    for note in ({"midi": 60, "time": 0, "duration": .1 / score.PPQ},
                 {"midi": 60, "time": (2**31 - 1) / score.PPQ, "duration": 1 / score.PPQ}):
        with pytest.raises(ValueError):
            script["_import_notes"]({"notes": [note], "clear_first": True})
        assert score.notes == original


def test_batch04_generated_replacement_preflights_before_clear(native_piano_roll, monkeypatch):
    from fl_studio_mcp import fl_windows
    native, script = native_piano_roll
    before = [vars(n).copy() for n in native.score.notes]

    def trigger(*_, publish, **kwargs):
        publish()
        script["apply"]()
        return {"ok": True}

    monkeypatch.setattr(fl_windows, "run_piano_roll_script", trigger)
    result = file_bridge.stage_and_run([{"action": "clear"}, {"action": "add_notes", "notes": [
        {"midi": 60, "time": 0}, {"midi": 62, "time_bars": 2147483647}]}],
        channel=0, pattern=1)
    assert not result["ok"]
    assert result["state"]["errors"][0]["action"] == "import_notes"
    assert [vars(n) for n in native.score.notes] == before
    assert json.loads(file_bridge.REQUEST_FILE.read_text()) == []


def test_batch04_legacy_score_mutation_protocol_is_rejected(native_piano_roll):
    import time
    native, script = native_piano_roll
    original = list(native.score.notes)
    file_bridge.REQUEST_FILE.write_text(json.dumps({
        "request_id": "legacy-contract", "expires_at": time.time() + 3,
        "identity": {"controller": f"{os.getpid()}:test", "project": 0},
        "mutation_protocol": 1, "target": {"channel": 0, "pattern": 1},
        "actions": [{"action": "clear"}],
    }))
    script["apply"]()
    assert native.score.notes == original
    receipt = file_bridge.read_state()
    assert receipt["completed_actions"] == 0 and receipt["rejected_before_execution"] is True


@pytest.mark.parametrize("actions,ambiguous", [
    ([{"action": "delete_notes", "notes": [{"midi": 55, "time_ticks": 96}]}], True),
    ([{"action": "edit_notes", "filters": {"matches": [{"midi": 55, "time_ticks": 96}]},
       "updates": {"color": 1}}], True),
    ([{"action": "import_notes", "clear_first": True,
       "notes": [{"midi": 60}, {"midi": 62, "time_bars": 2147483647}]}], False),
    ([{"action": "quantize", "grid_bars": 0.00001}], False),
])
def test_batch04_explicit_score_preflight_is_rejected_without_mutation(native_piano_roll, monkeypatch, actions, ambiguous):
    from fl_studio_mcp import bridge_client, fl_windows

    native, script = native_piano_roll
    if ambiguous:
        native.score.notes.append(native.score.notes[0].clone())
    before = [vars(n).copy() for n in native.score.notes]

    def trigger(*_, publish, **kwargs):
        publish()
        script["apply"]()
        return {"ok": True}

    monkeypatch.setattr(fl_windows, "run_piano_roll_script", trigger)
    result = file_bridge.stage_and_run(actions, channel=0, pattern=1)
    assert not result["ok"] and result["status"] == "rejected"
    assert result["state"]["rejected_before_execution"] is True
    assert result["state"]["completed_actions"] == result["state"]["applied_count"] == 0
    assert [vars(n) for n in native.score.notes] == before
    assert bridge_client.get_client().recovery_status()["status"] == "rejected"
    assert json.loads(file_bridge.REQUEST_FILE.read_text()) == []


def test_batch04_post_dispatch_value_error_is_not_preflight_rejection(native_piano_roll, monkeypatch):
    from fl_studio_mcp import bridge_client, fl_windows

    native, script = native_piano_roll
    delete = native.score.deleteNote

    def failing_delete(index):
        delete(index)
        raise ValueError("native setter failed after mutation")

    native.score.deleteNote = failing_delete

    def trigger(*_, publish, **kwargs):
        publish()
        script["apply"]()
        return {"ok": True}

    monkeypatch.setattr(fl_windows, "run_piano_roll_script", trigger)
    result = file_bridge.stage_and_run([{"action": "clear"}], channel=0, pattern=1)
    assert not result["ok"] and result["status"] == "unknown"
    assert not result["state"].get("rejected_before_execution", False)
    assert native.score.noteCount == 0
    assert bridge_client.get_client().recovery_status()["status"] == "unknown"


@pytest.mark.parametrize("changes", [
    {"rejected_before_execution": 1},
    {"applied_count": 1},
    {"completed_actions": 1, "action_count": 2, "errors": [{"index": 1, "action": "clear", "error": "failure"}]},
    {"completed_actions": 1, "errors": []},
])
def test_batch04_receipt_rejects_contradictory_preflight_flag(changes):
    receipt = {"request_id": "current", "noteCount": 0, "notes": [], "ppq": 96,
               "action_count": 1, "completed_actions": 0, "applied_count": 0,
               "errors": [{"index": 0, "action": "clear", "error": "invalid target"}],
               "rejected_before_execution": True}
    assert file_bridge._valid_receipt(receipt, "current", 1)
    receipt.update(changes)
    assert not file_bridge._valid_receipt(receipt, "current")


def test_batch04_later_preflight_error_is_partial(native_piano_roll, monkeypatch):
    from fl_studio_mcp import bridge_client, fl_windows

    native, script = native_piano_roll
    def trigger(*_, publish, **kwargs):
        publish()
        script["apply"]()
        return {"ok": True}

    monkeypatch.setattr(fl_windows, "run_piano_roll_script", trigger)
    result = file_bridge.stage_and_run([
        {"action": "clear"},
        {"action": "quantize", "grid_bars": 0.00001},
    ], channel=0, pattern=1)
    assert not result["ok"]
    assert result["state"]["completed_actions"] == 1
    assert not result["state"].get("rejected_before_execution", False)
    assert native.score.noteCount == 0
    assert bridge_client.get_client().recovery_status()["status"] == "partial"


def test_explicit_piano_roll_target_refuses_legacy_window_open(monkeypatch):
    from fl_studio_mcp import bridge_client
    client = Mock()
    client.call.return_value = {"ok": True, "channel": 1}
    monkeypatch.setattr(bridge_client, "get_client", lambda: client)
    result = file_bridge.open_piano_roll(channel=1, pattern=2)
    assert not result["opened"]
    assert "target" in result["reason"].lower()


def test_explicit_piano_roll_target_restores_visibility_after_toggle(monkeypatch):
    from fl_studio_mcp import bridge_client, fl_windows
    client = Mock()
    client.call.side_effect = [
        {"ok": True, "channel": 1, "target_method": "event_editor"},
        {"identity": {"controller": "123:fixture", "project": 0}, "pid": 123},
        {"shown": "piano_roll"},
    ]
    monkeypatch.setattr(bridge_client, "get_client", lambda: client)
    monkeypatch.setattr(fl_windows, "supports_bound_piano_roll_trigger", lambda: True)
    monkeypatch.setattr(fl_windows, "bound_piano_roll_visible", Mock(side_effect=[False, True]), raising=False)
    result = file_bridge.open_piano_roll(channel=1, pattern=2)
    assert result["opened"]
    assert client.call.call_args_list[-1].args == ("ui.showWindow",)
    assert client.call.call_args_list[-1].kwargs == {"name": "piano_roll"}


def test_explicit_piano_roll_target_refuses_invisible_window(monkeypatch):
    from fl_studio_mcp import bridge_client, fl_windows
    client = Mock()
    client.call.side_effect = [
        {"ok": True, "channel": 1, "target_method": "event_editor"},
        {"identity": {"controller": "123:fixture", "project": 0}, "pid": 123},
        {"shown": "piano_roll"},
    ]
    monkeypatch.setattr(bridge_client, "get_client", lambda: client)
    monkeypatch.setattr(fl_windows, "supports_bound_piano_roll_trigger", lambda: True)
    monkeypatch.setattr(fl_windows, "bound_piano_roll_visible", lambda *_: False, raising=False)
    result = file_bridge.open_piano_roll(channel=1, pattern=2)
    assert not result["opened"]


_PROBES = {"transport.status": {"is_playing": False, "is_recording": False},
           "project.metadata": {"selected_channel": 0, "selected_pattern": 1}}


def _idle_probes(monkeypatch, client):
    monkeypatch.setattr(client, "_wait_for_response",
                        lambda action, *_: {"ok": True, "result": dict(_PROBES[action])})


def test_lost_piano_roll_callback_resolves_not_applied_and_redispatches(
        native_piano_roll, monkeypatch):
    """Fail-to-pass for the recorded P3: a lost Piano Roll callback used to
    deadlock every mutation until an FL restart plus abandonment. Automatic
    readback now proves the edit never applied ("not_applied") and the same
    mutation re-dispatches in the same generation."""
    from fl_studio_mcp import fl_windows
    from fl_studio_mcp.bridge_client import get_client

    native, script = native_piano_roll
    client = get_client()
    deliver = False

    def trigger(*_, publish=None, **kwargs):
        if publish is None:
            # Untargeted export run: lease published inline, script consumes it.
            script["apply"]()
            return {"ok": True}
        publish()
        if deliver:
            script["apply"]()
        return {"ok": True}  # bound run with deliver=False: callback lost

    monkeypatch.setattr(fl_windows, "run_piano_roll_script", trigger)
    _idle_probes(monkeypatch, client)
    actions = [{"action": "add_notes",
                "notes": [{"midi": 60, "time_bars": 0.0, "duration_bars": 0.25}]}]
    lost = file_bridge.stage_and_run(actions, channel=0, pattern=1, wait_sec=0.05)
    assert not lost["ok"] and lost["status"] == "unknown"
    receipt = client.recovery_status()
    assert receipt["status"] == "unknown" and receipt["kind"] == "add_notes"
    assert receipt["pre_state"]["note_count"] == 1
    resolved = client.acknowledge_recovery(lost["request_id"])
    assert resolved["status"] == "not_applied"
    receipt = client.recovery_status()
    assert receipt["readback_source"] == "piano_roll_export"
    assert receipt["readback_state_digest"] == receipt["pre_state"]["digest"]
    assert receipt["readback_note_count"] == 1
    deliver = True
    again = file_bridge.stage_and_run(actions, channel=0, pattern=1, wait_sec=3.0)
    assert again["ok"] and again["status"] == "completed"
    assert client.recovery_status()["status"] == "acknowledged"
    assert int(again["request_id"]) > int(lost["request_id"])
    assert [n.number for n in native.score.notes] == [55, 60]


def test_late_piano_roll_callback_receipt_reconciles(native_piano_roll, monkeypatch):
    """The mutation actually landed after the client stopped waiting: the late
    native receipt reconciles the unknown without an operator."""
    from fl_studio_mcp import fl_windows
    from fl_studio_mcp.bridge_client import get_client

    native, script = native_piano_roll
    client = get_client()

    def trigger(*_, publish=None, **kwargs):
        if publish is None:
            script["apply"]()
            return {"ok": True}
        publish()
        script["apply"]()  # the script runs, but after the client gave up
        return {"ok": True}

    monkeypatch.setattr(fl_windows, "run_piano_roll_script", trigger)
    monkeypatch.setattr(file_bridge, "wait_for_state", lambda *a, **k: None)
    _idle_probes(monkeypatch, client)
    result = file_bridge.stage_and_run(
        [{"action": "add_notes", "notes": [{"midi": 60, "time_bars": 0.0, "duration_bars": 0.25}]}],
        channel=0, pattern=1, wait_sec=0.05)
    assert result["status"] == "unknown"
    resolved = client.acknowledge_recovery(result["request_id"])
    assert resolved["status"] == "reconciled"
    assert resolved["readback_source"] == "piano_roll_state"
    assert resolved["readback_note_count"] == 2
    assert [n.number for n in native.score.notes] == [55, 60]


def test_piano_roll_clear_receipt_reconciles_without_pre_state(native_piano_roll, monkeypatch):
    """A lost clear resolves from an empty readback alone: the intended
    postcondition provably holds even though no pre-state was captured."""
    from fl_studio_mcp import fl_windows
    from fl_studio_mcp.bridge_client import get_client

    native, script = native_piano_roll
    client = get_client()
    identity = client._require_heartbeat("t", 0)["identity"]
    record = client.reserve_piano_roll(identity, {"channel": 0, "pattern": 1}, kind="clear")
    client.finish_piano_roll(record, "unknown")
    native.score.notes.clear()  # the clear landed before the callback was lost

    def trigger(*_, publish=None, **kwargs):
        if publish is None:  # the readback export round-trip
            script["apply"]()
        return {"ok": True}

    monkeypatch.setattr(fl_windows, "run_piano_roll_script", trigger)
    _idle_probes(monkeypatch, client)
    resolved = client.acknowledge_recovery(record["request_id"])
    assert resolved["status"] == "reconciled"
    assert resolved["readback_source"] == "piano_roll_export"
    assert resolved["readback_note_count"] == 0


def test_read_json_refuses_oversized_files(monkeypatch, tmp_path):
    """A bridge file beyond the state cap is treated as absent, never parsed
    (wait_for_state polls the state file every <=50 ms inside bounded waits)."""
    monkeypatch.setattr(file_bridge, "_MAX_STATE_BYTES", 64)
    small = tmp_path / "small.json"
    small.write_text('{"ok": true}', encoding="utf-8")
    assert file_bridge._read_json(small) == {"ok": True}
    big = tmp_path / "big.json"
    big.write_text('{"ok": "' + "x" * 200 + '"}', encoding="utf-8")
    assert file_bridge._read_json(big) is None


def test_multi_action_reservation_never_reconciles_as_clear(native_piano_roll, monkeypatch):
    """Contract for the audit-hardened kind marker: an unmerged multi-action
    stage (a clear-first pair whose second action is not add_notes bypasses
    the import_notes merge) whose pre-state capture failed must not inherit
    the first action's kind — an empty readback would otherwise reconcile it
    as a successful clear while the second action was never proven applied.
    The "multi" marker forces the pinned operator-gated refusal."""
    import pytest
    from fl_studio_mcp import fl_windows
    from fl_studio_mcp.bridge_client import RPCError, get_client

    native, script = native_piano_roll
    client = get_client()
    deliver = False
    real_export = file_bridge.export_piano_roll_state
    export_calls = {"n": 0}

    def flaky_export(*args, **kwargs):
        # First call is the staging pre-capture: it fails (no digest captured).
        export_calls["n"] += 1
        if export_calls["n"] == 1:
            return None
        return real_export(*args, **kwargs)

    def trigger(*_, publish=None, **kwargs):
        if publish is None:
            script["apply"]()
            return {"ok": True}
        publish()
        if deliver:
            script["apply"]()
        return {"ok": True}

    monkeypatch.setattr(file_bridge, "export_piano_roll_state", flaky_export)
    monkeypatch.setattr(fl_windows, "run_piano_roll_script", trigger)
    _idle_probes(monkeypatch, client)
    lost = file_bridge.stage_and_run(
        [{"action": "clear"}, {"action": "transpose", "semitones": 2}],
        channel=0, pattern=1, wait_sec=0.05)
    assert lost["status"] == "unknown"
    receipt = client.recovery_status()
    assert receipt["kind"] == "multi"
    assert "pre_state" not in receipt
    native.score.notes.clear()  # only the clear landed before the callback was lost
    with pytest.raises(RPCError, match="No automatic readback for this request"):
        client.acknowledge_recovery(lost["request_id"])
    assert client.recovery_status()["status"] == "unknown"
    record = client.acknowledge_recovery(lost["request_id"],
                                         operator_disposition="operator_acknowledged")
    assert record["status"] == "operator_acknowledged"


_MIDI_NOTE = {"midi": 60, "time_quarters": 1.0, "duration_quarters": 0.25, "velocity": 0.8}


def _digest_export(notes, ppq=96):
    return {"ppq": ppq, "noteCount": len(notes), "notes": notes}


@pytest.mark.parametrize("state", [
    {},  # missing noteCount entirely
    {"noteCount": "1", "notes": []},
    {"noteCount": 1, "notes": []},  # count disagrees with the notes list
    {"noteCount": 0, "notes": [dict(_MIDI_NOTE)]},
    {"noteCount": 0, "notes": [], "ppq": 0},
    {"noteCount": 0, "notes": [], "ppq": -1},
    {"noteCount": 0, "notes": [], "ppq": 32768},
    {"noteCount": 0, "notes": [], "ppq": "96"},
    {"noteCount": 1, "notes": ["not-a-note"], "ppq": 96},
])
def test_piano_roll_state_digest_refuses_invalid_exports(state):
    """A malformed export must hash to None so it can never masquerade as a
    matching pre-state digest during receipt recovery."""
    assert file_bridge.piano_roll_state_digest(state) is None


@pytest.mark.parametrize("time_quarters", [10**500, float("inf"), float("nan"), -1])
def test_piano_roll_state_digest_refuses_out_of_range_note_times(time_quarters):
    assert file_bridge.piano_roll_state_digest(
        _digest_export([{**_MIDI_NOTE, "time_quarters": time_quarters}])) is None


@pytest.mark.parametrize(("ppq", "duration_quarters"), [(96, 0.007), (97, 1 / 3), (128, 1 / 3)])
def test_piano_roll_state_digest_refuses_non_integral_ticks(ppq, duration_quarters):
    # 1/3 of a beat is only integral at the PPQs FL actually uses; at any other
    # resolution the tick reconstruction must refuse instead of rounding.
    note = {**_MIDI_NOTE, "time_quarters": 0, "duration_quarters": duration_quarters}
    assert file_bridge.piano_roll_state_digest(_digest_export([note], ppq=ppq)) is None


@pytest.mark.parametrize("state", [
    _digest_export([{**_MIDI_NOTE, "duration_quarters": 0}]),  # zero-length note
    _digest_export([{**_MIDI_NOTE, "time_quarters": (2**31 - 1) / 96, "duration_quarters": 1 / 96}]),
])
def test_piano_roll_state_digest_refuses_unrepresentable_note_spans(state):
    assert file_bridge.piano_roll_state_digest(state) is None


@pytest.mark.parametrize("midi", [-1, 128, "60", True])
def test_piano_roll_state_digest_refuses_invalid_midi(midi):
    assert file_bridge.piano_roll_state_digest(
        _digest_export([{**_MIDI_NOTE, "midi": midi}])) is None


def test_piano_roll_state_digest_refuses_nonfinite_note_fields():
    # json.dumps(allow_nan=False) inside the row encoder must turn a NaN note
    # field into a None digest, not a crash or a lossy hash.
    note = {**_MIDI_NOTE, "velocity": float("nan")}
    assert file_bridge.piano_roll_state_digest(_digest_export([note])) is None


def test_piano_roll_state_digest_is_canonical_across_order_and_selection():
    """The digest sorts rows and drops the editor-only ``selected`` flag: the
    same score must hash identically however the script enumerated it."""
    note_a = dict(_MIDI_NOTE)
    note_b = {"midi": 62, "time_quarters": 1.0, "duration_quarters": 0.5,
              "velocity": 0.5, "pan": -0.25, "color": 3}
    digest = file_bridge.piano_roll_state_digest
    assert digest(_digest_export([note_a, note_b])) == digest(_digest_export([note_b, note_a]))
    assert digest(_digest_export([{**note_a, "selected": True}, note_b])) == \
        digest(_digest_export([note_a, note_b]))


def test_piano_roll_state_digest_distinguishes_note_content():
    note_a = dict(_MIDI_NOTE)
    note_b = {"midi": 62, "time_quarters": 1.0, "duration_quarters": 0.5, "velocity": 0.5}
    digest = file_bridge.piano_roll_state_digest
    assert digest(_digest_export([{**note_a, "velocity": 0.9}, note_b])) != \
        digest(_digest_export([note_a, note_b]))


def test_piano_roll_state_digest_of_an_empty_score_is_stable():
    """An empty score is a valid pre-state (clear reservations depend on it):
    its digest must be a stable value, never None."""
    digest = file_bridge.piano_roll_state_digest
    empty = digest(_digest_export([]))
    assert empty == digest({"ppq": 96, "noteCount": 0, "notes": []})
    assert isinstance(empty, str) and len(empty) == 64


def test_late_receipt_with_a_foreign_target_is_not_reconciled_from_the_state_file(
        native_piano_roll, monkeypatch):
    """Step 1 of receipt verification trusts a late receipt only when its
    recorded target matches the reservation: a fully valid receipt claiming a
    different pattern must fall through to the export readback and resolve
    there ("not_applied"), never as a reconciled piano_roll_state readback."""
    from fl_studio_mcp import fl_windows
    from fl_studio_mcp.bridge_client import get_client

    native, script = native_piano_roll
    client = get_client()

    def trigger(*_, publish=None, **kwargs):
        if publish is None:
            script["apply"]()
            return {"ok": True}
        publish()
        return {"ok": True}  # bound run: callback lost

    monkeypatch.setattr(fl_windows, "run_piano_roll_script", trigger)
    _idle_probes(monkeypatch, client)
    lost = file_bridge.stage_and_run(
        [{"action": "add_notes", "notes": [{"midi": 60, "time_bars": 0.0, "duration_bars": 0.25}]}],
        channel=0, pattern=1, wait_sec=0.05)
    assert lost["status"] == "unknown"
    record = client.recovery_status()
    receipt = {"request_id": lost["request_id"], "target": {"channel": 0, "pattern": 2},
               "identity": record["identity"], "pid": os.getpid(),
               "noteCount": 2, "notes": [
                   {"midi": 55, "time_quarters": 1.0, "duration_quarters": 0.25,
                    "time_bars": 0.25, "duration_bars": 0.0625},
                   {"midi": 60, "time_quarters": 0.0, "duration_quarters": 0.25,
                    "time_bars": 0.0, "duration_bars": 0.0625}],
               "errors": [], "action_count": 1, "completed_actions": 1, "applied_count": 1,
               "ppq": 96, "quarters_per_bar": 4}
    assert file_bridge._valid_receipt(receipt, lost["request_id"])
    file_bridge.STATE_FILE.write_text(json.dumps(receipt), encoding="utf-8")
    resolved = client.acknowledge_recovery(lost["request_id"])
    assert resolved["status"] == "not_applied"
    assert resolved["readback_source"] == "piano_roll_export"
    assert resolved["readback_state_digest"] == resolved["pre_state"]["digest"]
    assert resolved["readback_note_count"] == 1
    assert [n.number for n in native.score.notes] == [55]


@pytest.mark.parametrize(("changes", "expected"), [
    ({"action_count": 2, "completed_actions": 1, "applied_count": 1,
      "errors": [{"index": 1, "action": "transpose", "error": "second action failed"}]}, "partial"),
    ({"rejected_before_execution": True, "action_count": 2, "completed_actions": 0,
      "applied_count": 0,
      "errors": [{"index": 0, "action": "clear", "error": "refused before mutating"}]}, "rejected"),
])
def test_late_receipt_partial_and_rejected_dispositions(
        native_piano_roll, monkeypatch, changes, expected):
    """A late receipt with per-action errors still resolves automatically:
    completed < total reads as "partial" and a pre-execution refusal as
    "rejected", both straight from the receipt - no export round-trip may run."""
    from fl_studio_mcp import fl_windows
    from fl_studio_mcp.bridge_client import get_client

    native, script = native_piano_roll
    client = get_client()

    def trigger(*_, publish=None, **kwargs):
        if publish is None:
            script["apply"]()
            return {"ok": True}
        publish()
        return {"ok": True}  # bound run: callback lost

    monkeypatch.setattr(fl_windows, "run_piano_roll_script", trigger)
    _idle_probes(monkeypatch, client)
    lost = file_bridge.stage_and_run(
        [{"action": "add_notes", "notes": [{"midi": 60, "time_bars": 0.0, "duration_bars": 0.25}]}],
        channel=0, pattern=1, wait_sec=0.05)
    assert lost["status"] == "unknown"
    record = client.recovery_status()
    receipt = {"request_id": lost["request_id"], "target": record["target"],
               "identity": record["identity"], "pid": os.getpid(),
               "noteCount": 2, "notes": [
                   {"midi": 55, "time_quarters": 1.0, "duration_quarters": 0.25,
                    "time_bars": 0.25, "duration_bars": 0.0625},
                   {"midi": 60, "time_quarters": 0.0, "duration_quarters": 0.25,
                    "time_bars": 0.0, "duration_bars": 0.0625}],
               "errors": [], "action_count": 1, "completed_actions": 1, "applied_count": 1,
               "ppq": 96, "quarters_per_bar": 4}
    receipt.update(changes)
    assert file_bridge._valid_receipt(receipt, lost["request_id"])
    monkeypatch.setattr(file_bridge, "export_piano_roll_state",
                        lambda *a, **k: (_ for _ in ()).throw(
                            AssertionError("a valid late receipt resolves without an export")))
    file_bridge.STATE_FILE.write_text(json.dumps(receipt), encoding="utf-8")
    resolved = client.acknowledge_recovery(lost["request_id"])
    assert resolved["status"] == expected
    assert resolved["readback_source"] == "piano_roll_state"
    assert resolved["readback_note_count"] == 2


def test_selection_mismatch_during_recovery_stays_unknown(native_piano_roll, monkeypatch):
    """A Piano Roll target that moved since the reservation cannot be verified
    from readback: the probe refuses with a specific reason and the receipt
    stays operator-gated ("unknown")."""
    from fl_studio_mcp import fl_windows
    from fl_studio_mcp.bridge_client import RPCError, get_client

    native, script = native_piano_roll
    client = get_client()

    def trigger(*_, publish=None, **kwargs):
        if publish is None:
            script["apply"]()
            return {"ok": True}
        publish()
        return {"ok": True}  # bound run: callback lost

    monkeypatch.setattr(fl_windows, "run_piano_roll_script", trigger)

    def moved_selection(action, *_args):
        result = dict(_PROBES[action])
        if action == "project.metadata":
            result["selected_pattern"] = 2  # the user clicked another pattern
        return {"ok": True, "result": result}

    monkeypatch.setattr(client, "_wait_for_response", moved_selection)
    lost = file_bridge.stage_and_run(
        [{"action": "add_notes", "notes": [{"midi": 60, "time_bars": 0.0, "duration_bars": 0.25}]}],
        channel=0, pattern=1, wait_sec=0.05)
    assert lost["status"] == "unknown"
    with pytest.raises(RPCError, match="Selection no longer matches"):
        client.acknowledge_recovery(lost["request_id"])
    assert client.recovery_status()["status"] == "unknown"


def test_clear_recovery_refuses_when_the_readback_export_fails(native_piano_roll, monkeypatch):
    """The no-pre-state clear carve-out needs an actual export: when the
    unbound export round-trip fails, the clear stays unknown instead of being
    guessed from a missing readback."""
    from fl_studio_mcp import fl_windows
    from fl_studio_mcp.bridge_client import RPCError, get_client

    native, script = native_piano_roll
    client = get_client()
    identity = client._require_heartbeat("t", 0)["identity"]
    record = client.reserve_piano_roll(identity, {"channel": 0, "pattern": 1}, kind="clear")
    client.finish_piano_roll(record, "unknown")
    native.score.notes.clear()  # the clear landed before the callback was lost

    def trigger(*_, publish=None, **kwargs):
        return {"ok": False, "reason": "export unavailable"}  # no state, nothing applied

    monkeypatch.setattr(fl_windows, "run_piano_roll_script", trigger)
    _idle_probes(monkeypatch, client)
    with pytest.raises(RPCError, match="Readback export failed"):
        client.acknowledge_recovery(record["request_id"])
    assert client.recovery_status()["status"] == "unknown"


def test_unstable_readback_refuses_the_not_applied_proof(native_piano_roll, monkeypatch):
    """A callback stalled mid-flight could land between the two recovery
    exports: if the score is not still untouched a beat later, the "never
    applied" proof is refused and the receipt stays operator-gated."""
    from fl_studio_mcp import fl_windows
    from fl_studio_mcp.bridge_client import RPCError, get_client

    native, script = native_piano_roll
    client = get_client()
    deliver = False
    real_export = file_bridge.export_piano_roll_state
    export_calls = {"n": 0}

    def shifting_export(*args, **kwargs):
        export_calls["n"] += 1
        state = real_export(*args, **kwargs)
        if export_calls["n"] == 3:
            state = copy.deepcopy(state)
            state["notes"][0]["velocity"] = 0.9  # the stalled callback just landed
        return state

    def trigger(*_, publish=None, **kwargs):
        if publish is None:
            script["apply"]()
            return {"ok": True}
        publish()
        if deliver:
            script["apply"]()
        return {"ok": True}

    monkeypatch.setattr(file_bridge, "export_piano_roll_state", shifting_export)
    monkeypatch.setattr(fl_windows, "run_piano_roll_script", trigger)
    _idle_probes(monkeypatch, client)
    lost = file_bridge.stage_and_run(
        [{"action": "add_notes", "notes": [{"midi": 60, "time_bars": 0.0, "duration_bars": 0.25}]}],
        channel=0, pattern=1, wait_sec=0.05)
    assert lost["status"] == "unknown"
    with pytest.raises(RPCError, match="not stable"):
        client.acknowledge_recovery(lost["request_id"])
    assert client.recovery_status()["status"] == "unknown"
    assert export_calls["n"] == 3  # staging pre-capture, recovery readback, stability re-export


def test_redispatch_leaves_no_pending_queue_residue(native_piano_roll, monkeypatch):
    """Queue lifecycle across a lost-callback recovery: the neutralized lease
    and the consumed redispatch must never leave a pending request queued in
    the Piano Roll folder."""
    from fl_studio_mcp import fl_windows
    from fl_studio_mcp.bridge_client import get_client

    native, script = native_piano_roll
    client = get_client()
    deliver = False

    def trigger(*_, publish=None, **kwargs):
        if publish is None:
            script["apply"]()
            return {"ok": True}
        publish()
        if deliver:
            script["apply"]()
        return {"ok": True}

    monkeypatch.setattr(fl_windows, "run_piano_roll_script", trigger)
    _idle_probes(monkeypatch, client)
    actions = [{"action": "add_notes",
                "notes": [{"midi": 60, "time_bars": 0.0, "duration_bars": 0.25}]}]
    lost = file_bridge.stage_and_run(actions, channel=0, pattern=1, wait_sec=0.05)
    assert not lost["ok"] and lost["status"] == "unknown"
    assert file_bridge._read_json(file_bridge.REQUEST_FILE) == []
    assert client.acknowledge_recovery(lost["request_id"])["status"] == "not_applied"
    deliver = True
    again = file_bridge.stage_and_run(actions, channel=0, pattern=1, wait_sec=3.0)
    assert again["ok"] and again["status"] == "completed"
    # The consumed lease never lingers as a pending request in the tmp PR_DIR.
    assert file_bridge._read_json(file_bridge.REQUEST_FILE) == []
    assert not file_bridge._has_pending_request(file_bridge.REQUEST_FILE)


def test_reservation_drops_malformed_pre_state_and_kind(native_piano_roll, monkeypatch):
    """A malformed pre-state capture or an unknown kind must not poison the
    reservation: the record carries neither key, so automatic recovery refuses
    to guess while the operator disposition stays available."""
    from fl_studio_mcp.bridge_client import RPCError, get_client

    client = get_client()
    identity = client._require_heartbeat("t", 0)["identity"]
    record = client.reserve_piano_roll(identity, {"channel": 0, "pattern": 1},
                                       pre={"digest": 5, "note_count": "x"}, kind="bogus")
    assert "kind" not in record and "pre_state" not in record
    assert record["target"] == {"channel": 0, "pattern": 1}
    client.finish_piano_roll(record, "unknown")
    _idle_probes(monkeypatch, client)
    with pytest.raises(RPCError, match="No automatic readback for this request"):
        client.acknowledge_recovery(record["request_id"])
    assert client.recovery_status()["status"] == "unknown"
    record = client.acknowledge_recovery(record["request_id"],
                                         operator_disposition="operator_acknowledged")
    assert record["status"] == "operator_acknowledged"


def test_piano_roll_ambiguous_readback_stays_blocked_with_reason(native_piano_roll, monkeypatch):
    """A changed score is unresolvable from readback: stay blocked, leave the
    operator dispositions available, and refuse automatic resolution."""
    import pytest
    from fl_studio_mcp import fl_windows
    from fl_studio_mcp.bridge_client import RPCError, get_client

    native, script = native_piano_roll
    client = get_client()
    deliver = False

    def trigger(*_, publish=None, **kwargs):
        if publish is None:
            script["apply"]()
            return {"ok": True}
        publish()
        if deliver:
            script["apply"]()
        return {"ok": True}

    monkeypatch.setattr(fl_windows, "run_piano_roll_script", trigger)
    _idle_probes(monkeypatch, client)
    lost = file_bridge.stage_and_run(
        [{"action": "add_notes", "notes": [{"midi": 60, "time_bars": 0.0, "duration_bars": 0.25}]}],
        channel=0, pattern=1, wait_sec=0.05)
    assert lost["status"] == "unknown"
    added = native.Note()
    added.number, added.time, added.length, added.color = 70, 480, 96, 3
    native.score.addNote(added)  # an out-of-band edit: digest no longer matches
    with pytest.raises(RPCError, match="score changed since the reservation"):
        client.acknowledge_recovery(lost["request_id"])
    assert client.recovery_status()["status"] == "unknown"
    record = client.acknowledge_recovery(lost["request_id"],
                                         operator_disposition="operator_acknowledged")
    assert record["status"] == "operator_acknowledged"


def test_late_receipt_after_stability_voids_the_not_applied_proof(native_piano_roll, monkeypatch):
    """Fail-to-pass (audit F1): a callback stalled long enough to land AFTER
    the stability re-export used to be recorded as not_applied even though the
    write applied — the next mutation would then duplicate the notes. The
    recovery must re-check for the original receipt after the stability proof
    and refuse; re-running resolves from the receipt itself."""
    from fl_studio_mcp import fl_windows
    from fl_studio_mcp.bridge_client import RPCError, get_client

    native, script = native_piano_roll
    client = get_client()
    real_export = file_bridge.export_piano_roll_state
    export_calls = {"n": 0}

    def exporting_and_sneaking(*args, **kwargs):
        export_calls["n"] += 1
        state = real_export(*args, **kwargs)
        if export_calls["n"] == 3:
            # The stalled callback finally lands: it writes its own receipt
            # for the ORIGINAL request id while the stability proof is passing.
            receipt = {
                "request_id": lost["request_id"],
                "identity": identity,
                "pid": 4242,
                "target": {"channel": 0, "pattern": 1},
                "action_count": 1,
                "completed_actions": 1,
                "applied_count": 1,
                "noteCount": 1,
                "notes": [{"midi": 60, "time_quarters": 0.0, "time_bars": 0.0,
                           "duration_quarters": 0.25, "duration_bars": 0.0625}],
                "errors": [],
                "ppq": 96,
            }
            with open(file_bridge._path("STATE_FILE"), "w", encoding="utf-8") as fh:
                json.dump(receipt, fh)
        return state

    def trigger(*_, publish=None, **kwargs):
        if publish is None:
            script["apply"]()
            return {"ok": True}
        publish()
        return {"ok": True}

    monkeypatch.setattr(file_bridge, "export_piano_roll_state", exporting_and_sneaking)
    monkeypatch.setattr(fl_windows, "run_piano_roll_script", trigger)
    monkeypatch.setattr("fl_studio_mcp.bridge_client.time.sleep", lambda _s: None)
    _idle_probes(monkeypatch, client)
    identity = client._require_heartbeat("t", 0)["identity"]
    lost = file_bridge.stage_and_run(
        [{"action": "add_notes", "notes": [{"midi": 60, "time_bars": 0.0, "duration_bars": 0.25}]}],
        channel=0, pattern=1, wait_sec=0.05)
    assert lost["status"] == "unknown"
    with pytest.raises(RPCError, match="late receipt appeared"):
        client.acknowledge_recovery(lost["request_id"])
    assert client.recovery_status()["status"] == "unknown"  # stays blocking, not not_applied
    assert export_calls["n"] == 3


def test_clear_carve_out_refuses_unstable_empty_readback(native_piano_roll, monkeypatch):
    """The no-pre-state clear carve-out has the same stability requirement as
    the pre-state path: if the re-export no longer reads empty, a stalled
    callback may still be in flight and the reconcile is refused."""
    from fl_studio_mcp import fl_windows
    from fl_studio_mcp.bridge_client import RPCError, get_client

    native, script = native_piano_roll
    client = get_client()
    real_export = file_bridge.export_piano_roll_state
    export_calls = {"n": 0}

    def shifting_export(*args, **kwargs):
        export_calls["n"] += 1
        state = real_export(*args, **kwargs)
        if export_calls["n"] == 2:
            # The clear flow exports twice (no pre-state capture): the second
            # one is the stability re-export, and the stalled write lands there.
            state = copy.deepcopy(state)
            state["notes"] = [{"midi": 60, "time_quarters": 0.0, "time_bars": 0.0,
                               "duration_quarters": 0.25, "duration_bars": 0.0625}]
            state["noteCount"] = 1
        return state

    def trigger(*_, publish=None, **kwargs):
        if publish is None:
            script["apply"]()  # exports run for real and produce state
        return {"ok": True}  # the staged clear itself never applies through the queue

    monkeypatch.setattr(file_bridge, "export_piano_roll_state", shifting_export)
    monkeypatch.setattr(fl_windows, "run_piano_roll_script", trigger)
    monkeypatch.setattr("fl_studio_mcp.bridge_client.time.sleep", lambda _s: None)
    _idle_probes(monkeypatch, client)
    identity = client._require_heartbeat("t", 0)["identity"]
    record = client.reserve_piano_roll(identity, {"channel": 0, "pattern": 1}, kind="clear")
    client.finish_piano_roll(record, "unknown")
    native.score.notes.clear()  # the clear landed before the callback was lost

    with pytest.raises(RPCError, match="not stable"):
        client.acknowledge_recovery(record["request_id"])
    assert client.recovery_status()["status"] == "unknown"
    assert export_calls["n"] == 2  # readback + stability re-export (no pre-capture for clear)


def test_piano_roll_wrong_row_stray_finalizes_rejected(native_piano_roll, monkeypatch,
                                                       tmp_path):
    """b18 audit finding 4: a stray tool form is definitive miss evidence —
    the Enter landed on a dialog row (or was never posted), so the script
    cannot have run. The receipt finalizes non-blocking "rejected" instead of
    a blocking unknown that would demand reconciliation."""
    from fl_studio_mcp import fl_windows

    client, _heartbeat, _selected = _score_controller(monkeypatch, tmp_path)

    def trigger(*_args, publish, **_kwargs):
        publish()
        return {"ok": False, "stray_kind": "tool_form",
                "reason": ("the Tools menu activated 'Piano roll - limiter / transposer' "
                           "instead of running ComposeWithLLM; the stray dialog was "
                           "closed and no script ran — retry")}

    monkeypatch.setattr(fl_windows, "run_piano_roll_script", trigger)
    result = file_bridge.stage_and_run(
        [{"action": "add_notes", "notes": [{"midi": 60, "time": 0.0, "duration": 0.25}]}],
        channel=0, pattern=1)
    assert not result["ok"] and result["status"] == "rejected"
    assert client.recovery_status()["status"] == "rejected"
    assert "reconcile_hint" not in result


# --- b19: zero-length score diagnostics + repair -----------------------------

def test_zero_length_score_read_is_diagnosed(native_piano_roll, monkeypatch):
    """b19: a score containing zero-length notes (native step-grid entries
    export that way) used to present as an opaque 'No state received' timeout
    on every read — the failure now names the zero-length notes and the
    repair path."""
    from fl_studio_mcp import fl_windows

    native, script = native_piano_roll
    zero = native.Note()
    zero.number, zero.time, zero.length = 36, 0, 0
    native.score.addNote(zero)
    def trigger(*_, publish=None, **__):
        if publish is not None:
            publish()
        script["apply"]()
        return {"ok": True, "trigger": "tools_menu"}

    trigger = Mock(side_effect=trigger)
    monkeypatch.setattr(fl_windows, "run_piano_roll_script", trigger)
    result = file_bridge.stage_and_run(
        [{"action": "export_only"}], channel=0, pattern=1)
    assert not result["ok"]
    assert result.get("zero_length_notes") is True
    assert "zero-length" in (result.get("note") or "")
    assert "piano_roll_edit_notes" in (result.get("note") or "")


def test_zero_length_score_repair_restores_readability(native_piano_roll, monkeypatch):
    """b19 repair regression: lengthening zero-length notes through the typed
    edit path restores readability with the note count unchanged."""
    from fl_studio_mcp import fl_windows
    from fl_studio_mcp.tools import piano_roll

    native, script = native_piano_roll
    zero = native.Note()
    zero.number, zero.time, zero.length = 36, 0, 0
    native.score.addNote(zero)
    def trigger(*_, publish=None, **__):
        if publish is not None:
            publish()
        script["apply"]()
        return {"ok": True, "trigger": "tools_menu"}

    trigger = Mock(side_effect=trigger)
    monkeypatch.setattr(fl_windows, "run_piano_roll_script", trigger)
    registrar = Registrar()
    piano_roll.register(registrar)
    from fl_studio_mcp.tools.piano_roll import NoteUpdates

    repaired = registrar.tools["piano_roll_edit_notes"](
        updates=NoteUpdates(duration_bars=0.0625), channel=0, pattern=1)
    assert repaired["ok"], repaired.get("error")
    assert all(note.length >= 1 for note in native.score.notes)
    read = file_bridge.stage_and_run(
        [{"action": "export_only"}], channel=0, pattern=1)
    assert read["ok"], read.get("note")
    assert read["state"]["noteCount"] == len(native.score.notes)


def test_receipt_accepts_widest_fl_meter_and_refuses_beyond():
    """b19: the quarters_per_bar gate ceiling now covers FL's widest
    selectable meter (99 whole-note beats -> 396 quarters), which used to
    lock entire exotic-meter patterns out of the bridge."""
    for qpb in (3.5, 128, 396):
        note = {"midi": 60, "time_bars": 0.0, "time_quarters": 0.0,
                "duration_bars": 1.0, "duration_quarters": qpb,
                "velocity": 0.8}
        base = {"request_id": "r", "action_count": 1, "completed_actions": 1,
                "errors": [], "applied_count": 0, "ppq": 96,
                "noteCount": 1, "notes": [note], "quarters_per_bar": qpb}
        assert file_bridge._valid_receipt(base, "r") is True, qpb
    for qpb in (0, -1, 397):
        note = {"midi": 60, "time_bars": 0.0, "time_quarters": 0.0,
                "duration_bars": 1.0, "duration_quarters": abs(qpb) or 3.5,
                "velocity": 0.8}
        base = {"request_id": "r", "action_count": 1, "completed_actions": 1,
                "errors": [], "applied_count": 0, "ppq": 96,
                "noteCount": 1, "notes": [note], "quarters_per_bar": qpb}
        assert file_bridge._valid_receipt(base, "r") is False, qpb


def test_zero_length_diagnosis_survives_a_rejected_write(native_piano_roll, monkeypatch):
    """b19 Loop B: a rejected write on a score that already holds zero-length
    notes exports errors AND the zero population — the diagnosis must carry
    both (the pyscript's rejection text included) instead of timing out."""
    from fl_studio_mcp import fl_windows

    native, script = native_piano_roll
    zero = native.Note()
    zero.number, zero.time, zero.length = 36, 0, 0
    native.score.addNote(zero)

    def trigger(*_, publish=None, **__):
        if publish is not None:
            publish()
        script["apply"]()
        return {"ok": True, "trigger": "tools_menu"}

    trigger = Mock(side_effect=trigger)
    monkeypatch.setattr(fl_windows, "run_piano_roll_script", trigger)
    # a sub-tick quantize grid rejects the write before touching the score
    result = file_bridge.stage_and_run(
        [{"action": "quantize", "grid": 0.0000025}], channel=0, pattern=1)
    assert not result["ok"]
    assert result.get("zero_length_notes") is True
    assert "zero-length" in (result.get("note") or "")
    assert "rejected" in (result.get("note") or "")
