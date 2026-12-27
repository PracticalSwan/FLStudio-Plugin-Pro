"""Run Piano Roll callbacks and coordinate score writes with the MIDI bridge."""

from __future__ import annotations

import hashlib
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

from . import __version__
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
MUTATION_PROTOCOL = 2
# Same bound as protocol.MAX_COMMAND_BYTES: JSON exchanged with the FL side
# beyond this size is corrupt or hostile, never parsed.
_MAX_STATE_BYTES = 16 * 1024 * 1024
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
    # Bound the read like protocol.decode_object does for bridge files: a
    # corrupt or runaway-FL-script file beyond the cap is treated as absent
    # instead of being fully parsed on every poll (wait_for_state re-reads
    # the state file every <=50 ms inside bounded waits).
    if not path.exists():
        return None
    try:
        if path.stat().st_size > _MAX_STATE_BYTES:
            return None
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
        temporary = None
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
def piano_roll_recovery_guard(timeout):
    """Keep operator recovery outside the command lock while waiting for a callback."""
    request_path = _path("REQUEST_FILE")
    if request_path.parent.is_dir():
        with _queue_lock(request_path, timeout):
            yield
    else:
        yield


def neutralize_piano_roll_request(request_id, identity):
    """Clear only the exact queued lease during operator recovery."""
    request_path = _path("REQUEST_FILE")
    if not request_path.exists():
        return
    request = _read_json(request_path)
    if request == []:
        return
    if (not isinstance(request, dict) or request.get("request_id") != request_id
            or request.get("identity") != identity):
        raise ValueError("Cannot recover while a different or unreadable Piano Roll request is queued")
    _write_json(request_path, [])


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
    if "rejected_before_execution" in state:
        rejected = state["rejected_before_execution"]
        if type(rejected) is not bool or (rejected and (completed != 0 or not errors or state["applied_count"] != 0)):
            return False
    bar_size = state.get("quarters_per_bar")
    # FL's widest selectable meter exports 99 beats/bar of sixteenths
    # (99 * 16 / 4 = 396 quarters); anything non-positive or beyond that is
    # not a reachable live value.
    if "quarters_per_bar" in state and (type(bar_size) not in (int, float) or not 0 < bar_size <= 396):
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
            if bar_size is not None and not math.isclose(bars * bar_size, quarters, rel_tol=0.0, abs_tol=max(1e-9, 2 * math.ulp(quarters))):
                return False
            ticks = quarters * ppq
            if not math.isclose(ticks, round(ticks), rel_tol=0.0, abs_tol=max(1e-9, 2 * math.ulp(ticks))):
                return False
            if key == "duration" and round(ticks) < 1:
                return False
        if round((note["time_quarters"] + note["duration_quarters"]) * ppq) > 2**31 - 1:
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


_DIGEST_FIELDS = ("velocity", "pan", "color", "muted", "slide", "porta",
                  "fcut", "fres", "pitchofs", "release")


def piano_roll_state_digest(state) -> str | None:
    """Content identity of an exported score, for receipt recovery comparisons.

    Reconstructs integer ticks exactly like the tool layer's note-tick
    enrichment (same PPQ bounds and float-error tolerance), drops the
    editor-only ``selected`` flag, and hashes the canonically sorted rows.
    Returns None for any invalid or incomplete export so a malformed readback
    can never masquerade as a digest match.
    """
    if (not isinstance(state, dict) or type(state.get("noteCount")) is not int
            or state["noteCount"] != len(state.get("notes") or [])
            or type(state.get("ppq")) is not int or not 1 <= state["ppq"] <= 32767):
        return None
    ppq = state["ppq"]
    encoded = []
    for note in state["notes"]:
        if not isinstance(note, dict):
            return None
        fields = {}
        for field in ("time", "duration"):
            quarters = note.get(field + "_quarters")
            if (type(quarters) not in (int, float)
                    or not 0 <= quarters <= (2**31 - 1) / ppq):
                return None
            ticks = quarters * ppq
            nearest = round(ticks)
            if not math.isclose(ticks, nearest, rel_tol=0.0,
                                abs_tol=max(1e-9, 2 * math.ulp(ticks))):
                return None
            fields[field + "_ticks"] = nearest
        if (fields["duration_ticks"] < 1
                or fields["time_ticks"] + fields["duration_ticks"] > 2**31 - 1):
            return None
        midi = note.get("midi")
        if type(midi) is not int or not 0 <= midi <= 127:
            return None
        row = [fields["time_ticks"], fields["duration_ticks"], midi]
        row.extend(note.get(key) for key in _DIGEST_FIELDS)
        try:
            encoded.append(json.dumps(row, separators=(",", ":"), allow_nan=False))
        except (TypeError, ValueError):
            return None
    # Sort the JSON text, not the rows: exported values mix bool/None/float and
    # a Python tuple sort would raise on None-vs-number ties.
    encoded.sort()
    return hashlib.sha256(("[" + ",".join(encoded) + "]").encode("utf-8")).hexdigest()


