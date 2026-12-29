"""Synchronous file client for the fLMCP controller."""

from __future__ import annotations

import errno
import hashlib
import json
import logging
import math
import os
import re
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import ExitStack, asynccontextmanager, contextmanager
from contextvars import ContextVar
from functools import cached_property
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

from anyio import CancelScope, to_thread
from anyio.lowlevel import checkpoint

from . import __version__, paths
from .file_bridge import guard_piano_roll_actions
from .midi_wake import CoreMidiVirtualSource, find_wake_sender
from .protocol import (
    COMMAND_NAME,
    HEARTBEAT_NAME,
    LOCK_NAME,
    MAX_BATCH_ACTIONS,
    MAX_COMMAND_BYTES,
    PROTOCOL,
    RESPONSE_NAME,
    RPCError,
    batch_error,
    batch_item_outcome,
    decode_object,
    encode_command,
    incomplete_status,
    valid_identity,
    valid_response_record,
)

log = logging.getLogger("fl_studio_mcp.bridge")

POLL_INTERVAL = 0.008
HEARTBEAT_MAX_AGE = 5.0
WAKE_PROBE_TIMEOUT = 0.20
WAKE_RETRY_INTERVAL = 0.10
AUTOMATION_WAKE_INTERVAL = 0.02
AUTOMATION_START_GRACE = 1.0  # arming settle time plus one heartbeat interval
IDLE_OBSERVATION_WINDOW = 1.25
# Only native operations verified not to change the project may run while a
# prior mutation has an unknown outcome. Unclassified actions fail closed.
_RECOVERY_READS = frozenset({
    "meta.ping", "meta.info", "meta.introspect", "project.metadata", "project.snapshot",
    "project.loadStatus", "project.changedFlag", "project.undoHistory", "project.version",
    "transport.status", "transport.length", "transport.recordingOptions",
    "patterns.count", "patterns.current", "patterns.list", "patterns.findByName",
    "channels.count", "channels.info", "channels.all", "channels.selected",
    "channels.getSwing", "mixer.count", "mixer.trackInfo", "mixer.allTracks",
    "mixer.fxSlots", "mixer.getEQ", "mixer.peaks", "mixer.snapshot", "mixer.checkpointTrack",
    "plugins.isValid", "plugins.name", "plugins.paramCount", "plugins.params",
    "plugins.getParam", "plugins.findParam", "plugins.listMixerTrack", "plugins.presetCount",
    "playlist.trackCount", "playlist.trackInfo", "playlist.allTracks", "playlist.listMarkers",
    "arrangement.current", "arrangement.selectionStatus", "arrangement.playTime",
    "ui.focusedWindow",
})
# These operations depend on dynamic native target checks and readback added
# in Batch 04. An older loaded controller must not silently accept them.
_NATIVE_VALIDATION_ACTIONS = frozenset({
    "channels.setStepParam", "channels.setGridBit", "channels.fillEachNSteps",
    "channels.setStepSequence", "channels.clearStepSequence", "channels.quickQuantize",
    "channels.routeToMixer", "mixer.linkChannelToTrack", "arrangement.setSelection", "arrangement.clearSelection",
    "channels.getStepSequence",
})
_UNRESOLVED_STATES = ("unknown", "partial")
_BLOCKING_STATES = ("pending", *_UNRESOLVED_STATES)
# FL's native pattern loop length limit in 16th-note steps: setPatternLength
# silently clamps above 512 (verified live 2026-12-28: a 768-step request left
# the pattern at 512). Longer arrangements need multiple patterns. (This bound
# is the pattern LOOP length, not the step-sequencer grid's 512 binary
# values — the two caps coincide numerically in 4/4 but are different things.)
MAX_PATTERN_STEPS = 512
# Window-navigation actions whose handlers cannot touch score, mixer or
# transport state: when FL itself answers with a definitive error ("Operation
# unsafe" while a dialog is up), the receipt finalizes as non-blocking
# "failed" instead of the write-class "unknown" that requires manual
# reconciliation (b17 incident 2026-12-27: one stuck ui.openPianoRoll receipt
# blocked every later write, including transport stop, for a remote session
# that has no CLI recovery). Callers re-verify selection after every open.
_UI_NAVIGATION_ACTIONS = frozenset({
    "ui.openPianoRoll", "ui.showWindow", "ui.scrollToChannel",
    # Picker overlay and browser navigation/selection are window-navigation
    # writes too (browserSelect even previews audio): a definitive FL error on
    # them must not strand a blocking receipt (same b17 wedge class, found in
    # the 2026-12-28 audit; none touch score/mixer/transport state).
    "ui.showPicker", "ui.browserNavigate", "ui.browserSelect",
})
_PIANO_ROLL_ACTION = "pianoroll.callback"
# Piano Roll reservation kinds (bounded: action names only, never parameters).
# "multi" marks a multi-action stage (e.g. clear + add_notes): recovery must
# never treat it as a single clear, so an empty readback cannot reconcile a
# partially applied stage.
_PIANO_ROLL_KINDS = frozenset({
    "add_notes", "import_notes", "add_chord", "clear", "delete_notes", "edit_notes",
    "quantize", "transpose", "humanize", "duplicate", "set_timeline_selection", "multi",
})
_OPERATION_STATES = ("pending", "dispatched", "acknowledged", "failed", "rejected", "reconciled",
                     "operator_acknowledged", "abandoned", "not_applied", *_UNRESOLVED_STATES)


def native_batch_status(actions: list[str | None], records: Any) -> str | None:
    """Identify incomplete native batches using the requested action at each index."""
    if not isinstance(records, list) or len(actions) != len(records):
        return "unknown" if any(name not in _RECOVERY_READS for name in actions) else None
    states = incomplete_status({"results": records}, batch=True)
    if batch_error(records) is None:
        return states
    completed_write = False
    uncertain_write = False
    for action, row in zip(actions, records):
        if action in _RECOVERY_READS:
            continue
        outcome = batch_item_outcome(row)
        if outcome == "returned" and action is not None:
            completed_write = True
        elif outcome not in ("rejected", "pending"):
            uncertain_write = True
    if completed_write:
        return "partial"
    return "unknown" if uncertain_write else states


def _check_pattern_length_result(params: dict, result: Any) -> Any:
    """Do not acknowledge a length change without matching native readback.

    FL's native setPatternLength clamps above 512 steps (verified live
    2026-12-28), so the readback bound matches the native step cap: a clamped write is refused as unverified instead of
    silently passing."""
    if isinstance(result, dict) and result.get("ok") is False:
        return result
    observed = result if isinstance(result, dict) else {}
    requested = observed.get("requested_steps")
    length = observed.get("length_steps")
    per_bar = observed.get("steps_per_bar")
    if params.get("steps") is not None:
        expected = params["steps"]
    elif params.get("beats") is not None:
        expected = round(params["beats"] * 4)
    elif _bounded_duration(per_bar, 2**31 - 1) and per_bar > 0:
        expected = round(params["bars"] * per_bar)
    else:
        expected = None
    if (observed.get("ok") is True
            and type(observed.get("index")) is int and observed["index"] == params["index"]
            and type(requested) is int and 1 <= requested <= MAX_PATTERN_STEPS
            and requested == expected and type(length) is int and length == requested):
        return result
    return {**observed, "ok": False, "status": "unknown",
            "error": "Pattern length readback did not verify the requested change"}


def _tempo_milli(value: Any) -> int | None:
    # The bridge writes an integer in thousandths of a BPM through the REC API.
    # Reject unsupported precision at the host dispatch boundary. Out-of-range and legacy
    # requests still support explicit local operator disposition.
    if type(value) in (int, float) and 10 <= value <= 522:
        milli = round(value * 1000)
        if value == milli / 1000:
            return milli
    return None


def parse_approved_tempos(raw: str) -> tuple[int, int]:
    """Parse an exact local millibpm pair without float normalization."""
    values = []
    for part in raw.split(","):
        match = re.fullmatch(r"([0-9]{1,3})(?:[.]([0-9]{1,32}))?", part.strip())
        if match is None:
            raise ValueError("Expected decimal BPM values at millibpm precision")
        fraction = match[2] or ""
        if any(c != "0" for c in fraction[3:]):
            raise ValueError("Expected decimal BPM values at millibpm precision")
        value = int(match[1]) * 1000 + int(fraction[:3].ljust(3, "0"))
        if not 10000 <= value <= 522000:
            raise ValueError("Expected BPM between 10 and 522")
        values.append(value)
    if len(values) != 2 or values[0] == values[1]:
        raise ValueError("Expected two distinct BPM values")
    return values[0], values[1]


