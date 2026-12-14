"""
File-based bridge for piano roll operations.

Works without loopMIDI / any MIDI device — the MCP server writes a request
file that the `ComposeWithLLM.pyscript` (piano roll pyscript) picks up when
it runs. On Windows the server runs the pyscript from the piano roll's Tools
menu with targeted window messages (`fl_windows.run_piano_roll_script`). The pyscript then
writes a state file we read back.

This complements `bridge_client.py` (commands to the MIDI controller script).
"""

from __future__ import annotations

import json
import logging
import math
import os
import time
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any
from uuid import uuid4

from .paths import piano_roll_dir

log = logging.getLogger("fl_studio_mcp.file_bridge")

_PATH_NAMES = {"PR_DIR": "", "REQUEST_FILE": "fLMCP_request.json",
               "STATE_FILE": "fLMCP_state.json", "RESPONSE_FILE": "fLMCP_response.json"}


def __getattr__(name: str) -> Path:
    """Resolve legacy module attributes against the current FL user folder."""
    if name not in _PATH_NAMES:
        raise AttributeError(name)
    root = globals().get("PR_DIR") or piano_roll_dir()
    return root / _PATH_NAMES[name]


def _path(name: str) -> Path:
    # Preserve explicit module attribute overrides used by older integrations.
    return globals()[name] if name in globals() else __getattr__(name)

SCRIPT_NAME = "ComposeWithLLM"
_PENDING_HINT = "Inspect the original Piano Roll and clear the request queue before retrying."
_LOCKED_QUEUE = ContextVar("piano_roll_locked_queue", default=None)
_TARGET_ACTIONS = {
    "patterns.select", "patterns.create", "patterns.clone", "patterns.move",
    "patterns.jumpNext", "patterns.jumpPrev",
    "channels.select", "channels.quickQuantize",
    "ui.openPianoRoll", "ui.showWindow", "ui.scrollToChannel",
    "project.undo", "project.redo",
}
_TEMPORARY_TARGET_ACTIONS = {
    "channels.getStepSequence", "channels.setStepSequence", "channels.clearStepSequence",
}


def is_installed() -> bool:
    """True if the ComposeWithLLM pyscript is present on disk."""
    return (_path("PR_DIR") / f"{SCRIPT_NAME}.pyscript").exists()


def _read_json(path: Path) -> Any | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(data, stream, ensure_ascii=False, indent=2)
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def clear_request_queue() -> None:
    request_path = _path("REQUEST_FILE")
    request_path.parent.mkdir(parents=True, exist_ok=True)
    with _queue_lock(request_path):
        _write_json(request_path, [])


@contextmanager
def _queue_lock(request_path, timeout=15):
    from .bridge_client import _process_lock

    if _LOCKED_QUEUE.get() == request_path:
        yield
        return
    with _process_lock(request_path.with_suffix(".lock"), time.monotonic() + timeout):
        token = _LOCKED_QUEUE.set(request_path)
        try:
            yield
        finally:
            _LOCKED_QUEUE.reset(token)


def _has_pending_request(path):
    return path.exists() and _read_json(path) != []


@contextmanager
def guard_piano_roll_actions(actions):
    """Keep direct controller calls from switching away from a queued edit."""
    actions = tuple((item, {}) if isinstance(item, str) else item for item in actions)
    stages_request = any(action.startswith("pianoroll.") for action, _ in actions)
    if stages_request and len(actions) > 1:
        raise ValueError(f"Run legacy Piano Roll actions individually. {_PENDING_HINT}")
    switches_target = any(action in _TARGET_ACTIONS or
                          (action in _TEMPORARY_TARGET_ACTIONS and params.get("pattern") is not None)
                          for action, params in actions)
    if not stages_request and not switches_target:
        yield
        return
    path = _path("REQUEST_FILE")
    if not path.parent.is_dir():
        yield
        return
    with _queue_lock(path):
        if _has_pending_request(path):
            raise ValueError(_PENDING_HINT)
        yield


def clear_state() -> None:
    try:
        if _path("STATE_FILE").exists():
            _path("STATE_FILE").unlink()
    except Exception:
        pass


def _valid_receipt(state, request_id, action_count=None):
    """A matching nonce alone cannot acknowledge a native score operation."""
    if not isinstance(state, dict) or state.get("request_id") != request_id:
        return False
    count, completed = state.get("action_count"), state.get("completed_actions")
    if (type(count) is not int or count < 1 or
            (action_count is not None and count != action_count) or
            type(completed) is not int or not 0 <= completed <= count):
        return False
    notes, errors = state.get("notes"), state.get("errors")
    ppq = state.get("ppq")
    if (type(ppq) is not int or not 1 <= ppq <= 32767 or
            type(state.get("noteCount")) is not int or not isinstance(notes, list) or
            state["noteCount"] != len(notes) or
            not isinstance(errors, list) or
            type(state.get("applied_count")) is not int or state["applied_count"] < 0):
        return False
    bar_size = state.get("quarters_per_bar")
    if "quarters_per_bar" in state and (type(bar_size) not in (int, float) or not 0 < bar_size <= 128):
        return False
    for note in notes:
        if (not isinstance(note, dict) or type(note.get("midi")) is not int or
                not 0 <= note["midi"] <= 127):
            return False
        for key in ("time", "duration"):
            quarters, bars = note.get(key + "_quarters"), note.get(key + "_bars")
            # Compare in the original numeric type before float arithmetic.
            if (type(quarters) not in (int, float) or not 0 <= quarters <= (2**31 - 1) / ppq
                    or type(bars) not in (int, float) or not 0 <= bars <= 2**31 - 1):
                return False
            if bar_size is not None and not math.isclose(bars * bar_size, quarters, abs_tol=1e-9):
                return False
    if not errors:
        return completed == count
    return (len(errors) == 1 and completed < count and isinstance(errors[0], dict)
            and type(errors[0].get("index")) is int and errors[0]["index"] == completed
            and isinstance(errors[0].get("error"), str) and bool(errors[0]["error"]))