def export_piano_roll_state(wait_sec: float = 5.0) -> dict | None:
    """Independent score readback that dispatches no native RPC.

    The untargeted ``export_only`` round-trip runs entirely through the local
    queue (no BridgeClient calls), so it stays available while a blocking
    mutation receipt stands - it is the readback behind automatic Piano Roll
    receipt recovery. Returns None when no valid state arrived.
    """
    result = stage_and_run([{"action": "export_only"}], wait_sec=wait_sec)
    state = result.get("state")
    return state if result.get("ok") and isinstance(state, dict) else None


def open_piano_roll(channel: int | None = None, pattern: int | None = None) -> dict:
    """Open an explicit target before staging. Pattern alone uses the selected channel."""
    if channel is None and pattern is None:
        return {"opened": False, "reason": "no channel specified — using the currently-open piano roll"}
    try:
        from . import fl_windows
        from .bridge_client import get_client
        client = get_client()
        result = client.call("ui.openPianoRoll", channel=channel, pattern=pattern)
        if not result.get("ok"):
            return {"opened": False, "reason": result.get("error", "Could not select piano roll")}
        if result.get("target_method") != "event_editor":
            return {"opened": False, "reason": "Install and reload the matching channel-specific Piano Roll target controller"}
        # The channel-specific event editor toggles closed on repeated
        # activation. Restore visibility only after selecting that event.
        if fl_windows.supports_bound_piano_roll_trigger():
            pid = client.call("meta.ping").get("pid")
            if type(pid) is not int or pid <= 0:
                return {"opened": False, "reason": "Piano Roll process identity unavailable"}
            if not fl_windows.bound_piano_roll_visible(pid):
                client.call("ui.showWindow", name="piano_roll")
                if not fl_windows.bound_piano_roll_visible(pid):
                    return {"opened": False, "reason": "Targeted Piano Roll window not visible"}
        return {"opened": True, "channel": result["channel"], "pattern": pattern}
    except Exception as e:
        return {"opened": False,
                "reason": f"Could not select the requested piano roll ({e})."}