def _mutation_revision(identity: dict, receipt: dict) -> str:
    """Opaque precondition, not an authorization or a client request identity."""
    data = json.dumps([identity, receipt], sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(data).hexdigest()


UNAVAILABLE = (
    "bridge unavailable: FL Studio not running or fLMCP Bridge script not enabled"
    " — see fl_ping / docs"
)

_request_lock = threading.Lock()
_workflow_identity: ContextVar[dict | None] = ContextVar("flmcp_workflow_identity", default=None)
# (actions, identity, approved tempos, expected revision, operator-bound)
_remote_policy: ContextVar[
    tuple[frozenset[str], dict | None, frozenset[int], str | None, bool] | None
] = ContextVar("flmcp_remote_policy", default=None)


@contextmanager
def restricted_native_scope(actions: frozenset[str], identity: dict | None, tempos: frozenset[int] = frozenset(),
                            *, expected_revision: str | None = None, operator_bound: bool = False):
    """Pin the operator-selected native allowlist and target for one remote call.

    `operator_bound` marks operator-mediated binding: API 45 cannot produce the
    native flag, so the remote profile checks its recorded project fingerprint on
    every call before any of these actions is dispatched.
    """
    marker = _remote_policy.set((actions, identity, tempos, expected_revision, operator_bound))
    try:
        yield
    finally:
        _remote_policy.reset(marker)


def current_workflow_identity() -> dict[str, Any] | None:
    """Return a copy of the controller/project pinned by this MCP workflow."""
    scope = _workflow_identity.get()
    identity = scope.get("identity") if scope is not None else None
    return dict(identity) if valid_identity(identity) else None


def _read_object(path: Path) -> dict[str, Any]:
    try:
        with path.open("rb") as stream:
            size = os.fstat(stream.fileno()).st_size
            if not 0 < size <= MAX_COMMAND_BYTES:
                return {}
            raw = stream.read(size + 1)
        if len(raw) != size:
            return {}
        return decode_object(raw)
    except (OSError, ValueError, RecursionError):
        return {}


def _explain(error: str) -> str:
    """Add the likely cause to FL's terse "Operation unsafe at current time"."""
    if "unsafe" not in error.lower():
        return error
    from .fl_windows import open_dialogs

    dialogs = open_dialogs()
    if dialogs:
        names = ", ".join(f"'{title}'" for title in dialogs)
        return f"{error} (FL is showing a dialog: {names}. Answer or close it in FL, then retry.)"
    return f"{error} (FL is busy, e.g. a dialog is open or a plugin is loading. Retry shortly.)"


def _blocking_receipt_error(recovery: dict) -> str:
    """The fail-closed notice for a stuck mutation receipt, with its reconcile paths."""
    rid = recovery.get("request_id", "?")
    action = recovery.get("action", "?")
    return ("Unresolved mutation request " + rid
            + f" ({action}); reconcile before another edit: run fl_reconnect("
            + f"acknowledge_request_id='{rid}') (automatic for tempo and Piano Roll receipts)"
            + " or flmcp recover locally")


def _bounded_duration(value: Any, maximum: float) -> bool:
    return type(value) in (int, float) and 0 <= value <= maximum


def _sleep_until(deadline: float, interval: float = POLL_INTERVAL) -> None:
    time.sleep(max(0.0, min(interval, deadline - time.monotonic())))


@contextmanager
def _process_lock(path: Path, deadline: float) -> Iterator[None]:
    # Never delete the lock file: waiters must lock the same file even if a
    # holder exits. Windows permits byte-range locking past end of file.
    with path.open("a+b") as lock_file:
        lock_file.seek(0)
        fd = lock_file.fileno()
        if os.name == "nt":
            import msvcrt

            def acquire() -> None:
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)

            def release() -> None:
                msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            def acquire() -> None:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)

            def release() -> None:
                fcntl.flock(fd, fcntl.LOCK_UN)

        while True:
            try:
                acquire()
                break
            except OSError as error:
                if error.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                    raise
                if time.monotonic() >= deadline:
                    raise TimeoutError("timed out waiting for the bridge lock") from error
                _sleep_until(deadline)
        try:
            yield
        finally:
            release()

@contextmanager
def audition_guard(timeout: float = 5.0) -> Iterator[None]:
    """Cross-process single flight for transport-mutating auditions.

    Auditions (mixer_listen, mixer_peak_watch, mixer_compare_masking) mutate
    transport state (play/stop/position/loop mode) and restore it afterward;
    two concurrent auditions from two server processes sharing one FL Studio
    instance interleave those restores into each other's measurement windows.
    The in-process middleware lock already serializes one server process; this
    byte-range lock (same never-delete idiom as _process_lock) extends the
    single flight across processes. Contention waits up to `timeout` seconds
    and then raises RPCError("audition", ...); a TimeoutError raised BY THE
    GUARDED BODY (e.g. a hung capture) passes through unchanged - only lock
    contention becomes the contention error.
    Not reentrant: an audition that starts another audition deadlocks until
    the wait deadline - no current path nests.
    """
    lock_path = paths.bridge_dir() / "audition.lock"
    deadline = time.monotonic() + max(0.0, float(timeout))
    with ExitStack() as stack:
        try:
            stack.enter_context(_process_lock(lock_path, deadline))
        except TimeoutError:
            raise RPCError(
                "audition",
                "another audition is already in progress (mixer_listen / peak_watch / "
                "compare_masking mutate transport); wait for it to finish") from None
        yield


@asynccontextmanager
async def workflow_scope(directory: Path, timeout: float = 30.0):
    """Serialize a whole MCP call, including its read/modify/readback sequence."""
    if not directory.is_dir():
        # Offline-only clients need not create FL's user-data directory.
        yield
        return
    lock = _process_lock(directory / "mcp_workflow.lock", time.monotonic() + timeout)
    with CancelScope(shield=True):
        await to_thread.run_sync(lock.__enter__)
    marker = _workflow_identity.set({})
    try:
        await checkpoint()  # Do not dispatch if cancellation occurred while waiting.
        yield
    finally:
        _workflow_identity.reset(marker)
        with CancelScope(shield=True):
            await to_thread.run_sync(lock.__exit__, None, None, None)