def wait_for_state(deadline_sec: float = 3.0, expected_request_id: str | None = None) -> dict | None:
    end = time.monotonic() + deadline_sec
    while time.monotonic() < end:
        data = _read_json(_path("STATE_FILE"))
        if isinstance(data, dict) and (expected_request_id is None or
                                      _valid_receipt(data, expected_request_id)):
            return data
        time.sleep(max(0.0, min(0.05, end - time.monotonic())))
    return None


def open_piano_roll(channel: int | None = None, pattern: int | None = None) -> dict:
    """Open an explicit target before staging. Pattern alone uses the selected channel."""
    if channel is None and pattern is None:
        return {"opened": False, "reason": "no channel specified — using the currently-open piano roll"}
    try:
        from .bridge_client import get_client
        result = get_client().call("ui.openPianoRoll", channel=channel, pattern=pattern)
        if not result.get("ok"):
            return {"opened": False, "reason": result.get("error", "Could not select piano roll")}
        return {"opened": True, "channel": result["channel"], "pattern": pattern}
    except Exception as e:
        return {"opened": False,
                "reason": f"Could not select the requested piano roll ({e})."}


def stage_and_run(actions: list[dict], wait_sec: float = 3.0,
                  channel: int | None = None, pattern: int | None = None, *,
                  require_target: bool = False) -> dict:
    """Queue one or more piano-roll actions, run the pyscript, wait for state.

    Explicit channel or pattern selection must succeed before queueing.
    The require_target keyword remains accepted for existing callers.

    Requests expire and are consumed once. Failed or uncertain triggers clear
    the queue; a callback already in progress may still finish.
    """
    if not is_installed():
        return {
            "ok": False,
            "error": (
                "ComposeWithLLM.pyscript is not installed. Run the installer "
                "or copy fl_bridge/piano_roll/ComposeWithLLM.pyscript into "
                + str(_path("PR_DIR"))
            ),
        }

    request_path = _path("REQUEST_FILE")
    with _queue_lock(request_path, wait_sec + 15):
        return _stage_locked(actions, wait_sec, channel, pattern, request_path)


def _stage_locked(actions, wait_sec, channel, pattern, request_path):
    from . import fl_windows
    from .bridge_client import current_workflow_identity

    # A legacy queue may have no target metadata. Keep it tied to its original
    # score by refusing any new selection, append or script trigger while it exists.
    if _has_pending_request(request_path):
        return {"ok": False, "error": "A Piano Roll request is still queued.", "staged_actions": 0,
                "hint": _PENDING_HINT}

    open_status = open_piano_roll(channel, pattern) if channel is not None or pattern is not None else None
    if open_status is not None and not open_status["opened"]:
        return {"ok": False, "error": open_status["reason"], "staged_actions": 0}

    request_id = uuid4().hex
    clear_state()
    identity = current_workflow_identity()
    target = None
    if identity is not None and open_status is not None:
        from .bridge_client import get_client

        client = get_client()
        ping = client.call("meta.ping")
        target = client.call("project.metadata")
        if (ping.get("identity") != identity
                or target.get("selected_channel") != open_status["channel"]
                or (pattern is not None and target.get("selected_pattern") != pattern)):
            return {"ok": False, "status": "unverified", "staged_actions": 0,
                    "error": "Piano Roll target selection was not verified before dispatch"}
    request = {"request_id": request_id, "expires_at": time.time() + min(15.0, max(1.0, wait_sec + 6.0)),
               "actions": actions}
    if identity is not None:
        request["identity"] = identity
    _write_json(request_path, request)

    state = None
    trigger = None
    run = {}
    try:
        run = fl_windows.run_piano_roll_script(SCRIPT_NAME, _path("PR_DIR"))
        if run["ok"]:
            trigger = run.get("trigger", "tools_menu")
            state = wait_for_state(wait_sec, expected_request_id=request_id)
        if not _valid_receipt(state, request_id, len(actions)):
            state = None
        if state is not None and target is not None:
            try:
                ping = client.call("meta.ping")
                observed = client.call("project.metadata")
                if (ping.get("identity") != identity
                        or observed.get("selected_channel") != target.get("selected_channel")
                        or observed.get("selected_pattern") != target.get("selected_pattern")):
                    state = None
            except Exception:
                state = None
    finally:
        if state is None:
            _write_json(request_path, [])

    result = {
        "ok": state is not None and not state.get("errors"),
        "request_id": request_id,
        "trigger": trigger,
        "hotkey_sent": trigger == "hotkey",
        "staged_actions": len(actions),
        "state": state,
        "score_identity_verified": False,
        "target_selection_verified": state is not None and target is not None,
        "note": None,
        "status": "unknown" if state is None else "partial" if state.get("errors") else "completed",
    }
    if state and state.get("errors"):
        result["error"] = state["errors"][0]["error"]
    if trigger is None:
        result["note"] = (
            f"Could not run {SCRIPT_NAME} ({run.get('reason', 'unknown trigger outcome')}). "
            "The queue was emptied. Inspect the original Piano Roll before retrying."
        )
    elif state is None:
        result["note"] = (
            f"No state received from {SCRIPT_NAME} within {wait_sec:g} s. The queue was emptied. "
            f"Check the piano roll before retrying. Menu: {run.get('reason') or 'opened'}."
        )
    if open_status is not None:
        result["open_status"] = open_status
    return result


def read_state() -> dict | None:
    """Return the most recent state file without running anything."""
    return _read_json(_path("STATE_FILE"))