def stage_and_run(actions: list[dict], wait_sec: float = 3.0,
                  channel: int | None = None, pattern: int | None = None, *,
                  require_target: bool = False, current_score: bool = False) -> dict:
    """Queue one or more piano-roll actions, run the pyscript, wait for state.

    Score writes require an explicit selection and a live controller. The
    local GUI can opt into writing to the current selection. Read-only export
    can still run without MIDI. The require_target keyword remains accepted.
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

    if not actions or any(not isinstance(action, dict) or not isinstance(action.get("action"), str)
                          for action in actions):
        return {"ok": False, "error": "Expected Piano Roll actions", "staged_actions": 0}
    # Older generators and transcription tools stage clear+add. Treat this
    # pair as one validated, rollback-capable replacement, never clear first.
    if (len(actions) == 2 and actions[0] == {"action": "clear"}
            and actions[1]["action"] == "add_notes"):
        actions = [{**actions[1], "action": "import_notes", "clear_first": True}]
        if not actions[0].get("notes"):
            return {"ok": False, "error": "Empty replacement is not a clear; use the explicit clear tool",
                    "staged_actions": 0}
    mutating = any(action["action"] != "export_only" for action in actions)
    if mutating and channel is None and pattern is None and not current_score:
        return {"ok": False, "error": "Specify a channel or pattern for a Piano Roll write", "staged_actions": 0}

    request_path = _path("REQUEST_FILE")
    with _queue_lock(request_path, wait_sec + 15):
        return _stage_locked(actions, wait_sec, channel, pattern, request_path, mutating)


def _matching_piano_roll_script() -> bool:
    from .cli import bundled_bridge_dir

    try:
        script_name = f"{SCRIPT_NAME}.pyscript"
        return (_path("PR_DIR").joinpath(script_name).read_bytes() ==
                (bundled_bridge_dir() / "piano_roll" / script_name).read_bytes())
    except OSError:
        return False


def _stage_locked(actions, wait_sec, channel, pattern, request_path, mutating):
    from . import fl_windows
    from .bridge_client import current_workflow_identity, get_client
    from .protocol import RPCError, valid_identity

    # A legacy queue may have no target metadata. Keep it tied to its original
    # score by refusing any new selection, append or script trigger while it exists.
    if _has_pending_request(request_path):
        return {"ok": False, "error": "A Piano Roll request is still queued.", "staged_actions": 0,
                "hint": _PENDING_HINT}

    client = None
    identity = current_workflow_identity()
    pid = None
    if mutating:
        if not fl_windows.supports_bound_piano_roll_trigger():
            return {"ok": False, "error": "Process-bound Piano Roll editing is unavailable on this platform",
                    "staged_actions": 0}
        if not _matching_piano_roll_script():
            return {"ok": False, "error": "Install the matching Piano Roll script before editing", "staged_actions": 0}
        try:
            client = get_client()
            ping = client.call("meta.ping")
            live_identity = ping.get("identity")
            pid = ping.get("pid")
            if (not valid_identity(live_identity) or type(pid) is not int or pid <= 0
                    or live_identity["controller"].partition(":")[0] != str(pid)
                    or (identity is not None and identity != live_identity)):
                raise ValueError("Controller identity did not match the Piano Roll process")
            identity = live_identity
            if channel is None or pattern is None:
                selected = client.call("project.metadata")
                channel = selected.get("selected_channel") if channel is None else channel
                pattern = selected.get("selected_pattern") if pattern is None else pattern
            if type(channel) is not int or channel < 0 or type(pattern) is not int or pattern < 1:
                raise ValueError("A valid channel and pattern could not be established")
        except (OSError, RPCError, ValueError, TypeError, AttributeError) as exc:
            return {"ok": False, "error": str(exc), "staged_actions": 0}

    open_status = open_piano_roll(channel, pattern) if channel is not None or pattern is not None else None
    if open_status is not None and not open_status["opened"]:
        return {"ok": False, "error": open_status["reason"], "staged_actions": 0}

    identity = identity or current_workflow_identity()
    target = None
    if open_status is not None:
        client = client or get_client()
        try:
            observed = client.call("project.metadata")
            ping = client.call("meta.ping")
            live_identity = ping.get("identity")
            live_pid = ping.get("pid")
            target = {"channel": observed.get("selected_channel"), "pattern": observed.get("selected_pattern")}
            if (not valid_identity(live_identity) or type(live_pid) is not int or live_pid <= 0
                    or live_identity["controller"].partition(":")[0] != str(live_pid)
                    or ping.get("project_state") != "ready"
                    or (identity is not None and live_identity != identity)
                    or (pid is not None and live_pid != pid)
                    or type(target["channel"]) is not int or target["channel"] < 0
                    or type(target["pattern"]) is not int or target["pattern"] < 1
                    or target["channel"] != open_status["channel"]
                    or (channel is not None and target["channel"] != channel)
                    or (pattern is not None and target["pattern"] != pattern)):
                raise ValueError("Piano Roll target selection or project changed")
            identity, pid = live_identity, live_pid
        except (OSError, RPCError, ValueError, TypeError, AttributeError):
            return {"ok": False, "status": "unverified", "staged_actions": 0,
                    "error": "Piano Roll target selection was not verified before dispatch"}

    reservation = None
    pre_state = None
    kind = None
    if mutating:
        # Best-effort pre-state snapshot for automatic receipt verification:
        # a digest-only identity of the score before the mutation (no raw note
        # data enters the receipt). Capture failure never fails the mutation;
        # a lost callback then stays operator-gated instead of auto-resolving.
        # The export round-trip owns its queue residue: when the queue was
        # empty before it ran, it is empty again (file gone) afterwards.
        queue_was_empty = not _has_pending_request(request_path)
        try:
            exported = export_piano_roll_state(min(wait_sec, 5.0))
            digest = piano_roll_state_digest(exported) if exported else None
            if digest is not None:
                pre_state = {"digest": digest, "note_count": exported["noteCount"],
                             "ppq": exported["ppq"],
                             "quarters_per_bar": exported.get("quarters_per_bar")}
        except Exception:
            pre_state = None
        finally:
            if queue_was_empty and request_path.exists() and _read_json(request_path) == []:
                try:
                    request_path.unlink()
                except OSError:
                    log.debug("could not remove the pre-capture queue marker", exc_info=True)
        # The pre-capture's own menu needs to be fully gone before the
        # mutation's trigger opens its own, or the trigger refuses. A menu
        # that never closes is not fatal here: the trigger re-checks and
        # refuses fail-closed; log it so the recurring cost stays visible.
        if not fl_windows.wait_menus_closed(2.0):
            log.warning("Piano Roll menu still open after the pre-capture settle wait")
        # Multi-action stages (e.g. clear + add_notes) must not inherit the
        # first action's kind: receipt recovery keys off this marker, and a
        # "clear" label on a clear+add reservation would let an empty readback
        # reconcile a partial native outcome (the add never proven applied).
        kind = actions[0]["action"] if len(actions) == 1 else "multi"
        try:
            reservation = client.reserve_piano_roll(identity, target, pre=pre_state, kind=kind)
        except (OSError, RPCError) as exc:
            return {"ok": False, "error": str(exc), "staged_actions": 0}

    request_id = reservation["request_id"] if reservation is not None else uuid4().hex
    request = {"request_id": request_id, "actions": actions}
    if identity is not None:
        request["identity"] = identity
    if reservation is not None:
        request.update(mutation_protocol=MUTATION_PROTOCOL, target=target)

    published = False
    publishing = False

    def verify_target():
        # Bracket the selected-target read with ready-state identity checks.
        # The score API still cannot independently authenticate its target.
        before = client.call("meta.ping")
        observed = client.call("project.metadata")
        after = client.call("meta.ping")
        if (any(p.get("identity") != identity or type(p.get("pid")) is not int
                or p["pid"] != pid or p.get("project_state") != "ready" for p in (before, after))
                or type(observed.get("selected_channel")) is not int
                or type(observed.get("selected_pattern")) is not int
                or observed["selected_channel"] != target["channel"]
                or observed["selected_pattern"] != target["pattern"]):
            raise ValueError("Piano Roll target or readiness changed")

    def publish():
        nonlocal published, publishing
        # Revalidate after menu navigation, before exposing any request.
        if target is not None:
            try:
                verify_target()
            except (RPCError, TypeError, AttributeError) as exc:
                raise ValueError("Piano Roll target could not be revalidated") from exc
        if _has_pending_request(request_path):
            raise ValueError("Another Piano Roll request appeared before publication")
        # Keep an edit off the queue until the expected native menu is ready
        # to launch. Expiry limits the window for a late manual trigger.
        request["expires_at"] = time.time() + (2 if mutating else min(15.0, max(1.0, wait_sec + 6.0)))
        publishing = True
        try:
            _write_json(request_path, request)
        except (OSError, TypeError, ValueError):
            publishing = False
            raise
        published = True

    state = None
    trigger = None
    run = {}
    provable_not_run = False
    try:
        # Targeted Windows reads use the same PID-bound, deferred menu
        # publication as writes. Untargeted exports retain the offline fallback.
        bound_trigger = mutating or (target is not None and fl_windows.supports_bound_piano_roll_trigger())
        trigger_args = {"expected_pid": pid, "publish": publish} if bound_trigger else {}
        if not bound_trigger:
            publish()
        run = fl_windows.run_piano_roll_script(SCRIPT_NAME, _path("PR_DIR"), **trigger_args)
        if run["ok"] and published:
            trigger = run.get("trigger", "tools_menu")
            state = wait_for_state(wait_sec, expected_request_id=request_id)
        zero_diagnostic: str | None = None
        if not _valid_receipt(state, request_id, len(actions)) or _has_pending_request(request_path):
            # A state that arrived but failed validation is diagnosed, not
            # swallowed: zero-length notes (native step-grid entries export
            # that way; the b18 drum defect) otherwise present as an opaque
            # "No state received" timeout. wait_for_state itself only returns
            # gate-valid states, so the raw file is re-read here.
            raw = state if state is not None else _read_json(_path("STATE_FILE"))
            errors = raw.get("errors") if isinstance(raw, dict) else None
            # A rejected write on a score that already holds zero-length notes
            # exports errors AND the zero-length population — diagnose both
            # instead of de-opacifying reads only (b19 Loop B finding).
            rejection_shaped = (isinstance(errors, list) and len(errors) == 1
                                and isinstance(errors[0], dict)
                                and isinstance(errors[0].get("error"), str))
            if (isinstance(raw, dict) and raw.get("request_id") == request_id
                    and isinstance(raw.get("notes"), list)
                    and type(raw.get("ppq")) is int and raw["ppq"] > 0
                    and (not errors or rejection_shaped)):
                zero = [n for n in raw["notes"]
                        if isinstance(n, dict)
                        and type(n.get("duration_quarters")) in (int, float)
                        and math.isfinite(n["duration_quarters"])
                        and round(n["duration_quarters"] * raw["ppq"]) < 1]
                if zero:
                    first_bar = zero[0].get("time_bars")
                    if type(first_bar) not in (int, float):
                        first_bar = 0
                    zero_diagnostic = (
                        f"the exported score contains {len(zero)} zero-length note(s) "
                        f"(first at bar {round(first_bar, 4)}); "
                        f"lengthen ALL of them in a single piano_roll_edit_notes call "
                        f"(duration_bars) before reading or writing")
                    if rejection_shaped:
                        zero_diagnostic += (f"; the write itself was rejected: "
                                            f"{errors[0]['error']}")
            state = None
        if state is not None and not state["errors"] and len(actions) == 1:
            action = actions[0]
            kind = action["action"]
            if kind in ("add_notes", "import_notes", "add_chord") and state["applied_count"] != len(action["notes"]):
                state = None
            elif kind == "clear" and state["noteCount"] != 0:
                state = None
        if state is not None and target is not None:
            try:
                verify_target()
            except Exception:
                state = None
        if reservation is not None and state is not None and (
                state.get("script_build") != __version__
                or type(state.get("mutation_protocol")) is not int or state["mutation_protocol"] != MUTATION_PROTOCOL
                or state.get("target") != target
                or state.get("identity") != identity or state.get("pid") != pid):
            state = None
    finally:
        if state is None:
            try:
                if publishing:
                    neutralize_piano_roll_request(request_id, identity)
            finally:
                if reservation is not None:
                    # A stray tool form is definitive miss evidence: the Enter
                    # landed on a dialog row (or was never posted), so the
                    # script cannot have run. Finalize the receipt as
                    # non-blocking "rejected" instead of stranding a blocking
                    # unknown (b18 audit finding 4).
                    provable_not_run = (
                        (not published) or run.get("stray_kind") == "tool_form")
                    client.finish_piano_roll(
                        reservation, "rejected" if provable_not_run else "unknown")

    outcome = "rejected" if provable_not_run else ("unknown" if published else "rejected")
    if state is not None:
        if not state["errors"]:
            outcome = "completed"
        elif state.get("rejected_before_execution") is True and state["completed_actions"] == 0:
            outcome = "rejected"
        elif state["completed_actions"]:
            outcome = "partial"
        if reservation is not None:
            client.finish_piano_roll(reservation, "acknowledged" if outcome == "completed" else outcome)

    result = {
        "ok": state is not None and not state.get("errors"),
        "request_id": request_id,
        "trigger": trigger,
        "hotkey_sent": trigger == "hotkey",
        "staged_actions": len(actions) if published else 0,
        "state": state,
        "score_identity_verified": False,
        "target_selection_verified": state is not None and target is not None,
        "note": None,
        "status": outcome,
    }
    if state and state.get("errors"):
        result["error"] = state["errors"][0]["error"]
    if trigger is None:
        result["note"] = f"Could not run {SCRIPT_NAME} ({run.get('reason', 'unknown trigger outcome')})."
        if published:
            result["note"] += " Inspect the original Piano Roll before retrying."
    elif state is None:
        result["note"] = (
            f"No state received from {SCRIPT_NAME} within {wait_sec:g} s. The queue was emptied. "
            f"Check the piano roll before retrying. Menu: {run.get('reason') or 'opened'}."
        )
    if zero_diagnostic:
        diagnosis = f"Diagnosis: {zero_diagnostic}"
        result["note"] = f"{result['note']} {diagnosis}" if result.get("note") else diagnosis
        result["zero_length_notes"] = True
    if outcome == "unknown" and reservation is not None:
        # The receipt stays blocking until reconciled; a remote session has no
        # CLI, so name the automatic path (b17 incident 2026-12-27).
        result["reconcile_hint"] = (
            "Writes are blocked until this receipt is reconciled: run fl_reconnect("
            f"acknowledge_request_id='{request_id}') — it proves the edit applied or "
            "reports not_applied automatically.")
    if open_status is not None:
        result["open_status"] = open_status
    return result


def read_state() -> dict | None:
    """Return the most recent state file without running anything."""
    return _read_json(_path("STATE_FILE"))