def _mutation_input_error(action, p):
    """Validate selected high-impact native mutation arguments before any edit."""
    if action == "transport.setRecordingOptions":
        optional = {"metronome", "countdown", "wait_for_input", "loop_record", "step_edit"}
        if set(p) - (optional | {"toggle_overdub"}):
            return "Unexpected recording option"
        if any(p.get(key) is not None and type(p[key]) is not bool for key in optional):
            return "Expected Boolean recording options or null"
        if "toggle_overdub" in p and type(p["toggle_overdub"]) is not bool:
            return "Expected Boolean toggle_overdub"
    if action in ("patterns.select", "patterns.rename", "patterns.setColor", "patterns.clear", "patterns.delete"):
        if type(p.get("index")) is not int or p["index"] < 1:
            return "Expected an explicit positive integer pattern index"
    if action == "patterns.setLength":
        if type(p.get("index")) is not int or not 1 <= p["index"] <= 2**31 - 1:
            return "Expected an explicit positive integer pattern index"
        units = [key for key in ("bars", "beats", "steps") if p.get(key) is not None]
        if len(units) != 1 or set(p) - {"index", "bars", "beats", "steps"}:
            return "Give exactly one of bars, beats or steps"
        unit = units[0]
        value = p[unit]
        if unit == "steps":
            if type(value) is not int or not 1 <= value <= MAX_PATTERN_STEPS:
                return ("Expected a positive integer step count within 1..512 (FL's "
                        "native pattern loop length limit; longer arrangements need "
                        "multiple patterns)")
        # Bars depend on the live meter; only the native controller can
        # convert them to steps and enforce the 512-step cap before mutation.
        elif (not _bounded_duration(value, 2**31 - 1 if unit == "bars"
                                    else MAX_PATTERN_STEPS // 4) or value == 0):
            return "Expected a positive finite numeric length within the supported range"
        elif unit == "beats" and round(value * 4) < 1:
            return "Length must convert to at least one step"
    if action in ("patterns.rename", "channels.setName", "mixer.setName", "playlist.setTrackName"):
        if not isinstance(p.get("name"), str):
            return "Expected an explicit string name"
        if action != "patterns.rename":
            key = "index" if action == "channels.setName" else "track"
            if type(p.get(key)) is not int or p[key] < (1 if action == "playlist.setTrackName" else 0):
                return "Expected an explicit integer target index"
    if action in ("channels.getStepParams", "channels.setStepParam", "channels.fillEachNSteps",
                  "channels.getGridBit", "channels.setGridBit", "channels.getStepSequence",
                  "channels.setStepSequence", "channels.clearStepSequence", "channels.quickQuantize"):
        if type(p.get("index")) is not int or not 0 <= p["index"] <= 2**31 - 1:
            return "Expected a nonnegative integer channel index"
        allowed = {
            "channels.getStepParams": {"index", "step"},
            "channels.setStepParam": {"index", "step", "param", "value"},
            "channels.fillEachNSteps": {"index", "interval"},
            "channels.getGridBit": {"index", "position"},
            "channels.setGridBit": {"index", "position", "value"},
            "channels.getStepSequence": {"index", "pattern"},
            "channels.setStepSequence": {"index", "pattern", "steps"},
            "channels.clearStepSequence": {"index", "pattern"},
            "channels.quickQuantize": {"index"},
        }
        if set(p) - allowed[action]:
            return "Unexpected step operation argument"
        pattern = p.get("pattern")
        if pattern is not None and (type(pattern) is not int or not 1 <= pattern <= 2**31 - 1):
            return "Expected a positive integer pattern index"
        if action in ("channels.getStepParams", "channels.setStepParam", "channels.getGridBit", "channels.setGridBit"):
            key = "step" if action.endswith("StepParam") or action.endswith("StepParams") else "position"
            if type(p.get(key)) is not int or not 0 <= p[key] < 512:
                return "Expected integer step index 0..511"
        if action == "channels.setGridBit" and type(p.get("value")) is not bool:
            return "Expected an explicit Boolean grid value"
        if action == "channels.fillEachNSteps":
            if type(p.get("interval")) is not int or not 1 <= p["interval"] <= 512:
                return "Expected integer interval 1..512"
        if action == "channels.setStepSequence":
            steps = p.get("steps")
            if (not isinstance(steps, list) or not 1 <= len(steps) <= 512
                    or any(type(v) is not int or v not in (0, 1) for v in steps)):
                return "Expected 1..512 binary integer step values"
        if action == "channels.setStepParam":
            limits = {"pitch": 127, "velocity": 127, "release": 127, "pan": 127,
                      "mod_x": 127, "mod_y": 127, "fine_pitch": 240, "repeat": 14,
                      "shift": 32767 // 4}
            key = p.get("param")
            value = p.get("value")
            if (not isinstance(key, str) or key not in limits or type(value) is not int
                    or not 0 <= value <= limits[key]):
                return "Invalid step parameter or integer value"
    if action == "arrangement.setSelection":
        if "start_tick" in p or "end_tick" in p:
            start, end = p.get("start_tick"), p.get("end_tick")
            if (set(p) != {"start_tick", "end_tick"} or type(start) is not int
                    or type(end) is not int or not 0 <= start < end <= 2**31 - 1):
                return "Expected one explicit integer tick range"
        else:
            start, end = p.get("start_bar"), p.get("end_bar")
            if (set(p) != {"start_bar", "end_bar"} or type(start) not in (int, float)
                    or type(end) not in (int, float) or not 1 <= start < end <= 2**31 - 1):
                return "Expected one finite increasing 1-based bar range"
    if action == "mixer.linkChannelToTrack":
        if any(type(p.get(key)) is not int or not 0 <= p[key] <= 2**31 - 1 for key in ("channel", "track")):
            return "Expected explicit nonnegative integer channel and mixer track"
        if type(p.get("select", False)) is not bool or not isinstance(p.get("mode", "replace"), str):
            return "Invalid mixer link arguments"
    if action == "channels.routeToMixer":
        if any(type(p.get(key)) is not int or p[key] < 0 for key in ("index", "mixer_track")):
            return "Expected explicit nonnegative integer channel and mixer track indices"
        if p.get("expected_name") is not None and not isinstance(p["expected_name"], str):
            return "Expected an explicit string channel name"
    if action == "patterns.setColor" and type(p.get("color")) not in (str, int, list, tuple):
        return "Invalid color: expected an explicit color"
    if action == "playlist.addMarker":
        pos = p.get("position_bars")
        if type(pos) not in (int, float) or not 0 <= pos <= 2147483647:
            return "Expected a finite nonnegative marker position"
        if not isinstance(p.get("name", ""), str):
            return "Expected a string marker name"
    if action in ("plugins.setParam", "plugins.setParamValue"):
        if (p.get("location", "channel") not in ("channel", "mixer")
                or type(p.get("index")) is not int or p["index"] < 0
                or type(p.get("param")) is not int or p["param"] < 0
                or type(p.get("slot", -1)) is not int or p.get("slot", -1) < -1
                or (p.get("location") == "mixer" and p.get("slot", -1) < 0)):
            return "Expected explicit integer plugin target and valid location"
        if action == "plugins.setParam":
            value = p.get("value")
            if type(value) not in (int, float) or not 0 <= value <= 1:
                return "Expected a finite normalized plugin value from 0 to 1"
    if action == "mixer.setSlot":
        if any(type(p.get(key)) is not int or p[key] < 0 for key in ("track", "slot")):
            return "Expected explicit nonnegative integer track and slot"
        if p.get("enabled") is not None and type(p["enabled"]) is not bool:
            return "Expected Boolean slot enabled state"
        mix = p.get("mix")
        if mix is not None and (type(mix) not in (int, float)
                                or not -float("inf") < mix < float("inf")):
            return "Expected a finite numeric slot mix"
    if action == "transport.jog":
        # One native call per step runs inside FL's callback thread; raw/batch
        # callers bypass the typed tool's bound, so mirror it here (audit).
        if type(p.get("steps")) is not int or isinstance(p["steps"], bool) \
                or not -512 <= p["steps"] <= 512:
            return "Expected an integer step count within ±512"
    if action in ("channels.solo", "channels.mute"):
        # A raw/batch solo/mute without its index dies on KeyError inside the
        # controller and wedges the mutation path (audit advisory).
        index = p.get("index")
        if type(index) is not int or isinstance(index, bool) or index < 0:
            return "Expected a nonnegative integer channel index"
    if action == "playlist.addMarker":
        position = p.get("position_bars")
        if type(position) not in (int, float) or isinstance(position, bool) \
                or position != position or position < 0 or position == float("inf"):
            return "Expected a finite nonnegative position in bars"
        beats = p.get("beats_per_bar", 4)
        if type(beats) not in (int, float) or isinstance(beats, bool) \
                or beats != beats or not 0.5 <= beats <= 32 or beats == float("inf"):
            return "Expected quarter-notes per bar between 0.5 and 32"
    if action == "playlist.deleteSelectedClip":
        # Range validation before dispatch: the handler refuses empty ranges,
        # but raw/batch callers get the same guarantee client-side (audit).
        track = p.get("track")
        if type(track) is not int or isinstance(track, bool) or track < 1:
            return "Expected a 1-based playlist track"
        start, end = p.get("start_bar"), p.get("end_bar")
        for key, value in (("start_bar", start), ("end_bar", end)):
            if type(value) not in (int, float) or isinstance(value, bool) \
                    or value != value or value < 1 or value == float("inf"):
                return f"Expected a finite numeric {key} >= 1"
        if start >= end:
            return "Expected start_bar < end_bar"
    numeric_required = {"channels.setSwing": ("amount", None),
                        "channels.setPitch": ("semitones", "index"),
                        "channels.setVolume": ("volume", "index"),
                        "mixer.setVolume": ("volume", "track")}
    if action in numeric_required:
        # Raw/batch calls that omit these keys die on KeyError inside the
        # controller and wedge the mutation path on an 'unknown' receipt.
        value_key, index_key = numeric_required[action]
        value = p.get(value_key)
        if type(value) not in (int, float) or isinstance(value, bool) \
                or value != value or value in (float("inf"), float("-inf")):
            return f"Expected a finite numeric {value_key}"
        if index_key is not None:
            index = p.get(index_key)
            if type(index) is not int or isinstance(index, bool) or index < 0:
                return f"Expected a nonnegative integer {index_key}"
    return None


def _mutation_receipt_state(result: Any) -> str | None:
    """Receipt state for one tracked-mutation result.

    `incomplete_status` covers the explicit blocking markers; on top of it, a
    result that is not ok is either a zero-action refusal (unchanged marker:
    nothing was applied, so the receipt must not block other writers) or a
    genuinely uncertain applied mutation ('unknown', which blocks until an
    operator reconciles it).
    """
    state = incomplete_status(result)
    if state is None and isinstance(result, dict) and result.get("ok", True) is not True:
        if result.get("unchanged") is True:
            return "rejected"
        return "unknown"
    return state


def _check_action_policy(actions) -> None:
    """Restrict exact canonical native RPC names before publishing any batch."""
    disabled = {name.strip().casefold() for name in
                os.environ.get("FLMCP_DISABLE_ACTIONS", "").split(",") if name.strip()}
    for action, params in actions:
        if not isinstance(action, str) or not action:
            raise ValueError("Expected a non-empty native action name")
        policy = _remote_policy.get()
        if policy is not None and action not in policy[0]:
            raise RPCError(action, "Native action excluded from remote profile")
        if action.casefold() in disabled:
            raise RPCError(action, "native action disabled by FLMCP_DISABLE_ACTIONS")
        if not isinstance(params, dict):
            raise RPCError(action, "Expected an object of native arguments")
        if policy is not None:
            if action == "transport.setTempo":
                expected = params.get("expected_tempo_milli")
                desired = _tempo_milli(params.get("bpm"))
                if (set(params) != {"bpm", "expected_tempo_milli"} or type(expected) is not int
                        or expected == desired or {expected, desired} != policy[2]):
                    raise RPCError(action, "Tempo transition excluded from remote profile")
            elif params:
                raise RPCError(action, "Unexpected remote native arguments")
        invalid = _mutation_input_error(action, params)
        if invalid:
            raise RPCError(action, invalid)
        if action == "transport.setTempo" and _tempo_milli(params.get("bpm")) is None:
            raise RPCError(action, "Expected numeric BPM between 10 and 522 at millibpm precision")
        if action == "transport.setLoopMode" and params.get("mode") not in ("song", "pattern"):
            raise RPCError(action, "Expected song or pattern mode")
        if action == "transport.setPosition" and (
                params.get("unit", "bars") not in ("bars", "seconds", "ticks")
                or not _bounded_duration(params.get("position"), 2147483647)):
            raise RPCError(action, "Expected finite nonnegative position in bars, seconds or ticks")
        if action == "transport.setTimeSignature":
            num, den = params.get("numerator"), params.get("denominator")
            if type(num) is not int or type(den) is not int or not 1 <= num <= 32 or den not in (1, 2, 4, 8, 16, 32):
                raise RPCError(action, "Expected integer numerator 1..32 and power-of-two denominator 1..32")


def _try_wake(sender: Callable[[], bool] | None) -> None:
    if sender is not None:
        try:
            sender()
        except OSError:
            log.debug("MIDI wake failed", exc_info=True)


class BridgeClient:
    def __init__(self, timeout: float | None = None, *, bridge_dir: str | Path | None = None):
        self.timeout = float(os.environ.get("FLMCP_TIMEOUT", "10") if timeout is None else timeout)
        if not math.isfinite(self.timeout) or self.timeout <= 0:
            raise ValueError("FLMCP_TIMEOUT must be a positive, finite number of seconds")
        self.bridge_dir = Path(bridge_dir) if bridge_dir is not None else paths.bridge_dir()
        self.command_file = self.bridge_dir / COMMAND_NAME
        self.response_file = self.bridge_dir / RESPONSE_NAME
        self.heartbeat_file = self.bridge_dir / HEARTBEAT_NAME
        self.operation_file = self.bridge_dir / "mcp_operation.json"
        self._last_id = 0
        self._pump_lock = threading.Lock()
        self._pump_until = 0.0
        self._pump_limit = 0.0
        self._pumping = False

    @cached_property
    def _wake_sender(self) -> Callable[[], bool] | None:
        return find_wake_sender()

    def prepare_wake(self) -> None:
        """Publish the virtual MIDI source before FL receives any tool calls."""
        self._wake_sender

    def close(self) -> None:
        """Release any virtual source and reset MIDI discovery."""
        with _request_lock:
            sender = self.__dict__.pop("_wake_sender", None)
            if isinstance(sender, CoreMidiVirtualSource):
                sender.close()

    def reconnect(self) -> None:
        """Rediscover external ports without dropping FL's virtual MIDI input."""
        with _request_lock:
            if not isinstance(self.__dict__.get("_wake_sender"), CoreMidiVirtualSource):
                self.__dict__.pop("_wake_sender", None)
            # Keep the request high-water mark. Health is read fresh on the next ping.

    def _fresh_heartbeat(self) -> dict[str, Any]:
        heartbeat = _read_object(self.heartbeat_file)
        if not heartbeat:
            # The controller rewrites the heartbeat in place, so a read can
            # collide with that write and see a torn file; one short retry
            # avoids a spurious "bridge unavailable" (audit finding).
            time.sleep(0.02)
            heartbeat = _read_object(self.heartbeat_file)
        ts = heartbeat.get("ts")
        now = time.time()
        if (
            type(heartbeat.get("protocol")) is int
            and heartbeat["protocol"] == PROTOCOL
            and heartbeat.get("bridge_version") == __version__
            and valid_identity(heartbeat.get("identity"))
            and isinstance(heartbeat.get("project_state"), str)
            and heartbeat["project_state"] in {"ready", "loading", "error"}
            and type(heartbeat.get("pid")) is int and 0 < heartbeat["pid"] < 2**32
            and type(ts) in (int, float)
            and ts > 0
            and now - HEARTBEAT_MAX_AGE <= ts <= now + HEARTBEAT_MAX_AGE
        ):
            return heartbeat
        return {}

    def is_connected(self) -> bool:
        from .fl_windows import controller_window_conflict

        heartbeat = self._fresh_heartbeat()
        return bool(heartbeat and controller_window_conflict(heartbeat["pid"]) is None)

    def _require_heartbeat(self, action: str, deadline: float) -> dict[str, Any]:
        from .fl_windows import controller_window_conflict

        heartbeat = self._fresh_heartbeat()
        if heartbeat:
            conflict = controller_window_conflict(heartbeat["pid"])
            if conflict:
                raise RPCError(action, conflict)
            return heartbeat

        # A wake-only controller cannot refresh its heartbeat between calls.
        # Probe before writing anything so a dead controller leaves no queued edit.
        sender = self._wake_sender
        if sender is not None:
            probe_deadline = min(deadline, time.monotonic() + WAKE_PROBE_TIMEOUT)
            next_wake = 0.0
            while time.monotonic() < probe_deadline:
                now = time.monotonic()
                if now >= next_wake:
                    _try_wake(sender)
                    next_wake = now + WAKE_RETRY_INTERVAL
                heartbeat = self._fresh_heartbeat()
                if heartbeat:
                    conflict = controller_window_conflict(heartbeat["pid"])
                    if conflict:
                        raise RPCError(action, conflict)
                    return heartbeat
                _sleep_until(probe_deadline)
        raise RPCError(action, UNAVAILABLE)

    def _next_id(self, heartbeat: dict[str, Any], *, after: int = 0) -> int:
        # Read the shared high-water marks under the cross-process lock. This
        # also handles clock rollback between calls or MCP process restarts.
        seen_ids = (
            heartbeat.get("last_id"),
            _read_object(self.command_file).get("id"),
            _read_object(self.response_file).get("id"),
            self._last_id, after,
        )
        self._last_id = max(time.time_ns(), max(i for i in seen_ids if type(i) is int) + 1)
        return self._last_id

    def _write_command(self, body: bytes, deadline: float) -> None:
        self._write_wire(self.command_file, body, deadline)

    def _write_wire(self, target: Path, body: bytes, deadline: float, *, durable=False) -> None:
        deadline = min(deadline, time.monotonic() + 1.5)
        temporary = None
        try:
            with NamedTemporaryFile(dir=self.bridge_dir, prefix=target.stem + ".", suffix=".tmp",
                                    delete=False) as output:
                temporary = Path(output.name)
                output.write(body)
                if durable:
                    output.flush()
                    os.fsync(output.fileno())
            while True:
                try:
                    os.replace(temporary, target)
                    return
                except PermissionError:
                    # Windows can deny replace while the controller has the file open.
                    if time.monotonic() >= deadline:
                        raise
                    _sleep_until(deadline)
        finally:
            if temporary is not None:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    log.debug("could not remove bridge temporary file", exc_info=True)

    def recovery_status(self) -> dict[str, Any]:
        """Read the latest local native-mutation receipt; never dispatch or replay."""
        if not os.path.lexists(self.operation_file):
            return {"status": "none"}
        record = _read_object(self.operation_file)
        rid = record.get("request_id")
        if (type(record.get("protocol")) is not int or record["protocol"] != PROTOCOL
                or not isinstance(rid, str) or re.fullmatch(r"[1-9][0-9]{0,31}", rid) is None
                or not valid_identity(record.get("identity"))
                or record.get("status") not in _OPERATION_STATES
                or not isinstance(record.get("action"), str)
                or type(record.get("batch_count")) is not int
                or not -1 <= record["batch_count"] <= MAX_BATCH_ACTIONS):
            return {"status": "invalid", "error": "Unreadable or incompatible mutation receipt"}
        result = {key: record[key] for key in (
            "protocol", "request_id", "identity", "status", "action", "batch_count"
        )} | ({"receipt_observed": True} if record.get("receipt_observed") is True else {})
        expected = record.get("expected_tempo_milli")
        if (record["action"] == "transport.setTempo" and record["batch_count"] == -1
                and type(expected) is int and 10000 <= expected <= 522000):
            result["expected_tempo_milli"] = expected
        if record["action"] == _PIANO_ROLL_ACTION:
            target = record.get("target")
            if (not isinstance(target, dict) or set(target) != {"channel", "pattern"}
                    or type(target["channel"]) is not int or target["channel"] < 0
                    or type(target["pattern"]) is not int or target["pattern"] < 1):
                return {"status": "invalid", "error": "Unreadable Piano Roll mutation target"}
            result["target"] = target
            kind = record.get("kind")
            if kind in _PIANO_ROLL_KINDS:
                result["kind"] = kind
            pre = record.get("pre_state")
            if (isinstance(pre, dict) and isinstance(pre.get("digest"), str)
                    and type(pre.get("note_count")) is int and type(pre.get("ppq")) is int):
                result["pre_state"] = {key: pre[key] for key in
                                       ("digest", "note_count", "ppq", "quarters_per_bar")
                                       if key in pre}
        proof_id = record.get("readback_request_id")
        proof_identity = record.get("disposition_identity")
        if (isinstance(proof_id, str) and re.fullmatch(r"[1-9][0-9]{0,31}", proof_id)
                and int(proof_id) > int(rid) and valid_identity(proof_identity)):
            result.update(readback_request_id=proof_id, disposition_identity=proof_identity)
        digest = record.get("readback_state_digest")
        if isinstance(digest, str):
            result["readback_state_digest"] = digest
        source = record.get("readback_source")
        if isinstance(source, str):
            result["readback_source"] = source
        note_count = record.get("readback_note_count")
        if type(note_count) is int:
            result["readback_note_count"] = note_count
        return result

    def _persist_operation(self, record, status, deadline):
        updated = {**record, "status": status}
        self._write_wire(self.operation_file, json.dumps(updated, allow_nan=False).encode("utf-8"),
                         deadline, durable=True)
        record.update(updated)

    @contextmanager
    def _operation_lock(self, action, deadline):
        if not _request_lock.acquire(timeout=max(0, deadline - time.monotonic())):
            raise RPCError(action, "Timed out waiting for the bridge lock")
        try:
            with _process_lock(self.bridge_dir / LOCK_NAME, deadline):
                yield
        finally:
            _request_lock.release()

    def reserve_piano_roll(self, identity, target, *, pre=None, kind=None) -> dict[str, Any]:
        """Reserve the shared mutation slot before publishing a GUI callback.

        ``pre`` carries the digest-only pre-state snapshot captured by the file
        bridge before dispatch; it is the evidence automatic receipt recovery
        compares against. ``kind`` is the bounded staged action name.
        """
        if _remote_policy.get() is not None:
            raise RPCError(_PIANO_ROLL_ACTION, "Piano Roll excluded from remote profile")
        deadline = time.monotonic() + self.timeout
        with self._operation_lock(_PIANO_ROLL_ACTION, deadline):
            previous = self._prepare_recovery(deadline)
            if previous["status"] in _BLOCKING_STATES:
                raise RPCError(_PIANO_ROLL_ACTION, _blocking_receipt_error(previous))
            heartbeat = self._require_heartbeat(_PIANO_ROLL_ACTION, deadline)
            if heartbeat["identity"] != identity or heartbeat["project_state"] != "ready":
                raise RPCError(_PIANO_ROLL_ACTION, "Controller/project changed before score dispatch")
            request_id = self._next_id(heartbeat, after=int(previous.get("request_id", "0")))
            record = {"protocol": PROTOCOL, "request_id": str(request_id), "identity": identity,
                      "action": _PIANO_ROLL_ACTION, "batch_count": -1, "target": target}
            if kind in _PIANO_ROLL_KINDS:
                record["kind"] = kind
            if (isinstance(pre, dict) and isinstance(pre.get("digest"), str)
                    and type(pre.get("note_count")) is int and type(pre.get("ppq")) is int):
                bars = pre.get("quarters_per_bar")
                record["pre_state"] = {"digest": pre["digest"], "note_count": pre["note_count"],
                                       "ppq": pre["ppq"],
                                       "quarters_per_bar": bars if type(bars) in (int, float) else None}
            self._persist_operation(record, "pending", deadline)
            return record

    def finish_piano_roll(self, record, status) -> None:
        """Record the outcome only while this callback owns the shared slot."""
        if _remote_policy.get() is not None:
            raise RPCError(_PIANO_ROLL_ACTION, "Piano Roll excluded from remote profile")
        deadline = time.monotonic() + self.timeout
        with self._operation_lock(_PIANO_ROLL_ACTION, deadline):
            if record.get("status") != "pending" or self.recovery_status() != record:
                raise RPCError(_PIANO_ROLL_ACTION, "Piano Roll recovery reservation changed")
            self._persist_operation(record, status, deadline)

    def audition_guard(self, timeout: float = 5.0):
        """Cross-process single flight for transport-mutating auditions."""
        return audition_guard(timeout)

    def _prepare_recovery(self, deadline):
        """Under the command lock, neutralize an abandoned unconsumed request."""
        record = self.recovery_status()
        if record["status"] == "invalid":
            raise RPCError("recovery", record["error"])
        # Older clients treated an asynchronous Save dispatch as terminal.
        # It is not proof of persistence. Retain the original request identity.
        if record.get("action") == "project.save" and record["status"] == "dispatched":
            self._persist_operation(record, "unknown", deadline)
        if record["status"] not in _BLOCKING_STATES or record["action"] == _PIANO_ROLL_ACTION:
            return record
        rid = int(record["request_id"])
        identity = record["identity"]
        response = _read_object(self.response_file)
        observed_before = record.get("receipt_observed") is True
        if (type(response.get("id")) is int and response["id"] == rid and response.get("identity") == identity
                and response.get("protocol") == PROTOCOL):
            if record["batch_count"] == -1:
                valid = valid_response_record(response)
            else:
                rows = response.get("results")
                valid = (response.get("ok") is True and isinstance(rows, list)
                         and len(rows) == record["batch_count"]
                         and all(valid_response_record(row) for row in rows))
            if valid:
                record["receipt_observed"] = True
        command = _read_object(self.command_file)
        if not command and os.path.lexists(self.command_file):
            raise RPCError("recovery", "Cannot inspect the previously published command")
        if (type(command.get("id")) is int and command["id"] == rid and command.get("identity") == identity
                and command.get("batch") != []):
            self._write_command(encode_command(rid, {"batch": []}, identity=identity), deadline)
        # Receipt publication is not proof of the intended native postcondition.
        # A caller that lost its response must reconcile before another mutation.
        if record["status"] == "pending" or (record.get("receipt_observed") is True and not observed_before):
            state = "unknown" if record["status"] == "pending" else record["status"]
            self._persist_operation(record, state, deadline)
        return record

    def finish_verified_save(self, request_id: str, path: Path, before_digest: str,
                             *, live_fingerprint: dict[str, Any] | None = None) -> dict[str, Any]:
        """Complete only the exact Save receipt after fresh, bound disk verification."""
        if _remote_policy.get() is not None:
            raise RPCError("project.save", "Save excluded from remote profile")
        from . import fl_windows, flp_parser, flp_transaction

        deadline = time.monotonic() + self.timeout
        with self._operation_lock("project.save", deadline):
            record = self._prepare_recovery(deadline)
            if (record.get("action") != "project.save" or record.get("status") != "unknown"
                    or record.get("request_id") != request_id or record.get("batch_count") != -1):
                raise RPCError("project.save", "Save recovery receipt changed")
            heartbeat = self._require_heartbeat("project.save", deadline)
            identity = record["identity"]
            if heartbeat["identity"] != identity or heartbeat["project_state"] != "ready":
                raise RPCError("project.save", "Controller/project changed during Save")
            # Same resolution basis as the dispatch: a project opened from FL's
            # command line never enters FL's recent list (observed live
            # 2026-12-27), so post-save verification needs the same launch
            # arguments the dispatch resolved with. Read once; both passes reuse it.
            launch_args = fl_windows.fl_command_line_projects(heartbeat["pid"])
            def verify_path():
                title = fl_windows.fl_main_window_title(expected_pid=heartbeat["pid"])
                # An extension-less title stays resolvable after the save only
                # with the live fingerprint (live P1, audit round 2, 2026-12-23).
                current = (flp_transaction.resolve_live_project_path(
                    window_title=title, live_fingerprint=live_fingerprint,
                    launch_args=launch_args)
                    if title else {})
                if current.get("ok") is not True or Path(current["path"]) != path:
                    raise RPCError("project.save", "Saved destination is no longer verified")
            verify_path()
            _check_action_policy((("project.changedFlag", {}),))
            probe_id = self._next_id(heartbeat, after=int(request_id))
            self._write_command(encode_command(probe_id, {"action": "project.changedFlag"}, identity=identity), deadline)
            response = self._wait_for_response("project.changedFlag", probe_id, deadline, identity)
            result = response.get("result")
            if (not valid_response_record(response) or response["ok"] is not True
                    or not isinstance(result, dict) or type(result.get("flag")) is not int or result["flag"] != 0):
                raise RPCError("project.save", "Fresh native dirty-flag readback did not establish persistence")
            after = flp_transaction._sha256_file(path)
            if after == before_digest or flp_parser.inspect_flp(path).get("ok") is not True:
                raise RPCError("project.save", "Save file bytes or structure could not be verified")
            verify_path()
            if (flp_transaction._sha256_file(path) != after
                    or self._require_heartbeat("project.save", deadline)["identity"] != identity):
                raise RPCError("project.save", "Destination or generation changed during verification")
            record.update(readback_request_id=str(probe_id), disposition_identity=identity)
            self._persist_operation(record, "reconciled", deadline)
            return {"ok": True, "status": "saved", "path": str(path), "sha256": after, "verified": True}

    def acknowledge_recovery(self, request_id: str, *, operator_disposition: str | None = None) -> dict[str, Any]:
        """Verify a native postcondition, or record a local operator's disposition."""
        if _remote_policy.get() is not None:
            raise RPCError("recovery", "Receipt disposition excluded from remote profile")
        if operator_disposition not in (None, "operator_acknowledged", "abandoned"):
            raise ValueError("Invalid operator disposition")
        from .file_bridge import piano_roll_recovery_guard

        # Operator dispositions and automatic Piano Roll verification both run
        # Piano Roll scripts, so both hold the request-queue lock for the whole
        # recovery. The guard is reentrant with stage_and_run and preserves the
        # codebase-wide lock order (queue lock -> bridge _request_lock).
        if operator_disposition is not None or (
                self.recovery_status().get("action") == _PIANO_ROLL_ACTION):
            with piano_roll_recovery_guard(self.timeout):
                return self._acknowledge_recovery(request_id, operator_disposition)
        return self._acknowledge_recovery(request_id, None)

    def _acknowledge_recovery(self, request_id, operator_disposition):
        deadline = time.monotonic() + self.timeout
        if not _request_lock.acquire(timeout=self.timeout):
            raise RPCError("recovery", "Timed out waiting for the bridge lock")
        try:
            with _process_lock(self.bridge_dir / LOCK_NAME, deadline):
                record = self._prepare_recovery(deadline)
                if record["status"] not in _BLOCKING_STATES or record["request_id"] != request_id:
                    raise ValueError("Request ID does not match the unresolved mutation receipt")
                heartbeat = self._require_heartbeat("recovery", deadline)
                identity = heartbeat["identity"]
                same_target = identity == record["identity"]
                if operator_disposition == "abandoned" and same_target:
                    raise RPCError("recovery", "Abandonment requires a different controller or project generation")
                if operator_disposition != "abandoned" and not same_target:
                    raise RPCError("recovery", "Controller/project generation differs from the unresolved request")
                if heartbeat["project_state"] != "ready":
                    raise RPCError("recovery", "Wait for the project to become ready")
                expected = record.get("expected_tempo_milli")
                piano_roll = record["action"] == _PIANO_ROLL_ACTION
                if operator_disposition is None and expected is None and not piano_roll:
                    raise RPCError("recovery", "No automatic readback for this request; use local operator recovery after inspecting native state")
                if piano_roll:
                    from .file_bridge import neutralize_piano_roll_request

                    neutralize_piano_roll_request(request_id, record["identity"])
                # Operator dispositions and automatic Piano Roll verification
                # need fresh idle-transport evidence, not merely proof that the
                # controller answered a ping; the tempo path verifies by
                # matching the intended BPM instead.
                action = "transport.status"
                _check_action_policy(((action, {}),))
                probe_id = self._next_id(heartbeat, after=int(request_id))
                self._write_command(encode_command(probe_id, {"action": action}, identity=identity), deadline)
                response = self._wait_for_response(action, probe_id, deadline, identity)
                result = response.get("result")
                require_idle = operator_disposition is not None or piano_roll
                if (not valid_response_record(response) or not response["ok"] or not isinstance(result, dict)
                        or result.get("ok", True) is not True or incomplete_status(result) is not None
                        or (operator_disposition is None and not piano_roll
                            and _tempo_milli(result.get("bpm")) != expected)
                        or (require_idle and (result.get("is_playing") is not False
                                              or result.get("is_recording") is not False))):
                    raise RPCError("recovery", "Fresh native readback did not verify the required state")
                if self._require_heartbeat("recovery", deadline)["identity"] != identity:
                    raise RPCError("recovery", "Controller/project generation changed during readback")
                record.update(readback_request_id=str(probe_id), disposition_identity=identity)
                if piano_roll and operator_disposition is None:
                    status, evidence = self._verify_piano_roll_receipt(record, identity, deadline)
                    if self._require_heartbeat("recovery", deadline)["identity"] != identity:
                        raise RPCError("recovery", "Controller/project generation changed during readback")
                    record.update(evidence)
                    self._persist_operation(record, status, deadline)
                    return record
                self._persist_operation(record, operator_disposition or "reconciled", deadline)
                return record
        finally:
            _request_lock.release()

    def _verify_piano_roll_receipt(self, record, identity, deadline):
        """Resolve a lost-callback Piano Roll receipt from independent evidence.

        Step 1 accepts a late native receipt (the mutation may have completed
        after the client stopped waiting). Step 2 compares an untargeted export
        against the reservation's pre-state digest: identical content proves
        the request never took effect ("not_applied"), and a clear whose target
        now reads empty reconciles even without a pre-state. Anything else
        stays blocked with a specific reason - the fail-closed default.
        """
        from .file_bridge import (_valid_receipt, export_piano_roll_state,
                                  piano_roll_state_digest, read_state)

        late = read_state()
        if (_valid_receipt(late, record["request_id"])
                and late.get("target") == record.get("target")
                and late.get("identity") == record["identity"]
                and type(late.get("pid")) is int):
            evidence = {"readback_source": "piano_roll_state",
                        "readback_note_count": late["noteCount"]}
            if not late["errors"] and late.get("completed_actions") == late.get("action_count"):
                return "reconciled", evidence
            if late.get("rejected_before_execution") is True and late.get("completed_actions") == 0:
                return "rejected", evidence
            if late.get("completed_actions"):
                return "partial", evidence
        pre = record.get("pre_state")
        if not isinstance(pre, dict) and record.get("kind") != "clear":
            raise RPCError("recovery",
                           "No automatic readback for this request; use local operator "
                           "recovery after inspecting native state")
        target = record.get("target") or {}
        action = "project.metadata"
        _check_action_policy(((action, {}),))
        probe_id = self._next_id(self._require_heartbeat("recovery", deadline),
                                 after=int(record["readback_request_id"]))
        self._write_command(encode_command(probe_id, {"action": action}, identity=identity), deadline)
        response = self._wait_for_response(action, probe_id, deadline, identity)
        observed = response.get("result")
        if (not valid_response_record(response) or not response["ok"] or not isinstance(observed, dict)
                or observed.get("ok", True) is not True or incomplete_status(observed) is not None
                or observed.get("selected_channel") != target.get("channel")
                or observed.get("selected_pattern") != target.get("pattern")):
            raise RPCError("recovery",
                           "Selection no longer matches the recorded Piano Roll target; "
                           "inspect the Piano Roll and use local operator recovery")
        exported = export_piano_roll_state()
        if not exported:
            raise RPCError("recovery",
                           "Readback export failed: no state from the Piano Roll script; "
                           "use local operator recovery")
        digest = piano_roll_state_digest(exported)
        if digest is None:
            raise RPCError("recovery", "Readback export was invalid; refusing to resolve the receipt")
        def _late_receipt() -> bool:
            # Transposed-stall check: a callback that lands AFTER the stability
            # proof voids the "never applied" proof exactly like one landing
            # before it. Re-running recovery resolves deterministically from
            # the receipt itself (step 1 above).
            final = read_state()
            return bool(_valid_receipt(final, record["request_id"])
                        and final.get("target") == record.get("target")
                        and final.get("identity") == record["identity"]
                        and type(final.get("pid")) is int)

        if isinstance(pre, dict):
            if (digest == pre["digest"]
                    and exported.get("ppq") == pre.get("ppq")
                    and exported.get("quarters_per_bar") == pre.get("quarters_per_bar")):
                # Stability re-export: a callback stalled mid-flight could have
                # landed between the reservation and the first export. The
                # score must still read as untouched a beat later, or the
                # "never applied" proof is not safe to record.
                time.sleep(0.8)
                settled = export_piano_roll_state()
                settled_digest = piano_roll_state_digest(settled) if settled else None
                if (settled_digest != digest
                        or settled.get("ppq") != exported.get("ppq")
                        or settled.get("quarters_per_bar") != exported.get("quarters_per_bar")):
                    raise RPCError("recovery",
                                   "Readback is not stable; a late Piano Roll callback may "
                                   "still be in flight; use local operator recovery")
                if _late_receipt():
                    raise RPCError("recovery",
                                   "The Piano Roll callback landed during recovery (a "
                                   "late receipt appeared): the write is applied, so the "
                                   "not-applied proof is void; re-run `flmcp recover "
                                   "--verify-readback` to reconcile from the receipt")
                return "not_applied", {"readback_source": "piano_roll_export",
                                       "readback_state_digest": digest,
                                       "readback_note_count": exported["noteCount"]}
            raise RPCError("recovery",
                           "The score changed since the reservation and the intended "
                           "postcondition is not provable from readback; use local operator recovery")
        if record.get("kind") == "clear" and exported.get("noteCount") == 0:
            # Same stability requirement for the no-pre-state clear carve-out.
            time.sleep(0.8)
            settled = export_piano_roll_state()
            if not settled or settled.get("noteCount") != 0:
                raise RPCError("recovery",
                               "Readback is not stable; a late Piano Roll callback may "
                               "still be in flight; use local operator recovery")
            if _late_receipt():
                raise RPCError("recovery",
                               "The Piano Roll callback landed during recovery (a late "
                               "receipt appeared); re-run `flmcp recover "
                               "--verify-readback` to reconcile from the receipt")
            return "reconciled", {"readback_source": "piano_roll_export",
                                  "readback_state_digest": digest,
                                  "readback_note_count": 0}
        raise RPCError("recovery",
                       "No automatic readback for this request; use local operator "
                       "recovery after inspecting native state")

    def _wait_for_response(self, action: str, request_id: int, deadline: float,
                           identity: dict[str, Any]) -> dict[str, Any]:
        sender = self._wake_sender
        next_wake = 0.0
        next_health_check = time.monotonic() + 0.25
        while time.monotonic() < deadline:
            now = time.monotonic()
            if now >= next_wake:
                _try_wake(sender)
                next_wake = now + WAKE_RETRY_INTERVAL
            response = _read_object(self.response_file)
            response_id = response.get("id")
            if type(response_id) is int and response_id == request_id:
                if type(response.get("protocol")) is not int or response["protocol"] != PROTOCOL:
                    raise RPCError(action, "invalid response protocol; execution status unknown")
                observed = response.get("identity")
                if not valid_identity(observed) or observed != identity:
                    raise RPCError(action, "controller/project identity changed; execution status unknown")
                if type(response.get("ok")) is not bool:
                    raise RPCError(action, "invalid response status; execution status unknown")
                return response
            if now >= next_health_check:
                try:
                    current = self._require_heartbeat(action, deadline)
                    if current["identity"] != identity:
                        raise RPCError(action, "controller/project identity changed")
                except RPCError as error:
                    raise RPCError(action, f"{error.message}; execution status unknown") from error
                next_health_check = now + 0.25
            _sleep_until(deadline)
        raise RPCError(action, f"no response within {self.timeout:g}s; execution status unknown")

    def _start_async_wake_pump(self, results: list[Any], idle_calls: int) -> None:
        sender = self._wake_sender
        if sender is None:
            return
        durations, limits = [], []
        for result in results:
            if not isinstance(result, dict) or result.get("mode") != "async":
                continue
            duration = result.get("approx_duration_sec")
            if _bounded_duration(duration, 600):
                durations.append(duration)
                start_timeout = result.get("start_timeout_sec")
                limits.append(duration + (start_timeout if _bounded_duration(start_timeout, 20) else 0))
        if not durations:
            return

        with self._pump_lock:
            now = time.monotonic()
            self._pump_until = max(self._pump_until, now + max(durations) + AUTOMATION_START_GRACE)
            # Keep waking past that while the bridge reports a recording in progress
            # (e.g. waiting for FL's record prompt), up to the bridge's start timeout.
            self._pump_limit = max(self._pump_limit, now + max(limits) + AUTOMATION_START_GRACE)
            if self._pumping:
                return
            self._pumping = True
            pump = threading.Thread(target=self._pump_wakes, args=(sender, idle_calls),
                                    name="flmcp-automation-wake", daemon=True)
            try:
                pump.start()
            except RuntimeError:
                self._pumping = False
                log.warning("could not start automation wake pump", exc_info=True)

    def _pump_wakes(self, sender: Callable[[], bool], idle_calls: int) -> None:
        idle_active_until = 0.0
        while True:
            now = time.monotonic()
            heartbeat = self._fresh_heartbeat()
            with self._pump_lock:
                recording = bool(heartbeat.get("automation")) and now < self._pump_limit
                if now >= self._pump_until and not recording:
                    self._pumping = False
                    return
            observed = heartbeat.get("idle_calls", idle_calls)
            if type(observed) is int and observed != idle_calls:
                if observed > idle_calls:
                    idle_active_until = now + IDLE_OBSERVATION_WINDOW
                else:
                    idle_active_until = 0.0  # Controller reloaded since the previous sample.
                idle_calls = observed
            if now >= idle_active_until:
                _try_wake(sender)
            time.sleep(AUTOMATION_WAKE_INTERVAL)

    def _exchange(self, action: str, payload: dict[str, Any]) -> dict[str, Any]:
        deadline = time.monotonic() + self.timeout
        if not _request_lock.acquire(timeout=self.timeout):
            raise RPCError(action, "timed out waiting for the in-process bridge lock")
        try:
            if not self.bridge_dir.is_dir():
                raise RPCError(action, UNAVAILABLE)
            with _process_lock(self.bridge_dir / LOCK_NAME, deadline):
                recovery = self._prepare_recovery(deadline)
                actions = [item["action"] for item in payload["batch"]] if "batch" in payload else [action]
                tracked = any(name not in _RECOVERY_READS for name in actions)
                if tracked and recovery["status"] in _BLOCKING_STATES:
                    raise RPCError(action, _blocking_receipt_error(recovery))
                heartbeat = self._require_heartbeat(action, deadline)
                if time.monotonic() >= deadline:
                    raise TimeoutError("timed out before dispatch")
                identity = heartbeat["identity"]
                required_revision = (3 if "transport.setRecordingOptions" in actions else
                                     2 if "patterns.setLength" in actions else
                                     1 if any(name in _NATIVE_VALIDATION_ACTIONS for name in actions) else 0)
                revision = heartbeat.get("native_validation_revision")
                if required_revision and (type(revision) is not int or not required_revision <= revision <= 3):
                    raise RPCError(action, "Reload the matching Batch 04 native controller before this operation",
                                   status="rejected")
                policy = _remote_policy.get()
                if policy is not None and action != "meta.ping":
                    # API 45 has missed actual project-load callbacks. Equal
                    # generation values alone cannot authenticate the project.
                    # Operator-mediated binding substitutes the remote profile's
                    # per-call project-fingerprint check for the absent native
                    # flag; the identity equality below still applies to both.
                    if heartbeat.get("project_binding_verified") is not True and not policy[4]:
                        raise RPCError(action, "Remote project binding is not natively verified",
                                       status="rejected")
                    if identity != policy[1]:
                        raise RPCError(action, "Remote target is not the operator-selected generation")
                pinned = _workflow_identity.get()
                # Load status is a read-only reconciliation operation after an
                # intentional reopen; it does not authorize new project edits.
                if (policy is not None and action == "transport.setTempo"
                        and policy[3] != _mutation_revision(identity, recovery)):
                    raise RPCError(action, "Remote mutation revision is stale; do not replay")
                if pinned is not None and action != "project.loadStatus":
                    previous = pinned.setdefault("identity", identity)
                    if previous != identity:
                        raise RPCError(action, "controller/project identity changed within workflow")
                if heartbeat["project_state"] != "ready" and action not in {"meta.ping", "project.loadStatus"}:
                    raise RPCError(action, "project is loading or failed to load")
                request_id = self._next_id(heartbeat, after=int(recovery.get("request_id", "0")))
                body = encode_command(request_id, payload, identity=identity)
                record = {
                    "protocol": PROTOCOL, "request_id": str(request_id), "identity": identity,
                    "action": action if re.fullmatch(r"[A-Za-z][A-Za-z0-9_.]{0,127}", action) else "<invalid>",
                    "batch_count": len(payload["batch"]) if "batch" in payload else -1,
                }
                if action == "transport.setTempo":
                    expected = _tempo_milli(payload["params"].get("bpm"))
                    if expected is not None:
                        record["expected_tempo_milli"] = expected
                if tracked:
                    # Persist before publishing the command. A terminated client
                    # must not leave an untracked mutation in the shared directory.
                    self._persist_operation(record, "pending", deadline)
                try:
                    self._write_command(body, deadline)
                except OSError:
                    if tracked:
                        self._persist_operation(record, "failed", time.monotonic() + 0.25)
                    raise
                try:
                    response = self._wait_for_response(action, request_id, deadline, identity)
                    if not response["ok"]:
                        if (not valid_response_record(response)
                                or response["error"].startswith("cannot serialize response")):
                            raise RPCError(action, "malformed or unavailable error response; execution status unknown")
                        if tracked and response.get("status") == "rejected":
                            self._persist_operation(record, "rejected", deadline)
                            raise RPCError(action, _explain(response["error"]), status="rejected")
                        if tracked and action in _UI_NAVIGATION_ACTIONS:
                            self._persist_operation(record, "failed", deadline)
                            raise RPCError(action, _explain(response["error"])
                                           + " Window navigation failed without touching score state;"
                                           + " close any FL dialog or menu, then retry.")
                        raise RPCError(action, _explain(response["error"]))

                    if "batch" in payload:
                        records = response.get("results")
                        if (
                            not isinstance(records, list)
                            or len(records) != len(payload["batch"])
                            or any(not valid_response_record(item) for item in records)
                        ):
                            raise RPCError(action, "invalid batch response; execution status unknown")
                        for request, item in zip(payload["batch"], records):
                            if request["action"] == "patterns.setLength" and item["ok"] is True:
                                item["result"] = _check_pattern_length_result(request["params"], item["result"])
                        results = [item["result"] for item in records if item["ok"] is True]
                    else:
                        if not valid_response_record(response):
                            raise RPCError(action, "invalid response; execution status unknown")
                        if action == "patterns.setLength":
                            response["result"] = _check_pattern_length_result(payload["params"], response["result"])
                        results = [response["result"]]
                    if tracked:
                        if "batch" in payload:
                            state = native_batch_status(actions, records)
                            if state is None and batch_error(records):
                                state = "failed"
                        else:
                            result = results[0]
                            state = _mutation_receipt_state(result)
                            if state == "rejected" and isinstance(result, dict):
                                result["status"] = "rejected"
                            if state == "unknown" and isinstance(result, dict):
                                result.setdefault("status", "unknown")
                        final_state = "dispatched" if state == "pending" else state or "acknowledged"
                        if action == "project.save":
                            # Native dispatch alone cannot unblock another writer.
                            final_state = "unknown"
                            if isinstance(results[0], dict):
                                results[0]["request_id"] = str(request_id)
                        self._persist_operation(record, final_state, deadline)
                        # FL applies setLoopMode after the MIDI callback returns.
                        # A fresh read, not another toggle, can prove the outcome.
                        if (action == "transport.setLoopMode" and final_state == "unknown"
                                and isinstance(results[0], dict)):
                            _check_action_policy((("transport.status", {}),))
                            probe_id = self._next_id(heartbeat, after=request_id)
                            self._write_command(encode_command(
                                probe_id, {"action": "transport.status"}, identity=identity), deadline)
                            proof = self._wait_for_response("transport.status", probe_id, deadline, identity)
                            observed = proof.get("result")
                            desired = payload["params"]["mode"]
                            current = self._require_heartbeat(action, deadline)
                            if (valid_response_record(proof) and proof["ok"] is True
                                    and isinstance(observed, dict) and observed.get("ok", True) is True
                                    and incomplete_status(observed) is None
                                    and observed.get("loop_mode") == desired
                                    and current["identity"] == identity and current["project_state"] == "ready"):
                                record.update(readback_request_id=str(probe_id), disposition_identity=identity)
                                self._persist_operation(record, "reconciled", deadline)
                                response["result"] = {"ok": True, "mode": desired, "verified": True}
                except (OSError, RPCError) as exc:
                    if tracked and record.get("status") in ("rejected", "failed"):
                        raise
                    # Replacing an unread command prevents late execution, but
                    # cannot cancel a handler that already started.
                    try:
                        self._write_command(encode_command(request_id, {"batch": []}, identity=identity),
                                            time.monotonic() + 0.05)
                    except OSError:
                        log.warning("could not neutralize unresolved bridge command %s", request_id)
                    if tracked:
                        try:
                            self._persist_operation(record, "unknown", time.monotonic() + 0.25)
                        except OSError:
                            log.warning("Could not update pending receipt %s", request_id)
                        modal_hint = ""
                        if action == "patterns.clear":
                            # FL 26.2.1 opens a modal Confirm for this action; the
                            # controller cannot answer the heartbeat while it is up,
                            # which reads as "bridge unavailable" here.
                            modal_hint = ("; patterns.clear opens a modal Confirm dialog in "
                                          "FL 26.2.1 - answer it at the FL window, then reconcile")
                        raise RPCError(action, f"{exc}{modal_hint}; request {request_id} execution status unknown") from exc
                    raise

                if policy is not None and action == "transport.status" and isinstance(response.get("result"), dict):
                    response["result"]["mutation_revision"] = _mutation_revision(identity, recovery)
                idle_calls = heartbeat.get("idle_calls")
                self._start_async_wake_pump(results, idle_calls if type(idle_calls) is int else 0)
                return response
        except TimeoutError as error:
            raise RPCError(action, str(error)) from error
        except OSError as error:
            raise RPCError(action, f"{UNAVAILABLE} ({error})") from error
        finally:
            _request_lock.release()

    def call(self, action: str, **params: Any) -> Any:
        _check_action_policy(((action, params),))
        with guard_piano_roll_actions(((action, params),)):
            return self._exchange(action, {"action": action, "params": params}).get("result")

    def call_batch(self, actions: list[tuple[str, dict]]) -> list[dict[str, Any]]:
        """Run up to 32 actions in order, returning one success/error record per action."""
        if _remote_policy.get() is not None:
            raise RPCError("batch", "Batch dispatch excluded from remote profile")
        if len(actions) > MAX_BATCH_ACTIONS:
            raise RPCError("batch", f"expected at most {MAX_BATCH_ACTIONS} actions")
        if any(action == "project.save" for action, _ in actions):
            raise RPCError("batch", "Save requires its own verified persistence workflow")
        _check_action_policy(actions)
        payload = {"batch": [{"action": action, "params": params} for action, params in actions]}
        with guard_piano_roll_actions(actions):
            return self._exchange("batch", payload)["results"]

    def ping(self) -> dict:
        return self.call("meta.ping")


_singleton: BridgeClient | None = None
_singleton_lock = threading.Lock()


def get_client() -> BridgeClient:
    global _singleton
    with _singleton_lock:
        if _singleton is None:
            _singleton = BridgeClient()
        return _singleton
