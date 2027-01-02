# name=fLMCP Bridge
# supportedDevices=fLMCP Bridge
# url=https://github.com/geezoria/FLStudioMCP
# receiveFrom=fLMCP Bridge

"""FL Studio controller for the fLMCP protocol 3 file transport.

FL executes commands and advances automation from its controller callbacks.
OnIdle polls the command file, and a reserved MIDI CC can also wake the bridge.
The companion ComposeWithLLM.pyscript handles piano-roll file requests separately.
"""

import json
import math
import os
import re
import sys
import time
import traceback
from pathlib import Path

# FL Studio API — available when running inside FL Studio. Wrapped so this file
# can also be imported outside FL (e.g. by the offline unit tests, which only
# exercise the pure helper functions like colour / version / position mapping).
try:
    import arrangement
    import channels
    import device
    import general
    import midi
    import mixer
    import patterns
    import playlist
    import plugins
    import transport
    import ui
    _IN_FL_STUDIO = True
except ImportError:  # pragma: no cover - exercised only outside FL Studio
    arrangement = channels = device = general = midi = None
    mixer = patterns = playlist = plugins = transport = ui = None
    _IN_FL_STUDIO = False


# ----------------------------------------------------------------------------
# Configuration
# ----------------------------------------------------------------------------

BRIDGE_VERSION = "1.0.0+batch13.9"
PROTOCOL = 3
MAX_COMMAND_BYTES = 16 * 1024 * 1024
MAX_BATCH_ACTIONS = 32
MAX_LOG_BYTES = 64 * 1024
WAKE_STATUS = 0xBF
WAKE_CONTROLLER = 119


def _script_dir():
    script_file = globals().get("__file__")
    if script_file:
        try:
            path = Path(script_file)
            return path.parent if path.is_absolute() else Path(os.path.abspath(path)).parent
        except Exception:
            pass
    try:
        home = Path.home()
    except Exception:
        home = Path(os.environ.get("USERPROFILE") or os.environ.get("HOME") or ".")
    return home / "Documents" / "Image-Line" / "FL Studio" / "Settings" / "Hardware" / "fLMCP Bridge"


SCRIPT_DIR = _script_dir()
COMMAND_FILE = SCRIPT_DIR / "mcp_command.json"
RESPONSE_FILE = SCRIPT_DIR / "mcp_response.json"
HEARTBEAT_FILE = SCRIPT_DIR / "mcp_heartbeat.json"
LOG_FILE = SCRIPT_DIR / "fLMCP_log.txt"
PR_REQUEST = SCRIPT_DIR.parent.parent / "Piano roll scripts" / "fLMCP_request.json"
PR_STATE = SCRIPT_DIR.parent.parent / "Piano roll scripts" / "fLMCP_state.json"


# ----------------------------------------------------------------------------
# Global state
# ----------------------------------------------------------------------------

_started_at = time.monotonic()
_idle_calls = 0
_midi_wakes = 0
_last_id = 0
_last_heartbeat = float("-inf")
_last_command = None
_processing = False
_pending_response = None
_auto_jobs = []          # pending non-blocking automation jobs (see automation section)
_auto_state = None       # None, "arm", "start", "roll" or "finish" (see _process_automation)
_auto_since = 0.0        # monotonic time when _auto_state last changed
_auto_identity = None   # controller/project that owns the transport workflow
_auto_result = None     # bounded summary of the most recent recording workflow
_LAST_PROJECT_LOAD = None    # {"status", "state", "ok", "ts"} from the last OnProjectLoad call
_controller_generation = ""
_project_generation = 0
_project_state = "ready"
# Note On/Off arriving on the fLMCP port: None = leave them to FL untouched (default),
# True = pass them through for the Step Edit cursor, False = swallow them (event.handled).
_STEP_EDIT_PASSTHROUGH = None


# ----------------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------------

def _log(msg):
    try:
        line = ("[fLMCP] %s\n" % msg).encode("utf-8", errors="replace")[:MAX_LOG_BYTES]
        try:
            # Seek-to-end on the open handle gives the byte size in O(1); the
            # controller sandbox allows open()-based I/O only, so no os.stat.
            with open(LOG_FILE, "rb") as log_file:
                length = log_file.seek(0, 2)
        except Exception:
            length = 0
        mode = "wb" if length + len(line) > MAX_LOG_BYTES else "ab"
        with open(LOG_FILE, mode) as log_file:
            log_file.write(line)
    except Exception:
        pass


_NAMED_COLORS = {
    "red": 0xFF0000, "orange": 0xFFA500, "yellow": 0xFFFF00,
    "green": 0x008000, "teal": 0x008080, "cyan": 0x00FFFF,
    "blue": 0x0000FF, "indigo": 0x4B0082, "purple": 0x800080,
    "pink": 0xFFC0CB, "magenta": 0xFF00FF, "white": 0xFFFFFF,
    "gray": 0x808080, "grey": 0x808080, "dark": 0x24282C,
    "gold": 0xFFD700, "lime": 0x00FF00,
}


def _color_to_int(color, strict=False):
    """Convert a named color, '#RRGGBB', 'rgb(r,g,b)', [r,g,b] or int to FL's colour integer.

    FL Studio stores colours as 0xRRGGBB (red in the high byte) — verified
    against `utils.RGBToColor(255, 0, 0) == 0xFF0000`. Earlier versions of this
    bridge used 0xBBGGRR, which swapped red and blue in FL.
    """
    try:
        if isinstance(color, bool):
            raise ValueError()
        if isinstance(color, int):
            if not 0 <= color <= 0xFFFFFF:
                raise ValueError()
            return color
        parts = None
        if isinstance(color, (list, tuple)):
            parts = color
        else:
            s = str(color).strip().lower()
            if s in _NAMED_COLORS:
                return _NAMED_COLORS[s]
            if re.fullmatch(r"#[0-9a-f]{6}", s):
                return int(s[1:], 16)
            if s.startswith("rgb(") and s.endswith(")"):
                parts = s[4:-1].split(",")
            elif s.startswith("[") and s.endswith("]"):
                parts = s[1:-1].split(",")
            else:
                return _color_to_int(int(s, 0), strict=True)
        if len(parts) != 3 or not all(re.fullmatch(r"[0-9]+", str(part).strip()) for part in parts):
            raise ValueError()
        r, g, b = map(int, parts)
        if not all(0 <= channel <= 255 for channel in (r, g, b)):
            raise ValueError()
        return (r << 16) | (g << 8) | b
    except (ValueError, TypeError):
        if strict:
            raise ValueError("Invalid color %r. Use a named color, #RRGGBB, rgb(r,g,b), or 0..0xFFFFFF." % color)
        return 0


def _int_to_color_hex(color):
    """Convert FL's 0xRRGGBB colour integer to '#RRGGBB'."""
    color = int(color) & 0xFFFFFF
    r = (color >> 16) & 0xFF
    g = (color >> 8) & 0xFF
    b = color & 0xFF
    return "#%02X%02X%02X" % (r, g, b)


def _bool_int(value):
    return 1 if value else 0


def _safe(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except Exception:
        return None


def _api_version():
    version = _safe(general.getVersion)
    return version if isinstance(version, int) else 0


# ----------------------------------------------------------------------------
# File transport (standalone because FL loads this script directly)
# ----------------------------------------------------------------------------

def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON field: " + key)
        result[key] = value
    return result


def _finite_number(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("nonfinite JSON number")
    return number


def _check_depth(value, depth=0):
    if depth > 64:
        raise ValueError("JSON nesting exceeds 64 levels")
    if isinstance(value, dict):
        for item in value.values():
            _check_depth(item, depth + 1)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _check_depth(item, depth + 1)


def _valid_action(item):
    return (isinstance(item, dict) and isinstance(item.get("action"), str)
            and bool(item["action"].strip()) and isinstance(item.get("params", {}), dict))


def _read_command():
    global _last_command
    try:
        with open(COMMAND_FILE, "rb") as command_file:
            raw = command_file.read(MAX_COMMAND_BYTES + 1)
        if raw and raw != _last_command and len(raw) <= MAX_COMMAND_BYTES:
            request = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object,
                                 parse_constant=_finite_number, parse_float=_finite_number)
            _check_depth(request)
            if isinstance(request, dict):
                _last_command = raw
                return request
    except Exception:
        pass
    return {}


def _write_json(path, data):
    # NOTE: the FL-embedded controller intentionally restricts filesystem I/O to
    # open() (test-enforced: no os.replace), so publication is not atomic here.
    # Clients reject malformed/partial JSON and re-poll, and the controller is
    # single-threaded, which bounds the half-written-read window to one poll.
    body = json.dumps(data, ensure_ascii=True, separators=(",", ":"))
    with open(path, "w", encoding="utf-8") as output:
        output.write(body)


def _identity():
    return {"controller": _controller_generation, "project": _project_generation}


def _bridge_status():
    fl_version = _safe(lambda: ui.getVersion())
    return {
        "bridge_version": BRIDGE_VERSION,
        "native_validation_revision": 3,
        "protocol": PROTOCOL,
        "identity": _identity(),
        "project_state": _project_state,
        "api_version": _safe(lambda: general.getVersion()),
        "fl_version": fl_version if isinstance(fl_version, str) and fl_version else "unknown",
        "idle_calls": _idle_calls,
        "midi_wakes": _midi_wakes,
        "automation": _auto_state,
        **({"automation_outcome": dict(_auto_result)} if _auto_result is not None else {}),
        "last_project_load": _LAST_PROJECT_LOAD,
    }


def _heartbeat_status():
    # The heartbeat carries last_project_load only once FL reported a load, so
    # older servers see the same keys as before.
    status = _bridge_status()
    if status["last_project_load"] is None:
        del status["last_project_load"]
    return status


def _write_heartbeat(*, force=False, stopped=False):
    global _last_heartbeat
    now = time.monotonic()
    if not force and now - _last_heartbeat < 1.0:
        return
    _last_heartbeat = now
    try:
        _write_json(HEARTBEAT_FILE, {
            **_heartbeat_status(),
            "pid": _safe(lambda: os.getpid()),
            "last_id": _last_id,
            "ts": 0 if stopped else time.time(),
        })
    except Exception as e:
        _log("heartbeat write failed: %s" % e)


class _RejectedBeforeDispatch(ValueError):
    """Validation stopped the request before touching native state."""


def _int_arg(value, label):
    """Strict pre-dispatch integer coercion (see _float_arg)."""
    try:
        return int(value)
    except (TypeError, ValueError):
        raise _RejectedBeforeDispatch(f"Expected an integer {label}")


def _float_arg(value, label):
    """Strict pre-dispatch float coercion: a malformed caller argument must
    produce a non-blocking rejected receipt, never an operator-blocking
    unknown one (round-3 audit finding 3)."""
    try:
        return float(value)
    except (TypeError, ValueError):
        raise _RejectedBeforeDispatch(f"Expected a numeric {label}")



def _action_response(request, *, include_traceback=True):
    try:
        if not isinstance(request, dict):
            raise _RejectedBeforeDispatch("action must be an object")
        action = request.get("action")
        params = request.get("params", {})
        if not isinstance(action, str) or not isinstance(params, dict):
            raise _RejectedBeforeDispatch("expected a string action and an object params")
        return {"ok": True, "result": _execute(action, params)}
    except Exception as e:
        _log("action failed: %s" % e)
        rejected = isinstance(e, _RejectedBeforeDispatch)
        response = {"ok": False, "error": "%s: %s" % ("ValueError" if rejected else type(e).__name__, e),
                    "status": "rejected" if rejected else "unknown"}
        # A rejected request is a caller argument mistake: its traceback adds
        # FL-install paths to the wire without debugging value. Only unexpected
        # handler errors carry the (local-only) traceback.
        if include_traceback and not rejected:
            response["traceback"] = traceback.format_exc(limit=3)
        return response


def _poll_command():
    global _last_id, _pending_response
    request = _read_command()
    request_id = request.get("id")
    if type(request_id) is not int or request_id <= _last_id:
        return
    identity = request.get("identity")
    if not isinstance(identity, dict) or identity.get("controller") != _controller_generation:
        # A second controller sharing these files must not write a competing
        # response or consume a command addressed to the selected generation.
        return
    _last_id = request_id  # Record before dispatch, even if writing the response fails.
    start = time.monotonic()
    expected = _identity()
    if type(request.get("protocol")) is not int or request["protocol"] != PROTOCOL:
        response = {"ok": False, "status": "rejected", "error": "expected protocol %d" % PROTOCOL}
    elif type(identity.get("project")) is not int or identity != expected:
        response = {"ok": False, "status": "rejected", "error": "project identity changed before dispatch"}
    elif _project_state != "ready" and request.get("action") not in ("meta.ping", "project.loadStatus"):
        response = {"ok": False, "status": "rejected", "error": "project is loading or failed to load"}
    elif "batch" in request:
        batch = request["batch"]
        if (not isinstance(batch, list) or len(batch) > MAX_BATCH_ACTIONS
                or "action" in request or "params" in request
                or any(not _valid_action(item) for item in batch)):
            response = {"ok": False, "status": "rejected",
                        "error": "malformed batch; expected at most %d valid actions" % MAX_BATCH_ACTIONS}
        else:
            records = []
            for item in batch:
                if _identity() != expected or _project_state != "ready":
                    records.append({"ok": False, "status": "rejected", "error": "project changed during batch"})
                else:
                    records.append(_action_response(item, include_traceback=False))
            response = {"ok": True, "results": records}
    else:
        response = _action_response(request)
    elapsed_ms = round((time.monotonic() - start) * 1000, 3)
    response["id"] = request_id
    response["protocol"] = PROTOCOL
    response["identity"] = _identity()
    if "results" not in response:
        response["elapsed_ms"] = elapsed_ms
    try:
        _pending_response = json.dumps(_jsonable(response), ensure_ascii=True, allow_nan=False,
                                       separators=(",", ":"))
    except Exception as e:
        _pending_response = json.dumps({
            "id": request_id, "protocol": PROTOCOL, "identity": _identity(),
            "ok": False, "error": "cannot serialize response: %s" % e,
            "elapsed_ms": elapsed_ms,
        })


def _jsonable(value):
    """Map non-finite floats to None for the strict JSON encoder.

    Handler results can legitimately contain ±inf — a probe endpoint reading
    "-inf dB" from a limiter parses to -inf (live finding 2026-12-23: every
    mixer-slot probeParamEndpoints call replaced the WHOLE response with a
    serialize error). None is the protocol-safe representation; the decoder
    rejects NaN/Infinity on the client side."""
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {key: _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if isinstance(value, (set, frozenset)):
        return [_jsonable(item) for item in value]
    if isinstance(value, (bytes, bytearray)):
        return value.decode("utf-8", "replace")
    return value


def _run_bridge_tick():
    global _processing, _pending_response
    if _processing:
        return
    _processing = True
    try:
        # Do not consume another request while a completed handler's response
        # is waiting for publication (e.g. a Windows sharing violation).
        if _pending_response is None:
            _poll_command()
        if _pending_response is not None:
            try:
                with open(RESPONSE_FILE, "w", encoding="utf-8") as response_file:
                    response_file.write(_pending_response)
                _pending_response = None
            except Exception as e:
                _log("response write failed: %s" % e)
        _process_automation()
    except Exception as e:
        _log("bridge tick failed: %s" % e)
    finally:
        try:
            _write_heartbeat()
        finally:
            _processing = False


# ----------------------------------------------------------------------------
# Handlers — executed on FL's main thread
# ----------------------------------------------------------------------------

_UNVERIFIED_AUTOMATION_RECORDING = frozenset({
    "automation.recordTempo", "automation.recordChannelVolume", "automation.recordChannelPan",
    "automation.recordMixerVolume", "automation.recordPluginParam",
})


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
    if action in ("patterns.rename", "channels.setName", "mixer.setName", "playlist.setTrackName"):
        if not isinstance(p.get("name"), str):
            return "Expected an explicit string name"
        if action != "patterns.rename":
            key = "index" if action == "channels.setName" else "track"
            if type(p.get(key)) is not int or p[key] < (1 if action == "playlist.setTrackName" else 0):
                return "Expected an explicit integer target index"
    if action in ("channels.getStepParams", "channels.setStepParam", "channels.fillEachNSteps",
                  "channels.getGridBit", "channels.setGridBit", "channels.getStepSequence",
                  "channels.setStepSequence", "channels.clearStepSequence", "channels.quickQuantize",
                  "channels.setStepVelocityContour"):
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
            "channels.setStepVelocityContour": {"index", "pattern", "velocities"},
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
        if action == "channels.setStepVelocityContour":
            velocities = p.get("velocities")
            if (not isinstance(velocities, list) or not 1 <= len(velocities) <= 512
                    or any(type(v) is not int or not -1 <= v <= 127 for v in velocities)):
                return "Expected 1..512 velocity values, each -1 (skip) or 0..127"
        if action == "channels.setStepParam":
            limits = {"pitch": 127, "velocity": 127, "release": 127, "pan": 127,
                      "mod_x": 127, "mod_y": 127, "fine_pitch": 240, "repeat": 14,
                      "shift": 32767 // 4}
            key = p.get("param")
            value = p.get("value")
            if (not isinstance(key, str) or key not in limits or type(value) is not int
                    or not 0 <= value <= limits[key]):
                return "Invalid step parameter or integer value"
    if action == "arrangement.setSelection" and hasattr(arrangement, "selectionSet"):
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
    return None


def _execute(action, params):
    """Dispatch action -> result dict. Raises on error."""
    invalid = _mutation_input_error(action, params)
    if invalid:
        raise _RejectedBeforeDispatch(invalid)
    if isinstance(action, str) and action.startswith("pianoroll."):
        raise _RejectedBeforeDispatch("Legacy Piano Roll staging disabled; use the typed Piano Roll workflow")
    if action in _UNVERIFIED_AUTOMATION_RECORDING:
        # API 45 exposes the Record toggle and current transport activity,
        # with no authoritative readback of the recording filter.
        raise _RejectedBeforeDispatch(
            "Automation recording blocked: the automation-only recording filter cannot be verified before arming"
        )
    h = _HANDLERS.get(action)
    if h is None:
        raise _RejectedBeforeDispatch("unknown action: %s" % action)
    return h(params or {})


# ---- meta -------------------------------------------------------------------

_API_MODULES = (
    "arrangement", "channels", "device", "general", "midi", "mixer",
    "patterns", "playlist", "plugins", "transport", "ui",
)
_OPTIONAL_API_MODULES = ("screen", "launchMapPages", "utils", "enveditor")


def h_meta_ping(_):
    return {
        "ok": True,
        **_bridge_status(),
        "pid": _safe(lambda: os.getpid()),
        "uptime_sec": round(time.monotonic() - _started_at, 1),
        "script_dir": str(SCRIPT_DIR),
    }


def h_meta_info(_):
    return {
        **_bridge_status(),
        "api_modules": list(_API_MODULES),
        "script_dir": str(SCRIPT_DIR),
        "transport": "file",
        "command_file": str(COMMAND_FILE),
        "response_file": str(RESPONSE_FILE),
        "heartbeat_file": str(HEARTBEAT_FILE),
    }


def h_meta_introspect(params):
    requested = params.get("modules")
    if requested is not None and (
        not isinstance(requested, list) or any(not isinstance(name, str) for name in requested)
    ):
        raise ValueError("modules must be a list of module names")
    modules = {}
    for name in _API_MODULES + _OPTIONAL_API_MODULES:
        if requested is not None and name not in requested:
            continue
        module = globals().get(name) if name in _API_MODULES else _safe(__import__, name)
        if module is None:
            continue
        callables = []
        constants = {}
        for attribute in dir(module):
            if attribute.startswith("_"):
                continue
            value = _safe(getattr, module, attribute)
            if callable(value):
                doc = _safe(getattr, value, "__doc__")
                callables.append({"name": attribute, "doc": doc[:400] if isinstance(doc, str) else ""})
            elif name == "midi" and type(value) is int:
                constants[attribute] = value
        modules[name] = {"callables": callables}
        if name == "midi":
            modules[name]["constants"] = constants
    return {**_bridge_status(), "python_version": sys.version, "modules": modules}


# ---- transport --------------------------------------------------------------

def _position_unit(unit):
    # FL SONGLENGTH_* constants: 0=MS, 1=S, 2=ABSTICKS, 3=BARS, 4=STEPS, 5=TICKS
    return {"ms": 0, "seconds": 1, "ticks": 2, "bars": 3, "steps": 4}.get(unit, 3)


def _song_transport():
    """Make transport.* act on the song, not on a focused plugin.

    FL routes start/stop/record to a focused plugin window that has its own
    transport (Edison, Slicex...). Verified on FL 26.1.7: with Edison focused,
    transport.stop() left the song playing. Moving focus to the Playlist first
    fixes it. Returns the plugin name that lost focus, or None."""
    if not (hasattr(ui, "getFocused") and hasattr(ui, "setFocused")):
        return None
    wids = [getattr(midi, n) for n in ("widPlugin", "widPluginEffect", "widPluginGenerator")
            if hasattr(midi, n)]
    if not any(_safe(ui.getFocused, w) for w in wids):
        return None
    name = _safe(ui.getFocusedPluginName) if hasattr(ui, "getFocusedPluginName") else None
    _safe(ui.setFocused, getattr(midi, "widPlaylist", 2))
    return name or "plugin"


def _with_refocus(result, refocused):
    if refocused:
        result["refocused_from"] = refocused
    return result


def h_transport_start(p):
    playing = transport.isPlaying()
    recording = transport.isRecording()
    if playing not in (0, 1) or recording not in (0, 1):
        raise _RejectedBeforeDispatch("Transport state could not be verified")
    if not playing and recording and p.get("allow_audio_recording") is not True:
        raise _RejectedBeforeDispatch("Record is armed; explicit recording intent is required to start playback")
    refocused = _song_transport()
    # start() toggles play/pause, and isPlaying() still reports the old state
    # until the next callback, so report the state start() switched to.
    was_playing = transport.isPlaying() == 1
    transport.start()
    return _with_refocus({"is_playing": not was_playing}, refocused)


def h_transport_stop(_):
    refocused = _song_transport()
    transport.stop()
    return _with_refocus({"stopped": True}, refocused)


def h_transport_record(p):
    recording = transport.isRecording()
    if recording not in (0, 1):
        raise _RejectedBeforeDispatch("Record arm state could not be verified")
    if not recording and p.get("allow_audio_recording") is not True:
        raise _RejectedBeforeDispatch("Arming Record requires explicit intent; the recording filter is not readable")
    refocused = _song_transport()
    transport.record()
    return _with_refocus({"is_recording": transport.isRecording() == 1}, refocused)


def h_transport_status(_):
    try:
        tempo = mixer.getCurrentTempo() / 1000.0
    except Exception:
        tempo = None
    return {
        "is_playing": transport.isPlaying() == 1,
        "is_recording": transport.isRecording() == 1,
        "position_ticks": transport.getSongPos(2),
        "position_bars": transport.getSongPos(3),
        "position_seconds": transport.getSongPos(1),
        "loop_mode": "song" if transport.getLoopMode() == 1 else "pattern",
        "bpm": tempo,
        "quarters_per_bar": _beats_per_bar(),
    }


def h_transport_set_position(p):
    unit = p.get("unit", "bars")
    position = p.get("position")
    if unit not in ("bars", "seconds", "ticks"):
        raise _RejectedBeforeDispatch("Expected bars, seconds or ticks")
    if type(position) not in (int, float) or not 0 <= position <= 2147483647:
        raise _RejectedBeforeDispatch("Expected a finite nonnegative position")
    transport.setSongPos(position, _position_unit(unit))
    return {"position_bars": transport.getSongPos(3)}


def h_transport_length(_):
    return {
        "ticks": transport.getSongLength(2),
        "seconds": transport.getSongLength(1),
        "ms": transport.getSongLength(0),
        "bars": transport.getSongLength(3),
        "steps": transport.getSongLength(4),
    }


def h_transport_set_loop_mode(p):
    mode = p.get("mode")
    if mode not in ("song", "pattern"):
        raise _RejectedBeforeDispatch("Expected song or pattern mode")
    target = 1 if mode == "song" else 0
    before = transport.getLoopMode()
    if before not in (0, 1):
        raise _RejectedBeforeDispatch("Current loop mode unavailable")
    if before != target:
        transport.setLoopMode()
    observed = transport.getLoopMode()
    result = {"mode": {0: "pattern", 1: "song"}.get(observed)}
    if observed != target:
        result.update(ok=False, status="unknown", error="Loop mode readback differs from request")
    return result


def h_transport_set_playback_speed(p):
    speed = p.get("speed")
    if type(speed) not in (int, float) or not 0.25 <= speed <= 4:
        raise _RejectedBeforeDispatch("Expected playback speed between 0.25 and 4")
    transport.setPlaybackSpeed(speed)
    return {"speed": speed}


def h_transport_set_tempo(p):
    bpm = p.get("bpm")
    if type(bpm) not in (int, float) or not 10 <= bpm <= 522:
        raise _RejectedBeforeDispatch("Expected a numeric BPM between 10 and 522")
    native_tempo = round(bpm * 1000)
    previous = mixer.getCurrentTempo()
    if "expected_tempo_milli" in p:
        expected = p["expected_tempo_milli"]
        if type(expected) is not int or not 10000 <= expected <= 522000:
            raise _RejectedBeforeDispatch("Expected a valid current tempo in thousandths of a BPM")
        if transport.isPlaying() or transport.isRecording():
            raise _RejectedBeforeDispatch("Tempo rollback requires idle transport")
        if previous != expected:
            raise _RejectedBeforeDispatch("Tempo changed since the recorded edit")
    general.processRECEvent(
        midi.REC_Tempo,
        native_tempo,
        midi.REC_Control | midi.REC_UpdateControl,
    )
    applied = mixer.getCurrentTempo()
    result = {"bpm": applied / 1000.0, "previous_bpm": previous / 1000.0}
    if applied != native_tempo:
        result.update(ok=False, status="unknown", error="Requested tempo could not be verified")
    return result


def _fpt(name, default=None):
    """Resolve an FPT_* constant if it exists; return `default` otherwise."""
    return getattr(midi, name, default)


def h_transport_tap_tempo(_):
    fpt = _fpt("FPT_TapTempo")
    if fpt is None:
        return {"ok": False, "unchanged": True, "error": "midi.FPT_TapTempo not available in this FL version"}
    transport.globalTransport(fpt, 1)
    return {"ok": True}


def h_transport_set_time_signature(p):
    num = p.get("numerator")
    den = p.get("denominator")
    if type(num) is not int or type(den) is not int or not 1 <= num <= 32 or den not in (1, 2, 4, 8, 16, 32):
        raise _RejectedBeforeDispatch("Expected numerator 1..32 and a power-of-two denominator 1..32")
    if hasattr(general, "setNumerator") and hasattr(general, "setDenominator"):
        general.setNumerator(num)
        general.setDenominator(den)
        return {"ok": False, "status": "unknown", "dispatched": True, "verified": False,
                "requested_numerator": num, "requested_denominator": den,
                "error": "Time signature dispatched; inspect both values in FL Studio before another mutation"}
    rec_num = getattr(midi, "REC_MainTimeSigNum", None)
    rec_den = getattr(midi, "REC_MainTimeSigDen", None)
    if rec_num is None or rec_den is None:
        return {"ok": False, "unchanged": True, "error": "REC_MainTimeSig* not available; set via UI or the General Settings.",
                "numerator": num, "denominator": den}
    flags = midi.REC_Control | midi.REC_UpdateControl
    general.processRECEvent(rec_num, num, flags)
    general.processRECEvent(rec_den, den, flags)
    return {"ok": False, "status": "unknown", "dispatched": True, "verified": False,
            "requested_numerator": num, "requested_denominator": den,
            "error": "Time signature dispatched; inspect both values in FL Studio before another mutation"}


def h_transport_toggle_metronome(_):
    fpt = _fpt("FPT_Metronome")
    if fpt is None:
        return {"ok": False, "unchanged": True, "error": "midi.FPT_Metronome not available"}
    transport.globalTransport(fpt, 1)
    return {"ok": True}


def h_transport_toggle_countdown(_):
    fpt = _fpt("FPT_CountDown") or _fpt("FPT_CountDownBeforeRecording")
    if fpt is None:
        return {"ok": False, "unchanged": True, "error": "midi.FPT_CountDown* not available"}
    transport.globalTransport(fpt, 1)
    return {"ok": True}


# Recording options: (FPT command, ui getter). FL toggles them; set them to a
# requested state only where it can be read back. Overdub has no getter.
_RECORDING_OPTIONS = {
    "metronome": ("FPT_Metronome", "isMetronomeEnabled"),
    "countdown": ("FPT_CountDown", "isPrecountEnabled"),
    "wait_for_input": ("FPT_WaitForInput", "isStartOnInputEnabled"),
    "loop_record": ("FPT_LoopRecord", "isLoopRecEnabled"),
    "step_edit": ("FPT_StepEdit", "getStepEditMode"),
}


def _recording_options():
    out = {}
    for key, (_fpt_name, getter) in _RECORDING_OPTIONS.items():
        fn = getattr(ui, getter, None)
        value = _safe(fn) if fn else None
        out[key] = bool(value) if type(value) in (bool, int) and value in (0, 1) else None
    return out


def h_transport_recording_options(_):
    return {"options": _recording_options()}


def h_transport_set_recording_options(p):
    current = _recording_options()
    planned = []
    # Validate every requested option and resolve every needed command before
    # the first toggle. An unavailable later getter/command must not leave an
    # earlier option changed.
    for key, (fpt_name, _getter) in _RECORDING_OPTIONS.items():
        want = p.get(key)
        if want is None:
            continue
        if current.get(key) is None:
            raise _RejectedBeforeDispatch("%s can't be read on this FL version, so it can't be set" % key)
        if want != current[key]:
            fpt = _fpt(fpt_name)
            if fpt is None:
                raise _RejectedBeforeDispatch("midi.%s is not available on this FL version" % fpt_name)
            planned.append((key, fpt, want))
    if p.get("toggle_overdub"):
        fpt = _fpt("FPT_Overdub")
        if fpt is None:
            raise _RejectedBeforeDispatch("midi.FPT_Overdub is not available on this FL version")
        planned.append(("overdub", fpt, None))
    changed = []
    for key, fpt, want in planned:
        transport.globalTransport(fpt, 1)
        changed.append(key)
        if key != "overdub":
            current[key] = want
    # The ui getters only see a toggle after this callback returns: report the
    # states that were set rather than reading them again.
    return {"changed": changed, "options": current}


def h_transport_step_edit(p):
    """Turn Step Edit on/off (FPT_StepEdit) and choose whether notes arriving on the
    fLMCP port pass through to FL (and so into the Step Edit cursor)."""
    global _STEP_EDIT_PASSTHROUGH
    enabled = p.get("enabled")
    passthrough = p.get("passthrough_notes")
    # Passthrough is the bridge's own state: apply it even when Step Edit can't be read.
    if passthrough is not None:
        _STEP_EDIT_PASSTHROUGH = bool(passthrough)
    getter = getattr(ui, "getStepEditMode", None)
    current = _safe(getter) if getter is not None else None
    current = None if current is None else bool(current)
    changed = False
    if enabled is not None:
        want = bool(enabled)
        if current is None:
            out = _unsupported("Reading Step Edit (ui.getStepEditMode)", "FL Studio 21 (API 28+)")
            out["passthrough_notes"] = _STEP_EDIT_PASSTHROUGH
            return out
        if want != current:
            fpt = _fpt("FPT_StepEdit")
            if fpt is None:
                return _unsupported("midi.FPT_StepEdit", "FL Studio 20+")
            transport.globalTransport(fpt, 1)
            changed = True
        current = want   # the getter lags until this callback returns
    return {"ok": True, "step_edit": current, "changed": changed,
            "passthrough_notes": _STEP_EDIT_PASSTHROUGH}


def h_transport_jog(p):
    steps = _int_arg(p.get("steps", 0), "steps")
    if not -512 <= steps <= 512:
        # One native call per step runs inside FL's callback thread: an
        # unbounded count (a plausible unit mistake) would freeze the DAW.
        raise _RejectedBeforeDispatch("Expected an integer step count within ±512 per call")
    fpt = _fpt("FPT_Jog")
    if fpt is None:
        return {"ok": False, "unchanged": True, "error": "midi.FPT_Jog not available"}
    for _ in range(abs(steps)):
        transport.globalTransport(fpt, 1 if steps > 0 else -1)
    return {"steps": steps}


# ---- patterns ---------------------------------------------------------------

def _pattern_max():
    return int(_safe(patterns.patternMax) or 999) if hasattr(patterns, "patternMax") else 999


def _check_pattern_index(index):
    top = _pattern_max()
    if not 1 <= index <= top:
        raise ValueError("pattern index %d out of range (1-%d, 1-based)" % (index, top))
    return index


def _pattern_in_use(index):
    # patternCount() is not an index bound: it is 0 in a fresh project even
    # though "Pattern 1" exists. A pattern is in use once it has content
    # (isPatternDefault, API 23+) or a non-default name.
    if patterns.getPatternName(index) != "Pattern %d" % index:
        return True
    return not patterns.isPatternDefault(index)


def _used_patterns():
    """1-based indices of patterns with content or a custom name, ascending."""
    if not hasattr(patterns, "isPatternDefault"):
        return list(range(1, patterns.patternCount() + 1))
    return [i for i in range(1, _pattern_max() + 1) if _pattern_in_use(i)]


def h_patterns_count(_):
    used = _used_patterns()
    return {"count": len(used), "last_index": used[-1] if used else 0}


def h_patterns_current(_):
    idx = patterns.patternNumber()
    return {"index": idx, "name": patterns.getPatternName(idx)}


def h_patterns_list(_):
    indices = sorted(set(_used_patterns()) | {patterns.patternNumber()})
    out = []
    for i in indices:
        out.append({
            "index": i,
            "name": patterns.getPatternName(i),
            "color": _int_to_color_hex(patterns.getPatternColor(i)),
            "length_steps": _safe(patterns.getPatternLength, i),
        })
    return {"patterns": out}


def h_patterns_select(p):
    idx = _check_pattern_index(_int_arg(p.get("index", 1), "index"))
    patterns.jumpToPattern(idx)
    return {"selected": idx, "name": patterns.getPatternName(idx)}


def h_patterns_create(p):
    name = p.get("name", "")
    used = _used_patterns()
    new_idx = (used[-1] if used else 0) + 1
    _check_pattern_index(new_idx)
    patterns.setPatternName(new_idx, name or ("Pattern %d" % new_idx))
    return {"index": new_idx, "name": patterns.getPatternName(new_idx)}


def h_patterns_rename(p):
    idx = _check_pattern_index(_int_arg(p["index"], "index")); name = p.get("name", "")
    patterns.setPatternName(idx, name)
    return {"index": idx, "name": patterns.getPatternName(idx)}


def h_patterns_set_color(p):
    idx = _check_pattern_index(_int_arg(p["index"], "index")); color = _color_to_int(p.get("color", "#888888"), strict=True)
    patterns.setPatternColor(idx, color)
    return {"index": idx, "color": _int_to_color_hex(patterns.getPatternColor(idx))}


def h_patterns_delete(p):
    """FL's public Python API has no deletePattern(). Workaround: rename to empty
    and mark as unused — the pattern stays in the pool but is effectively hidden.

    The rename genuinely applies, so the result reports ok=True: an ok=False
    here made the client persist an 'unknown' receipt that blocked every later
    mutation until operator reconciliation (audit finding)."""
    idx = _check_pattern_index(_int_arg(p["index"], "index"))
    patterns.setPatternName(idx, "")
    return {"ok": True,
            "soft_deleted": idx,
            "note": "FL Python API does not expose deletePattern; pattern was renamed to empty."}


def h_patterns_clone(p):
    """clonePattern(index) copies into the next free slot and selects the copy;
    FL 2026 (API 43+) also accepts a destination index."""
    src = _check_pattern_index(_int_arg(p["index"], "index"))
    dest = p.get("dest_index")
    before = patterns.patternNumber()
    if dest is not None:
        dest = _check_pattern_index(int(dest))
        if _api_version() < 43:
            return _unsupported("Cloning into a chosen pattern", "FL Studio 2026 (26.1.1+)")
        patterns.clonePattern(src, dest)
        new_idx = dest
    else:
        patterns.clonePattern(src)
        new_idx = patterns.patternNumber()
        if new_idx in (before, src):
            new_idx = _used_patterns()[-1]
    patterns.setPatternName(new_idx, p.get("new_name") or (patterns.getPatternName(src) + " (copy)"))
    return {"source_index": src, "new_index": new_idx, "name": patterns.getPatternName(new_idx)}


STEPS_PER_BEAT = 4  # an FL step is a 16th note


def _beats_per_bar():
    ppq = _safe(general.getRecPPQ)
    ppb = _safe(general.getRecPPB) if hasattr(general, "getRecPPB") else None
    if ppq and ppb:
        return ppb / ppq
    return 4


def _unsupported(feature, needs):
    # "unchanged" marks a zero-action refusal so the host records a non-blocking
    # rejected receipt instead of an operator-blocking unknown one.
    return {"ok": False, "unchanged": True,
            "error": feature + " is not available in this FL Studio version",
            "hint": "Requires " + needs + ". Use fl_introspect to see what this FL build exposes."}


def h_patterns_set_length(p):
    """patterns.setPatternLength(index, steps) exists from FL 2026 (26.1).

    Verified live on 26.1.7: the unit is steps (16 = one 4/4 bar), not beats as
    the API stubs claim.
    """
    index = p.get("index")
    units = [key for key in ("bars", "beats", "steps") if p.get(key) is not None]
    if type(index) is not int or not 1 <= index <= _pattern_max():
        raise _RejectedBeforeDispatch("Expected a valid positive integer pattern index")
    if len(units) != 1 or set(p) - {"index", "bars", "beats", "steps"}:
        raise _RejectedBeforeDispatch("Give exactly one of bars, beats or steps")
    unit = units[0]
    value = p[unit]
    if (type(value) not in (int, float) or not 0 < value <= 2**31 - 1
            or (unit == "steps" and type(value) is not int)):
        raise _RejectedBeforeDispatch("Expected a positive numeric length or integer step count")
    if not hasattr(patterns, "setPatternLength"):
        return _unsupported("Setting pattern length", "FL Studio 2026 (26.1+)")
    # Do not assume 4/4 when the actual timebase cannot be read.
    ppq = _safe(general.getRecPPQ)
    ppb = _safe(getattr(general, "getRecPPB", lambda: None))
    if any(type(v) is not int or not 1 <= v <= 2**31 - 1 for v in (ppq, ppb)):
        raise _RejectedBeforeDispatch("Native pattern timebase unavailable")
    per_bar = ppb / ppq * STEPS_PER_BEAT
    steps = value * (per_bar if unit == "bars" else STEPS_PER_BEAT if unit == "beats" else 1)
    # FL's native setPatternLength CLAMPS above 512 steps silently (verified
    # live 2026-12-28: a 768-step request left the pattern at 512 and was
    # caught by the readback gate). Reject pre-dispatch with guidance instead:
    # longer arrangements need multiple patterns or offline length work.
    if not 0 < steps <= 512 or round(steps) < 1:
        raise _RejectedBeforeDispatch(
            "FL's pattern loop length caps at 512 steps (32 bars in 4/4); for longer "
            "arrangements use multiple patterns")
    steps = int(round(steps))
    # API 29+ exposes a preflight predicate. Its positive result is not
    # proof that the subsequent setter will succeed; exceptions stay unknown.
    safe = _safe(getattr(general, "safeToEdit", lambda: None))
    if safe is not True and not (type(safe) is int and safe == 1):
        raise _RejectedBeforeDispatch("FL Studio does not report safe-to-edit state")
    patterns.setPatternLength(index, steps)
    length = _safe(patterns.getPatternLength, index)
    return {"ok": True, "index": index, "requested_steps": steps, "length_steps": length,
            "length_beats": round(length / STEPS_PER_BEAT, 3) if length else None,
            "length_bars": round(length / per_bar, 3) if length else None,
            "steps_per_bar": per_bar}


def h_patterns_move(p):
    if not hasattr(patterns, "movePattern"):
        return _unsupported("Moving patterns", "FL API 39")
    direction = p.get("direction")
    if type(direction) is not int or direction not in (-1, 1):
        raise _RejectedBeforeDispatch("direction must be -1 or 1")
    patterns.movePattern(direction)
    return h_patterns_current({})


def h_patterns_duplicate_data(p):
    if not hasattr(patterns, "duplicatePatternData"):
        return _unsupported("Duplicating pattern data", "FL API 45")
    index = _check_pattern_index(_int_arg(p["index"], "index"))
    patterns.duplicatePatternData(index)
    return {"index": index, "length_steps": patterns.getPatternLength(index)}


def h_patterns_clear(p):
    """patterns.clearPattern(index) exists from FL 2026 (26.1.3).

    WARNING (verified on FL 26.2.1 build 5875): this call opens a modal Confirm
    dialog and blocks this controller's callback thread until a human answers it,
    starving the bridge heartbeat (clients then see "bridge unavailable") until
    the dialog is answered. Answer it at the FL window; the receipt left behind
    is uncertain until reconciled. Earlier builds reportedly cleared at once.
    """
    index = _check_pattern_index(_int_arg(p["index"], "index"))
    if not hasattr(patterns, "clearPattern"):
        return _unsupported("Clearing a pattern", "FL Studio 2026 (26.1.3+)")
    patterns.clearPattern(index)
    return {"ok": True, "index": index, "name": patterns.getPatternName(index)}


def h_patterns_find_by_name(p):
    target = (p.get("name") or "").lower().strip()
    for i in _used_patterns():
        if patterns.getPatternName(i).lower() == target:
            return {"index": i, "name": patterns.getPatternName(i)}
    return {"index": None, "name": None}


def h_patterns_jump_next(_):
    patterns.jumpToPattern(min(patterns.patternNumber() + 1, _pattern_max()))
    return h_patterns_current({})


def h_patterns_jump_prev(_):
    patterns.jumpToPattern(max(patterns.patternNumber() - 1, 1))
    return h_patterns_current({})


# ---- channels ---------------------------------------------------------------

def _ch_info(i):
    use_global = True
    # getChannelPitch(index, mode=1) returns the offset in CENTS (the API docs
    # mislabel it "semitones"); divide by 100 for a true semitone value.
    pitch_cents = _safe(channels.getChannelPitch, i, 1, use_global)
    # getChannelVolume(index, mode, useGlobalIndex): mode=False -> normalized
    # 0..1 (what setVolume expects), mode=True -> dB. The index arg comes THIRD.
    return {
        "index": i,
        "name": channels.getChannelName(i, use_global),
        "color": _int_to_color_hex(channels.getChannelColor(i, use_global)),
        "volume": channels.getChannelVolume(i, False, use_global),
        "volume_db": _safe(channels.getChannelVolume, i, True, use_global),
        "pan": channels.getChannelPan(i, use_global),
        "pitch_semitones": round(pitch_cents / 100.0, 4) if pitch_cents is not None else None,
        "pitch_cents": pitch_cents,
        "is_muted": channels.isChannelMuted(i, use_global) == 1,
        "is_solo": channels.isChannelSolo(i, use_global) == 1,
        "is_selected": channels.isChannelSelected(i, use_global) == 1,
        "fx_track": channels.getTargetFxTrack(i, use_global),
        "type": _safe(channels.getChannelType, i, use_global),
    }


def h_channels_count(p):
    return {"count": channels.channelCount(bool(p.get("global_count", True)))}


def h_channels_get_swing(_):
    """channels.getSwing() (FL 2026, API 42): the Channel rack's global swing, 0..1."""
    if not hasattr(channels, "getSwing"):
        return _unsupported("Channel rack swing", "FL Studio 2026 (26.1+)")
    return {"ok": True, "swing": round(float(channels.getSwing()), 4)}


def h_channels_set_swing(p):
    if not hasattr(channels, "setSwing"):
        return _unsupported("Channel rack swing", "FL Studio 2026 (26.1+)")
    amount = max(0.0, min(1.0, _float_arg(p["amount"], "amount")))
    channels.setSwing(amount)
    return {"ok": True, "swing": round(float(channels.getSwing()), 4)}


def h_channels_reroll_loop_starter(p):
    target = p.get("target", "loop")
    methods = {"loop": "rerollLoopStarterLoop", "steps": "rerollLoopStarterSteps",
               "sample": "rerollLoopStarterSample"}
    if target not in methods:
        raise _RejectedBeforeDispatch("Loop Starter target must be loop, steps or sample")
    method = methods[target]
    if not hasattr(channels, method):
        return _unsupported(f"Loop Starter {target} reroll", f"an FL Studio version with channels.{method}")
    index = p.get("index", -1)
    if type(index) is not int or not -1 <= index < channels.channelCount(True):
        raise ValueError("Loop Starter index must be -1 (all) or a valid global channel index")
    getattr(channels, method)(index, True)
    return {"ok": True, "index": index, "target": target}


def h_channels_info(p):
    return _ch_info(_int_arg(p["index"], "index"))


def h_channels_all(_):
    out = []
    for i in range(channels.channelCount(True)):
        out.append(_ch_info(i))
    return {"channels": out}


def h_channels_selected(_):
    idx = channels.selectedChannel(canBeNone=True, indexGlobal=True)
    if idx is None or idx < 0:
        return {"channel": None}
    return {"channel": _ch_info(idx)}


def h_channels_select(p):
    idx = _int_arg(p["index"], "index")
    if p.get("exclusive", True):
        channels.selectOneChannel(idx, True)
    else:
        channels.selectChannel(idx, 1, True)
    return {"selected": idx, "name": channels.getChannelName(idx, True)}


def h_channels_set_volume(p):
    # setChannelVolume(index, volume, pickupMode, useGlobalIndex): keep pickup
    # off (0) and use the GLOBAL index — the 3rd positional arg is pickupMode,
    # NOT useGlobalIndex, which earlier versions got wrong.
    channels.setChannelVolume(_int_arg(p["index"], "index"), _float_arg(p["volume"], "volume"), 0, True)
    return _ch_info(_int_arg(p["index"], "index"))


def h_channels_set_pan(p):
    channels.setChannelPan(_int_arg(p["index"], "index"), _float_arg(p["pan"], "pan"), 0, True)
    return _ch_info(_int_arg(p["index"], "index"))


def h_channels_set_pitch(p):
    idx = _int_arg(p["index"], "index")
    semitones = _float_arg(p["semitones"], "semitones")
    # mode 1 = cents. (mode 0 is a factor of the bend range; mode 2 is broken.)
    # The result is clamped to the channel's configured pitch range.
    channels.setChannelPitch(idx, semitones * 100.0, 1, 0, True)
    return _ch_info(idx)


def h_channels_mute(p):
    idx = _int_arg(p["index"], "index"); muted = p.get("muted")
    # muteChannel(index, value=-1, useGlobalIndex): value -1 toggles, 0/1 set.
    if muted is None:
        channels.muteChannel(idx, -1, True)
    else:
        channels.muteChannel(idx, 1 if muted else 0, True)
    return {"index": idx, "is_muted": channels.isChannelMuted(idx, True) == 1}


_SOLO_MUTE_SNAPSHOT: dict[int, dict[str, object]] = {}


def h_channels_solo(p):
    idx = _int_arg(p["index"], "index"); solo = p.get("solo")
    # Use the global channel index for both the read and the write.
    is_solo = channels.isChannelSolo(idx, True) == 1
    want = (not is_solo) if solo is None else bool(solo)

    def mute_state():
        return tuple(bool(channels.isChannelMuted(i, True))
                     for i in range(channels.channelCount(True)))

    before = mute_state() if want != is_solo else None
    if want and not is_solo:
        # Snapshot every channel's pre-solo mute state keyed to the soloed
        # channel, so unsolo can restore exactly what the user had muted
        # instead of unmuting everything (audit finding). The rack length is
        # stored with it: a channel deleted mid-solo shifts indices and a
        # stale-index restore would mute the wrong channels (audit round 2).
        _SOLO_MUTE_SNAPSHOT.clear()
        _SOLO_MUTE_SNAPSHOT[idx] = {
            "count": len(before),
            "mutes": dict(enumerate(before)),
            # Channel order is not stable across remote calls: a same-count
            # reorder would mute the wrong channels on restore, so the names
            # ride with the snapshot (best available identity; duplicate
            # names restore conservatively to unmute-all).
            "names": tuple(str(channels.getChannelName(i, True))
                           for i in range(len(before)))}
        channels.soloChannel(idx, True)
    elif is_solo and not want and channels.isChannelSolo(idx, True) == 1:
        # FL 26.1.7: soloChannel() solos (mutes every other channel), but a
        # second call doesn't unsolo. A solo is just "the one unmuted channel",
        # so unsolo the way FL's UI does: unmute every channel, then restore
        # only the channels that were muted before the solo. A solo chain
        # (solo A, then solo B) collapses to the latest snapshot: FL has one
        # solo slot, so that is the representable state.
        snapshot = _SOLO_MUTE_SNAPSHOT.pop(idx, {})
        count = channels.channelCount(True)
        stale = (snapshot.get("count") != count
                 or snapshot.get("names") != tuple(
                     str(channels.getChannelName(i, True)) for i in range(count)))
        mutes = {} if stale else snapshot["mutes"]
        for i in range(count):
            channels.muteChannel(i, 0, True)
        for i, muted in mutes.items():
            if muted and i != idx:
                channels.muteChannel(i, 1, True)
    result = {"index": idx, "is_solo": channels.isChannelSolo(idx, True) == 1}
    if result["is_solo"] != want:
        if before is None or mute_state() != before:
            raise RuntimeError("Solo request missed its target and rack state changed; inspect before retrying")
        # Live FL 26.2.1 evidence: isChannelSolo reads as derived for the rack
        # layout, so a sole unmuted channel always reports soloed and the
        # unmute-restore pass cannot clear solo on a single-channel rack. Mark
        # the missed state instead of acknowledging a mutation that did not
        # land; the receipt classifier records it as a non-blocking rejection.
        result["unchanged"] = True
        result["note"] = ("requested solo state not reached; FL still reports "
                          "the channel as soloed for this rack layout" if not want else "FL did not solo the channel")
    return result


def h_channels_set_name(p):
    idx = _int_arg(p["index"], "index"); name = p.get("name", "")
    channels.setChannelName(idx, name)
    return _ch_info(idx)


def h_channels_set_color(p):
    idx = _int_arg(p["index"], "index")
    channels.setChannelColor(idx, _color_to_int(p["color"], strict=True))
    return _ch_info(idx)


def h_channels_route_to_mixer(p):
    idx = _int_arg(p["index"], "index"); tr = _mixer_track(p["mixer_track"])
    expected_name = p.get("expected_name")
    if expected_name is not None:
        matches = [i for i in range(channels.channelCount(True))
                   if channels.getChannelName(i, True) == expected_name]
        if matches != [idx]:
            raise _RejectedBeforeDispatch("Channel name guard is stale or ambiguous")
    if not 0 <= idx < channels.channelCount(True):
        raise _RejectedBeforeDispatch("Channel index out of range")
    _set_target_fx_track(idx, tr)
    observed = channels.getTargetFxTrack(idx, True)
    if observed != tr:
        return {"ok": False, "status": "unknown", "error": "Channel routing readback mismatch",
                "index": idx, "requested": tr, "mixer_track": observed}
    return {"index": idx, "mixer_track": observed}


def _set_target_fx_track(index, track):
    try:
        channels.setTargetFxTrack(index, track, True)
    except TypeError:
        relative = next((i for i in range(channels.channelCount())
                         if channels.getChannelIndex(i) == index), None)
        if relative is None:
            raise ValueError("Open the Channel Rack group containing the target channel, then retry.")
        channels.setTargetFxTrack(relative, track)


def h_channels_trigger_note(p):
    idx = _int_arg(p["index"], "index"); note = _int_arg(p.get("note", 60), "note")
    vel = _int_arg(p.get("velocity", 100), "velocity")
    midi_ch = _int_arg(p.get("midi_channel", -1), "midi_channel")
    channels.midiNoteOn(idx, note, vel, midi_ch)
    return {"triggered": True, "note": note}


_STEP_PARAMS = {"pitch": "pPitch", "velocity": "pVelocity", "release": "pRelease",
                "fine_pitch": "pFinePitch", "pan": "pPan", "mod_x": "pModX",
                "mod_y": "pModY", "shift": "pShift", "repeat": "pRepeat"}


def _step_target(p):
    index = p["index"]
    if type(index) is not int or not 0 <= index < channels.channelCount(True):
        raise _RejectedBeforeDispatch("Channel index out of range")
    pattern = p.get("pattern")
    if pattern is None:
        pattern = patterns.patternNumber()
    if type(pattern) is not int or not 1 <= pattern <= _pattern_max():
        raise _RejectedBeforeDispatch("Pattern index out of range")
    length = patterns.getPatternLength(pattern)
    if type(length) is not int or not 1 <= length <= 512:
        raise _RejectedBeforeDispatch("Native pattern step length unavailable or unsupported")
    return index, pattern, length


def _step_address(p, key="step"):
    index, pattern, length = _step_target(p)
    step = p[key]
    if type(step) is not int or not 0 <= step < length:
        raise _RejectedBeforeDispatch("Step outside the current pattern")
    return index, step


def h_channels_get_step_params(p):
    if not hasattr(channels, "getCurrentStepParam"):
        return _unsupported("Reading step parameters", "channels.getCurrentStepParam")
    index, step = _step_address(p)
    return {"index": index, "step": step,
            "params": {k: channels.getCurrentStepParam(index, step, getattr(midi, attr), True)
                       for k, attr in _STEP_PARAMS.items() if hasattr(midi, attr)}}


def h_channels_set_step_param(p):
    if not hasattr(channels, "setStepParameterByIndex"):
        return _unsupported("Writing step parameters", "channels.setStepParameterByIndex")
    index, step = _step_address(p)
    key = p["param"]
    if key not in _STEP_PARAMS:
        raise ValueError("Unknown step parameter: " + str(key))
    if not hasattr(midi, _STEP_PARAMS[key]):
        return _unsupported("Step parameter " + key, _STEP_PARAMS[key])
    maximum = {"repeat": 14, "fine_pitch": 240, "shift": general.getRecPPQ() // 4}.get(key, 127)
    value = p["value"]
    if type(value) is not int or not 0 <= value <= maximum:
        raise _RejectedBeforeDispatch("Expected %s in 0..%d" % (key, maximum))
    if not hasattr(channels, "getCurrentStepParam"):
        return _unsupported("Verifying step parameters", "channels.getCurrentStepParam")
    pattern = patterns.patternNumber()
    param = getattr(midi, _STEP_PARAMS[key])
    channels.setStepParameterByIndex(index, pattern, step, param, value, True)
    observed = channels.getCurrentStepParam(index, step, param, True)
    if observed != value or patterns.patternNumber() != pattern:
        return {"ok": False, "status": "unknown", "error": "Step parameter readback mismatch",
                "requested": value, "observed": observed}
    return {"index": index, "step": step, "param": key, "value": observed, "verified": True}


def h_channels_fill_steps(p):
    if not hasattr(channels, "fillEachNSteps"):
        return _unsupported("Filling steps", "channels.fillEachNSteps")
    index, pattern, length = _step_target(p)
    interval = p["interval"]
    if type(interval) is not int or not 1 <= interval <= 512:
        raise _RejectedBeforeDispatch("Expected interval 1..512")
    channels.fillEachNSteps(index, interval, useGlobalIndex=True)
    observed = _grid_sequence(index, length)
    expected = [int(s % interval == 0) for s in range(length)]
    if observed != expected or patterns.patternNumber() != pattern:
        return _grid_mismatch(expected, observed)
    return {"steps": observed, "length": length, "pattern": pattern, "verified": True}


def _grid_sequence(index, length):
    result = [channels.getGridBit(index, s, True) for s in range(length)]
    if any(type(value) not in (int, bool) or value not in (0, 1) for value in result):
        raise RuntimeError("Invalid native step-grid readback")
    return [int(value) for value in result]


def _grid_mismatch(expected, observed):
    return {"ok": False, "status": "unknown", "error": "Native step grid readback mismatch",
            "requested": expected, "observed": observed}


def h_channels_get_grid_bit(p):
    idx, pos = _step_address(p, "position")
    return {"value": channels.getGridBit(idx, pos, True) == 1}


def h_channels_set_grid_bit(p):
    idx, pos = _step_address(p, "position")
    v = p["value"]
    if type(v) is not bool:
        raise _RejectedBeforeDispatch("Expected Boolean grid value")
    pattern = patterns.patternNumber()
    channels.setGridBit(idx, pos, int(v), True)
    observed = channels.getGridBit(idx, pos, True) == 1
    if observed != v or patterns.patternNumber() != pattern:
        return _grid_mismatch(v, observed)
    return {"value": observed, "verified": True}


def _enter_pattern(pattern):
    """Select and verify a temporary pattern, retaining the original selection."""
    prev = patterns.patternNumber()
    if prev == pattern:
        return None
    patterns.jumpToPattern(pattern)
    if patterns.patternNumber() != pattern:
        patterns.jumpToPattern(prev)
        raise RuntimeError("Pattern selection could not be verified")
    return prev


def _restore_pattern(prev):
    if prev is not None:
        patterns.jumpToPattern(prev)
        if patterns.patternNumber() != prev:
            raise RuntimeError("Original pattern selection could not be restored")


def h_channels_get_step_sequence(p):
    idx, pattern, length = _step_target(p)
    prev = _enter_pattern(pattern)
    try:
        return {"steps": _grid_sequence(idx, length), "length": length, "pattern": pattern}
    finally:
        _restore_pattern(prev)


def _write_grid(p, clear=False):
    idx, pattern, length = _step_target(p)
    steps = [0] * length if clear else p.get("steps")
    if (not isinstance(steps, list) or not 1 <= len(steps) <= length
            or any(type(v) is not int or v not in (0, 1) for v in steps)):
        raise _RejectedBeforeDispatch("Expected binary step values within the target pattern length")
    prev = _enter_pattern(pattern)
    try:
        before = _grid_sequence(idx, length)
        expected = steps + before[len(steps):]
        for pos, value in enumerate(steps):
            channels.setGridBit(idx, pos, value, True)
        observed = _grid_sequence(idx, length)
        if observed != expected or patterns.patternNumber() != pattern:
            return _grid_mismatch(expected, observed)
        return {"cleared" if clear else "written": len(steps), "pattern": pattern,
                "steps": observed, "verified": True}
    finally:
        _restore_pattern(prev)


def h_channels_set_step_sequence(p):
    return _write_grid(p)


def h_channels_clear_step_sequence(p):
    return _write_grid(p, clear=True)


def h_channels_set_step_velocity_contour(p):
    """Write a whole per-step velocity contour in one native pass.

    `velocities` aligns with the pattern's step positions: 0..127 sets that
    step's velocity, -1 leaves it untouched, and only active steps are ever
    written. Every write is read back before the single receipt returns, so a
    whole groove's accents cost one bridge exchange instead of one per step."""
    if not hasattr(channels, "setStepParameterByIndex") or not hasattr(channels, "getCurrentStepParam"):
        return _unsupported("Writing step velocity contours", "channels.setStepParameterByIndex")
    idx, pattern, length = _step_target(p)
    velocities = p.get("velocities")
    if (not isinstance(velocities, list) or not 1 <= len(velocities) <= length
            or any(type(v) is not int or not -1 <= v <= 127 for v in velocities)):
        raise _RejectedBeforeDispatch("Expected velocity values -1 (skip) or 0..127 per step")
    param = getattr(midi, _STEP_PARAMS["velocity"])
    observed: list[int] = []
    prev = _enter_pattern(pattern)
    try:
        for pos, value in enumerate(velocities):
            if value < 0 or not channels.getGridBit(idx, pos):
                observed.append(-1)
                continue
            channels.setStepParameterByIndex(idx, pattern, pos, param, value, True)
            observed.append(channels.getCurrentStepParam(idx, pos, param, True))
    finally:
        _restore_pattern(prev)
    if observed != velocities or patterns.patternNumber() != pattern:
        return {"ok": False, "status": "unknown", "error": "Step velocity contour readback mismatch",
                "requested": velocities, "observed": observed}
    return {"index": idx, "pattern": pattern,
            "written": sum(1 for v in observed if v >= 0),
            "velocities": observed, "verified": True}


def h_channels_quick_quantize(p):
    idx = p["index"]
    if type(idx) is not int or not 0 <= idx < channels.channelCount(True):
        raise _RejectedBeforeDispatch("Channel index out of range")
    raise _RejectedBeforeDispatch("Quick quantize lacks note readback; use piano_roll_quantize")


# ---- mixer -----------------------------------------------------------------

def _mx_info(i):
    return {
        "index": i,
        "name": mixer.getTrackName(i) or ("Master" if i == 0 else ""),
        "volume": mixer.getTrackVolume(i),
        "volume_db": _safe(mixer.getTrackVolume, i, 1),
        "pan": mixer.getTrackPan(i),
        "stereo_separation": mixer.getTrackStereoSep(i),
        "is_muted": mixer.isTrackMuted(i) == 1,
        "is_solo": mixer.isTrackSolo(i) == 1,
        "is_armed": mixer.isTrackArmed(i) == 1,
        "color": _int_to_color_hex(mixer.getTrackColor(i)),
    }


def _mixer_track(value):
    """Validate a mixer track index: 0 is Master, 1..N the inserts of this project.

    FL 2026 projects can have fewer inserts than 125, and FL either raises a bare
    "Index out of range" or clamps silently (setTargetFxTrack), so check first.
    """
    tr = int(value)
    # trackCount() also counts Master and the hidden "Current" track.
    top = int(_safe(mixer.trackCount) or 127) - 2
    if not 0 <= tr <= top:
        raise ValueError("mixer track %d out of range (0 = Master, 1-%d are the inserts of this project)"
                         % (tr, top))
    return tr


def h_mixer_count(_):
    # trackCount() includes Master and the hidden "Current" track; FL 2025.1+
    # getTrackCount() returns only the inserts.
    result = {"count": mixer.trackCount()}
    if hasattr(mixer, "getTrackCount"):
        result["insert_count"] = _safe(mixer.getTrackCount)
    return result


def h_mixer_track_info(p):
    tr = _mixer_track(p["track"])
    info = _mx_info(tr)
    # fx slots
    slots = []
    for s in range(_slot_count(tr)):
        try:
            pid = mixer.getTrackPluginId(tr, s)
            valid = plugins.isValid(tr, s, False)
            slots.append({"slot": s, "plugin_id": pid, "valid": bool(valid),
                          "name": plugins.getPluginName(tr, s, 0, False) if valid else None})
        except Exception:
            slots.append({"slot": s, "plugin_id": -1, "valid": False, "name": None})
    info["fx_slots"] = slots
    return info


def h_mixer_all_tracks(p):
    include_empty = bool(p.get("include_empty", False))
    layout = bool(p.get("layout", False))
    can_route = hasattr(mixer, "getRouteSendActive")
    top = int(_safe(mixer.trackCount) or 127) - 2
    out = []
    for i in range(top + 1):
        name = mixer.getTrackName(i)
        if not include_empty and (not name or name.startswith("Insert ")) and i != 0:
            continue
        info = _mx_info(i)
        if layout:
            _mx_routing_and_slots(info, top, can_route)
            info["master_send_level"] = (_safe(mixer.getRouteToLevel, i, 0)
                                         if 0 in (info["sends"] or []) and hasattr(mixer, "getRouteToLevel")
                                         else None)
            eq = _safe(h_mixer_get_eq, {"track": i}) or {}
            # A flat but retuned band is still a customized insert.
            eq_default = len(eq.get("bands", [])) == 3 and all(
                b["gain"] == 0.5 and abs((b["freq_hz"] or 0) - hz) < 1
                and abs((b["bandwidth"] or 0) - 0.267) < 0.002
                for b, hz in zip(eq["bands"], (90, 1500, 8000)))
            info["customized"] = (
                bool(info["slots"]) or info["slots_enabled"] is False or not eq_default
                or info["color"] != "#636C71" or abs(info["volume"] - 0.8) > 0.0001
                or any(info[key] for key in ("pan", "stereo_separation", "is_armed"))
                or any(_safe(getattr(mixer, fn), i) for fn in (
                    "isTrackRevPolarity", "isTrackSwapChannels", "isTrackMuteLock") if hasattr(mixer, fn)))
        out.append(info)
    return {"tracks": out, **({"routing_known": can_route and all(
                                  t["sends"] is not None for t in out if t["index"]),
                              "named_colors": {name: _int_to_color_hex(value)
                                               for name, value in _NAMED_COLORS.items()}} if layout else {})}


def h_mixer_set_volume(p):
    mixer.setTrackVolume(_mixer_track(p["track"]), _float_arg(p["volume"], "volume"))
    return _mx_info(_mixer_track(p["track"]))


def h_mixer_set_pan(p):
    mixer.setTrackPan(_mixer_track(p["track"]), _float_arg(p["pan"], "pan"))
    return _mx_info(_mixer_track(p["track"]))


def h_mixer_mute(p):
    tr = _mixer_track(p["track"]); muted = p.get("muted")
    if muted is None:
        mixer.muteTrack(tr, -1)
    else:
        mixer.muteTrack(tr, 1 if muted else 0)
    return _mx_info(tr)


def h_mixer_solo(p):
    tr = _mixer_track(p["track"]); solo = p.get("solo")
    mode = _int_arg(p.get("mode", 3), "mode")
    if solo is None:
        mixer.soloTrack(tr, -1, mode)
    else:
        mixer.soloTrack(tr, 1 if solo else 0, mode)
    return _mx_info(tr)


def h_mixer_arm(p):
    tr = _mixer_track(p["track"]); armed = p.get("armed")
    # armTrack(index) is toggle-only (no value arg), so honour an explicit
    # desired state by toggling only when it differs from the current state.
    is_armed = mixer.isTrackArmed(tr) == 1
    if armed is None or bool(armed) != is_armed:
        mixer.armTrack(tr)
    return _mx_info(tr)


def h_mixer_set_name(p):
    mixer.setTrackName(_mixer_track(p["track"]), p.get("name", ""))
    return _mx_info(_mixer_track(p["track"]))


def h_mixer_set_color(p):
    mixer.setTrackColor(_mixer_track(p["track"]), _color_to_int(p["color"], strict=True))
    return _mx_info(_mixer_track(p["track"]))


def h_mixer_color_value(p):
    return {"color": _int_to_color_hex(_color_to_int(p["color"], strict=True))}


def h_mixer_set_stereo_sep(p):
    mixer.setTrackStereoSep(_mixer_track(p["track"]), _float_arg(p["separation"], "separation"))
    return _mx_info(_mixer_track(p["track"]))


def h_mixer_set_send_level(p):
    src = _mixer_track(p["src_track"]); dst = _mixer_track(p["dst_track"]); lvl = _float_arg(p["level"], "level")
    # ensure the route exists, then set its level
    mixer.setRouteTo(src, dst, True, False)
    if hasattr(mixer, "setRouteToLevel"):
        mixer.setRouteToLevel(src, dst, lvl)
    mixer.afterRoutingChanged()
    return {"src": src, "dst": dst,
            "level": mixer.getRouteToLevel(src, dst) if hasattr(mixer, "getRouteToLevel") else lvl}


def h_mixer_route(p):
    enabled = bool(p.get("enabled", True))
    mixer.setRouteTo(_mixer_track(p["src_track"]), _mixer_track(p["dst_track"]), enabled, False)
    mixer.afterRoutingChanged()
    return {"enabled": enabled,
            "active": mixer.getRouteSendActive(_mixer_track(p["src_track"]), _mixer_track(p["dst_track"]))
            if hasattr(mixer, "getRouteSendActive") else None}


MIXER_SLOT_COUNT = 10


def _slot_count(tr):
    """Current FX slot capacity of mixer track `tr` (10 when mixer.getSlotCount is absent).

    FL Studio 2026.2 adds dynamic per-track FX racks (up to 25 slots) and
    `mixer.getSlotCount(index) -> int` (still reporting API version 45).
    """
    getter = getattr(mixer, "getSlotCount", None)
    if callable(getter):
        count = _safe(getter, tr)
        if isinstance(count, int) and not isinstance(count, bool) and count >= 0:
            return count
    return MIXER_SLOT_COUNT


def _bool_or_none(value):
    return None if value is None else bool(value)


def _slot_event(tr, slot, name):
    """REC event of an FX slot control (REC_Plug_Mute = on/off, REC_Plug_MixLevel = dry/wet)."""
    offset = getattr(midi, name, None)  # FL's midi.py has both; the API stubs lack them
    if offset is None:
        raise ValueError("midi.%s is not available on this FL version" % name)
    return mixer.getTrackPluginId(tr, slot) + offset


def _slot_enabled(tr, slot):
    # The slot's "mute" control is really its on/off switch: 1 = on.
    value = _safe(lambda: device.getLinkedValue(_slot_event(tr, slot, "REC_Plug_Mute")))
    return None if value is None else value >= 0.5


def _slot_mix(tr, slot):
    if hasattr(mixer, "getPluginMixLevel"):  # API 37+
        value = _safe(mixer.getPluginMixLevel, tr, slot)
        if value is not None:
            return float(value)
    value = _safe(lambda: device.getLinkedValue(_slot_event(tr, slot, "REC_Plug_MixLevel")))
    return None if value is None else float(value)


def _slot_names(tr, count=None):
    names = {}
    for s in range(_slot_count(tr) if count is None else count):
        if _safe(plugins.isValid, tr, s, False):
            names[s] = _safe(plugins.getPluginName, tr, s, 0, False)
    return names


def _check_slot(tr, slot):
    if isinstance(slot, bool):
        raise ValueError("slot must be an integer")
    slot = int(slot)
    count = _slot_count(tr)
    if count <= 0:
        raise ValueError("mixer track %d has no FX slots" % tr)
    if not 0 <= slot < count:
        raise ValueError("slot must be 0-%d" % (count - 1))
    if not plugins.isValid(tr, slot, False):
        raise ValueError("FX slot %d of mixer track %d is empty" % (slot, tr))
    return slot


def h_mixer_fx_slots(p):
    tr = _mixer_track(p["track"])
    slots = []
    for s in range(_slot_count(tr)):
        try:
            pid = mixer.getTrackPluginId(tr, s)
            valid = plugins.isValid(tr, s, False)
            slot = {"slot": s, "plugin_id": pid, "valid": bool(valid),
                    "name": plugins.getPluginName(tr, s, 0, False) if valid else None}
            if valid:
                slot["enabled"] = _slot_enabled(tr, s)
                slot["mix"] = _slot_mix(tr, s)
            slots.append(slot)
        except Exception:
            slots.append({"slot": s, "plugin_id": -1, "valid": False, "name": None})
    return {"slots": slots, "slots_enabled": _bool_or_none(_safe(mixer.isTrackSlotsEnabled, tr))}


def h_mixer_set_slot(p):
    """Turn one FX slot on or off and/or set its Mix (dry/wet) knob, 0..1."""
    tr = _mixer_track(p["track"])
    slot = _check_slot(tr, p["slot"])
    flags = midi.REC_Control | midi.REC_UpdateValue | midi.REC_UpdateControl
    enabled = p.get("enabled")
    if enabled is not None:
        general.processRECEvent(_slot_event(tr, slot, "REC_Plug_Mute"),
                                midi.FromMIDI_Max if enabled else 0, flags)
    mix = p.get("mix")
    if mix is not None:
        mix = min(1.0, max(0.0, float(mix)))
        if hasattr(mixer, "setPluginMixLevel"):  # API 37+
            mixer.setPluginMixLevel(tr, slot, mix)
        else:
            general.processRECEvent(_slot_event(tr, slot, "REC_Plug_MixLevel"),
                                    int(round(mix * midi.FromMIDI_Max)), flags)
    # FL applies new slot values after this callback returns, so a read here
    # could show the old ones: report the values that were set.
    return {"track": tr, "slot": slot, "name": plugins.getPluginName(tr, slot, 0, False),
            "enabled": _slot_enabled(tr, slot) if enabled is None else bool(enabled),
            "mix": _slot_mix(tr, slot) if mix is None else mix}


def h_mixer_set_slots_enabled(p):
    """The track's "enable effects slots" switch, which bypasses all FX slots at once."""
    tr = _mixer_track(p["track"])
    enabled = bool(p.get("enabled", True))
    mixer.enableTrackSlots(tr, enabled)
    return {"track": tr, "slots_enabled": enabled}


def _fl_data_system_dir(p):
    """FL's Data/System folder: launchAudioEditor takes presets relative to it."""
    # midi.py lives in <FL Studio>/Shared/Python/Lib of the FL that runs this
    # script. Split the path as a string: the sandbox has no os.stat, so no
    # isdir() probing. The server's fl_dir (from the registry, which every
    # installed FL version shares) is only the fallback.
    midi_file = getattr(midi, "__file__", None)
    parts = os.path.abspath(midi_file).replace("\\", "/").split("/") if midi_file else []
    if "Shared" in parts:
        root = "/".join(parts[:len(parts) - 1 - parts[::-1].index("Shared")])
    else:
        root = p.get("fl_dir")
    return os.path.join(root, "Data", "System") if root else None


def h_mixer_load_effect(p):
    """Load a plugin preset (.fst, e.g. from FL's Plugin database) into the next free FX slot.

    The scripting API has no "load plugin" call, but the audio editor launcher
    (which the Mackie script uses to put Edison on a track) loads any .fst preset
    into the track's next free slot, given a path relative to FL's Data/System.
    """
    tr = _mixer_track(p["track"])
    preset = str(p.get("preset") or "")
    if not preset.lower().endswith(".fst") or not os.path.isabs(preset):
        raise _RejectedBeforeDispatch("preset must be an absolute path to an .fst file")
    count = _slot_count(tr)
    if count <= 0:
        raise _RejectedBeforeDispatch("mixer track %d has no FX slots" % tr)
    before = _slot_names(tr, count)
    if len(before) >= count:
        raise _RejectedBeforeDispatch("all %d FX slots of mixer track %d are full" % (count, tr))
    data_system = _fl_data_system_dir(p)
    if not data_system:
        return {"ok": False, "unchanged": True, "error": "FL Studio's install folder is unknown",
                "hint": "pass fl_dir, the folder that contains FL's Data and Shared folders"}
    try:
        relative = os.path.relpath(preset, data_system)
    except ValueError:
        # FL only takes a path relative to Data/System, and none reaches another
        # drive. The server copies the preset to FL's drive and asks again.
        return {"ok": False, "unchanged": True, "track": tr, "other_drive": True, "data_system": data_system,
                "error": "the preset is on another drive than FL Studio",
                "hint": "copy the .fst to the drive FL Studio is installed on"}
    ui.launchAudioEditor(False, "", tr, relative, "")
    after = _slot_names(tr)
    loaded = [{"slot": s, "name": name} for s, name in sorted(after.items())
              if s not in before or before[s] != name]
    if not loaded:
        return {"ok": False, "track": tr, "error": "FL Studio did not load %s" % preset,
                "hint": "check that the .fst file exists and loads when dragged onto the mixer track"}
    return {"ok": True, "track": tr, "track_name": mixer.getTrackName(tr), "loaded": loaded}


def _read_track_peaks(tr, left_mode, right_mode):
    return float(mixer.getTrackPeaks(tr, left_mode)), float(mixer.getTrackPeaks(tr, right_mode))


def h_mixer_peaks(p):
    """Current output peaks (linear, 1.0 = 0 dBFS) of one or all mixer tracks.

    FL's peak storage is written by the audio thread while this handler reads
    it on the script thread with no synchronization, so a transient
    inconsistent read can surface an impossible value (seen live 2026-12-28:
    master "4.2184" = +12.5 dB while a -1 dB limiter was engaged and every
    other read was <= -3 dB; exact micro-mechanism unproven - aligned float
    reads are normally atomic - so the guard is mechanism-agnostic).
    Meters hold real peaks far longer than 30 ms, so any over-unity read is
    re-read once: if it vanishes it was a transient artifact and the re-read
    value replaces it; if it persists it is reported with suspect=True so
    callers flag a genuinely over-unity meter instead of silently trusting
    it."""
    left_mode = getattr(midi, "PEAK_L", 0)
    right_mode = getattr(midi, "PEAK_R", 1)
    if p.get("track") is not None:
        tracks = [_mixer_track(p["track"])]
    else:
        tracks = range(int(_safe(mixer.trackCount) or 127) - 1)
    out = []
    hot = []
    first = {}
    for tr in tracks:
        left, right = _read_track_peaks(tr, left_mode, right_mode)
        first[tr] = (left, right)
        if max(left, right) > 1.0:
            hot.append(tr)
    if hot:
        # One settle sleep per CALL, not per track: a slammed mix can hold
        # every insert over unity and a per-track sleep would multiply the
        # script-callback stall by the track count.
        time.sleep(0.03)
    for tr in tracks:
        left, right = first[tr]
        suspect = False
        if tr in hot:
            left, right = _read_track_peaks(tr, left_mode, right_mode)
            suspect = max(left, right) > 1.0
        if p.get("track") is None and not p.get("include_silent") and max(left, right) <= 0:
            continue
        entry = {"track": tr, "name": mixer.getTrackName(tr), "left": left, "right": right}
        if suspect:
            entry["suspect"] = True
        out.append(entry)
    return {"tracks": out, "playing": bool(_safe(transport.isPlaying))}


# FL's fader law, which fits FL 26.1.7's dB readout within 0.001 dB: the linear gain is
# (e^(kv) - 1) / (e^(0.8k) - 1) with k = 2.9974 for a fader position v in 0..1,
# so 0.8 is 0 dB and 1.0 is about +5.6 dB.
_FADER_CURVE = 2.9974
_FADER_UNITY = 0.8


def _fader_db(v):
    unity = math.exp(_FADER_CURVE * _FADER_UNITY) - 1.0
    gain = (math.exp(_FADER_CURVE * v) - 1.0) / unity
    return 20.0 * math.log10(gain) if gain > 0 else float("-inf")


def _fader_position(db):
    unity = math.exp(_FADER_CURVE * _FADER_UNITY) - 1.0
    return math.log(1.0 + (10.0 ** (db / 20.0)) * unity) / _FADER_CURVE


def h_mixer_set_volume_db(p):
    """Set a fader to a level in dB. FL's dB readback lags within a callback, so the
    position comes from the fader law and the server reads the result back."""
    tr = _mixer_track(p["track"])
    want = _float_arg(p["db"], "db")
    if math.isnan(want):
        raise ValueError("db must be a number")
    top = _fader_db(1.0)
    v = 0.0 if want == float("-inf") else min(1.0, _fader_position(min(want, top)))
    mixer.setTrackVolume(tr, v)
    return {"track": tr, "volume": v, "expected_db": round(_fader_db(v), 2) if v > 0 else None,
            "clamped": want > top + 0.005}


def _mx_routing_and_slots(info, top, can_route):
    tr = info["index"]
    info["sends"] = None
    if can_route and tr:
        sends = []
        for dst in range(top + 1):
            if dst == tr:
                continue
            active = _safe(mixer.getRouteSendActive, tr, dst)
            if active is None:
                break
            if active:
                sends.append(dst)
        else:
            info["sends"] = sends
    info["slots"] = [{"slot": s, "name": name, "enabled": _slot_enabled(tr, s)}
                     for s, name in sorted(_slot_names(tr).items())]
    info["slots_enabled"] = _bool_or_none(_safe(mixer.isTrackSlotsEnabled, tr))


def _mx_eq_summary(tr):
    if not all(hasattr(mixer, fn) for fn in ("getEqGain", "getEqFrequency")):
        return None
    bands = []
    for b in range(3):
        gain = _safe(mixer.getEqGain, tr, b, 1)
        freq = _safe(mixer.getEqFrequency, tr, b, 1)
        if gain is None or freq is None or not math.isfinite(gain) or not math.isfinite(freq):
            return None
        bands.append({"band": b, "gain_db": gain, "freq_hz": freq})
    return bands


def h_mixer_snapshot(p):
    """Everything a mix review needs, in one callback: every track's fader, peaks, sends and
    FX slots, plus which insert each channel feeds."""
    top = int(_safe(mixer.trackCount) or 127) - 2
    left_mode = getattr(midi, "PEAK_L", 0)
    right_mode = getattr(midi, "PEAK_R", 1)
    can_route = hasattr(mixer, "getRouteSendActive")
    # Same transient-read guard as h_mixer_peaks, with one settle sleep per
    # CALL: re-read only the over-unity tracks once, 30 ms later.
    peaks = {}
    for tr in range(top + 1):
        peaks[tr] = (float(_safe(mixer.getTrackPeaks, tr, left_mode) or 0.0),
                     float(_safe(mixer.getTrackPeaks, tr, right_mode) or 0.0))
    if any(max(v) > 1.0 for v in peaks.values()):
        time.sleep(0.03)
        for tr in [t for t, v in peaks.items() if max(v) > 1.0]:
            # Raw re-read (no _safe) for the hot tracks the first pass DID
            # see: a re-read failure surfaces instead of masking a genuinely
            # hot track as silent. (A first-pass failure is absorbed by _safe
            # to 0.0 - pre-existing snapshot semantics - so that track never
            # reaches the hot list.)
            peaks[tr] = _read_track_peaks(tr, left_mode, right_mode)
    tracks = []
    for tr in range(top + 1):
        info = _mx_info(tr)
        peak_l, peak_r = peaks[tr]
        info["peak"] = max(peak_l, peak_r)
        if info["peak"] > 1.0:
            info["peak_suspect"] = True
        _mx_routing_and_slots(info, top, can_route)
        eq = _mx_eq_summary(tr)
        if eq is not None:
            info["eq"] = eq
        tracks.append(info)
    chans = []
    for i in range(channels.channelCount(True)):
        chans.append({"index": i, "name": _safe(channels.getChannelName, i, True),
                      "fx_track": _safe(channels.getTargetFxTrack, i, True),
                      "muted": bool(_safe(channels.isChannelMuted, i, True))})
    return {"tracks": tracks, "channels": chans, "playing": bool(_safe(transport.isPlaying)),
            "routing_known": can_route and all(t["sends"] is not None for t in tracks if t["index"])}


def h_mixer_checkpoint_track(p):
    tr = _mixer_track(p["track"])
    state = _mx_info(tr)
    if state["volume_db"] is not None and not math.isfinite(state["volume_db"]):
        state["volume_db"] = None
    fx = h_mixer_fx_slots({"track": tr})
    state["slots_enabled"] = fx["slots_enabled"]
    state["slots"] = {str(s["slot"]): {"name": s["name"], "enabled": s["enabled"], "mix": s["mix"]}
                      for s in fx["slots"] if s["valid"]}
    state["eq"] = {str(b["band"]): {key: b[key] for key in ("gain", "frequency", "bandwidth")}
                   for b in h_mixer_get_eq({"track": tr}).get("bands", [])}
    state["routes"] = None
    if hasattr(mixer, "getRouteSendActive") and tr:
        state["routes"] = {str(dst): (mixer.getRouteToLevel(tr, dst) if hasattr(mixer, "getRouteToLevel")
                                      else None) for dst in range(mixer.trackCount() - 1)
                           if dst != tr and mixer.getRouteSendActive(tr, dst)}
    return state


def h_mixer_select(p):
    mixer.setActiveTrack(_mixer_track(p["track"]))
    return {"selected": _mixer_track(p["track"])}


def _missing_eq_reader():
    return next((name for name in ("getEqGain", "getEqFrequency", "getEqBandwidth")
                 if not hasattr(mixer, name)), None)


def h_mixer_get_eq(p):
    missing = _missing_eq_reader()
    if missing:
        return _unsupported("Reading mixer EQ", "mixer." + missing)
    tr = _mixer_track(p["track"])
    band_count = mixer.getEqBandCount() if hasattr(mixer, "getEqBandCount") else 3
    bands = []
    for b in range(band_count):
        bands.append({
            "band": b,
            "gain": _safe(mixer.getEqGain, tr, b),
            "gain_db": _safe(mixer.getEqGain, tr, b, 1),
            "freq_hz": _safe(mixer.getEqFrequency, tr, b, 1),
            "frequency": _safe(mixer.getEqFrequency, tr, b),
            "bandwidth": _safe(mixer.getEqBandwidth, tr, b),
        })
    return {"bands": bands, "band_count": band_count}


def h_mixer_set_eq_band(p):
    tr = _mixer_track(p["track"])
    band = _int_arg(p["band"], "band")
    missing = _missing_eq_reader()
    if missing:
        return _unsupported("Reading mixer EQ", "mixer." + missing)
    band_count = mixer.getEqBandCount() if hasattr(mixer, "getEqBandCount") else 3
    if not 0 <= band < (band_count or 3):
        raise ValueError("EQ band out of range")
    if p.get("gain_db") is not None and p.get("gain") is not None:
        raise ValueError("Supply only one of gain and gain_db")
    if p.get("freq_hz") is not None and p.get("frequency") is not None:
        raise ValueError("Supply only one of frequency and freq_hz")
    for field in ("gain", "gain_db", "frequency", "freq_hz", "bandwidth"):
        if p.get(field) is not None and not math.isfinite(float(p[field])):
            raise ValueError("%s must be a finite number" % field)
    if p.get("freq_hz") is not None and _float_arg(p["freq_hz"], "freq_hz") <= 0:
        raise ValueError("freq_hz must be positive")
    for field, setter in (("gain", "setEqGain"), ("gain_db", "setEqGain"),
                          ("frequency", "setEqFrequency"), ("freq_hz", "setEqFrequency"),
                          ("bandwidth", "setEqBandwidth")):
        if p.get(field) is not None and not hasattr(mixer, setter):
            return _unsupported("Writing mixer EQ", "mixer." + setter)
    if p.get("freq_hz") is not None:
        original_freq = mixer.getEqFrequency(tr, band)

        def frequency_at(value):
            mixer.setEqFrequency(tr, band, value)
            try:
                return mixer.getEqFrequency(tr, band, 1)
            except TypeError:
                return None

        found = _bisect_control(frequency_at, _float_arg(p["freq_hz"], "freq_hz"))
        if found is None:
            mixer.setEqFrequency(tr, band, original_freq)
            return _unsupported("Setting mixer EQ in Hz", "mixer.getEqFrequency(track, band, 1)")
        mixer.setEqFrequency(tr, band, found[0])
    elif p.get("frequency") is not None:
        mixer.setEqFrequency(tr, band, _float_arg(p["frequency"], "frequency"))
    if p.get("gain_db") is not None:
        mixer.setEqGain(tr, band, max(0., min(1., (_float_arg(p["gain_db"], "gain_db") + 18.) / 36.)))
    elif p.get("gain") is not None:
        mixer.setEqGain(tr, band, _float_arg(p["gain"], "gain"))
    if p.get("bandwidth") is not None:
        mixer.setEqBandwidth(tr, band, max(0., min(1., _float_arg(p["bandwidth"], "bandwidth"))))
    return h_mixer_get_eq({"track": tr})


def h_mixer_link_channel(p):
    """Link a channel to a mixer track. `mode` legacy param is kept for API compat."""
    ch = p["channel"]; tr = _mixer_track(p["track"])
    if not 0 <= ch < channels.channelCount(True):
        raise _RejectedBeforeDispatch("Channel index out of range")
    select = p.get("select", False)
    if hasattr(mixer, "linkChannelToTrack"):
        # Native mixer linking takes an index relative to the current group.
        matches = [i for i in range(channels.channelCount())
                   if channels.getChannelIndex(i) == ch]
        if len(matches) != 1:
            raise _RejectedBeforeDispatch("Open the Channel Rack group containing the unique target channel")
        mixer.linkChannelToTrack(matches[0], tr, select)
    else:
        if select:
            raise _RejectedBeforeDispatch("Native mixer link selection unavailable")
        _set_target_fx_track(ch, tr)
    observed = channels.getTargetFxTrack(ch, True)
    if observed != tr:
        return {"ok": False, "status": "unknown", "error": "Mixer link readback mismatch",
                "channel": ch, "requested": tr, "track": observed}
    return {"channel": ch, "track": observed, "verified": True}


# ---- plugins ---------------------------------------------------------------

def _resolve_plugin_loc(p):
    location = p.get("location", "channel")
    slot = _int_arg(p.get("slot", -1), "slot")
    index = _int_arg(p["index"], "index")
    # plugins.* API: (index, slot, useGlobalIndex)
    useGlobal = (location == "channel")
    return index, slot, useGlobal


def _plugin_target(p):
    """(index, slot, useGlobal) of a loaded plugin, or (None, structured error)."""
    idx, slot, ug = _resolve_plugin_loc(p)
    if plugins.isValid(idx, slot, ug):
        return (idx, slot, ug), None
    where = ("channel %d" % idx) if ug else ("mixer track %d slot %d" % (idx, slot))
    return None, {"ok": False, "error": "no plugin at " + where,
                  "hint": "Samplers and audio clips have no plugin parameters. "
                          "channel_info reports type 2 for plugin channels; "
                          "plugin_list_mixer_track lists a mixer track's effect slots."}


def _param_value_string(param, idx, slot, ug):
    """plugins.getParamValueString. The stubs and older FL take (param, index, slot,
    pickupMode, useGlobalIndex); FL 26.1.7 takes at most 4 arguments and raises
    TypeError for 5. Try 5 first: 4 arguments on an older FL would silently pass
    useGlobalIndex as pickupMode."""
    try:
        return plugins.getParamValueString(param, idx, slot, 0, ug)
    except TypeError:
        return plugins.getParamValueString(param, idx, slot, ug)


# --- real-unit values: "-6 dB", "2.5 kHz", "120 ms", "30%" ---------------------

_AMOUNT_RE = re.compile(r"([-+]?(?:inf|∞|\d+(?:\.\d*)?|\.\d+))\s*([a-z%]*)")
_RATIO_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*:\s*(\d+(?:\.\d+)?)\s*$")
_PARAM_UNIT_RE = re.compile(r"[\[(]\s*([a-z%]+)\s*[\])]\s*$", re.I)
_UNIT_BASE = {"khz": ("hz", 1000.0), "hz": ("hz", 1.0), "ms": ("s", 0.001), "s": ("s", 1.0),
              "sec": ("s", 1.0), "secs": ("s", 1.0), "seconds": ("s", 1.0),
              "db": ("db", 1.0), "dbfs": ("db", 1.0), "%": ("%", 1.0), "st": ("st", 1.0),
              "semitones": ("st", 1.0), "cents": ("cents", 1.0), "ct": ("cents", 1.0)}


def _parse_amount(text):
    """'-6.0 dB' -> (-6.0, 'db'), '2.5 kHz' -> (2500.0, 'hz'), '120 ms' -> (0.12, 's'),
    '-inf dB' -> (-inf, 'db'). Units FL shows that aren't listed keep their own name.
    None when the text has no number (e.g. "Off")."""
    if text is None:
        return None
    s = str(text).strip().lower().replace("−", "-").replace(",", ".")
    m = _AMOUNT_RE.search(s)
    if not m:
        return None
    num, unit = m.group(1), m.group(2)
    if "inf" in num or "∞" in num:
        value = float("-inf") if num.startswith("-") else float("inf")
    else:
        value = float(num)
    base, scale = _UNIT_BASE.get(unit, (unit, 1.0))
    return value * scale, base


def _param_display_unit(pid, idx, slot, ug):
    name = _safe(plugins.getParamName, pid, idx, slot, ug)
    if not isinstance(name, str):
        return ""
    match = _PARAM_UNIT_RE.search(name)
    if match:
        return match.group(1).lower()
    return "ratio" if re.search(r"\bratio\b", name, re.IGNORECASE) else ""


def _param_amount(text, unit, display_unit=""):
    # Fruity Limiter displays expansion as 1:X and compression as X:1.
    if unit == "ratio":
        ratio = _RATIO_RE.fullmatch(str(text).replace(",", "."))
        if ratio:
            left, right = map(float, ratio.groups())
            return left / right if right else None
    amount = _parse_amount(text)
    if amount is None:
        return None
    value, actual_unit = amount
    if not unit or actual_unit == unit or (unit == "ratio" and actual_unit == "x"):
        return value
    if not actual_unit and _AMOUNT_RE.fullmatch(str(text).strip().lower().replace("−", "-").replace(",", ".")):
        base, scale = _UNIT_BASE.get(display_unit, (display_unit, 1.0))
        if base == unit:
            return value * scale
    return None


def _bisect_control(probe, want, steps=40):
    """Find the normalized 0..1 value whose reading (probe(v) -> float or None) is closest
    to `want`, assuming the reading moves monotonically with v. Returns (value, reading, clamped)."""
    low, high = probe(0.0), probe(1.0)
    if low is None or high is None:
        return None
    ascending = high >= low
    if (want <= low) == ascending or want == low:
        return 0.0, low, want != low
    if (want >= high) == ascending or want == high:
        return 1.0, high, want != high
    lo, hi = 0.0, 1.0
    for _ in range(steps):
        mid = (lo + hi) / 2.0
        reading = probe(mid)
        if reading is None:
            break
        if (reading < want) == ascending:
            lo = mid
        else:
            hi = mid
        if hi - lo < 1e-7:
            break
    best = min((lo, hi), key=lambda v: abs((probe(v) or 0.0) - want))
    return best, probe(best), False


def _close_enough(got, want, unit=""):
    # Display values quantize by plugin and unit. In seconds a 0.05 absolute
    # tolerance would accept a 0 ms attack in place of a 50 ms one.
    absolute = {"s": 0.003, "%": 0.51, "ratio": 0.051}.get(unit, 0.05)
    return got is not None and abs(got - want) <= max(absolute, abs(want) * 0.01)


def h_plugins_fpc_pads(p):
    index = _int_arg(p["index"], "index")
    if not 0 <= index < channels.channelCount(True):
        raise _RejectedBeforeDispatch("Channel index out of range")
    fields = ("PAD_Count", "PAD_Semitone", "PAD_Color", "PAD_Empty", "PAD_Muted")
    if not hasattr(plugins, "getPadInfo") or not all(hasattr(midi, k) for k in fields):
        return _unsupported("Reading drum pads", "plugins.getPadInfo and PAD_* constants")
    try:
        count = plugins.getPadInfo(index, -1, midi.PAD_Count, 0, True) if plugins.isValid(index, -1, True) else 0
    except RuntimeError:
        count = 0  # Some FL generators reject pad queries.
    if count <= 0:
        return {"ok": False, "error": "Channel has no supported drum pads",
                "hint": "Choose the global index of an FPC channel."}
    pads = []
    for pad in range(count):
        def read(option):
            return plugins.getPadInfo(index, -1, option, pad, True)
        pads.append({"pad": pad, "semitone": read(midi.PAD_Semitone),
                     "color": _int_to_color_hex(read(midi.PAD_Color)),
                     "empty": bool(read(midi.PAD_Empty)), "muted": bool(read(midi.PAD_Muted))})
    return {"index": index, "count": count, "pads": pads}


def h_plugins_is_valid(p):
    idx, slot, ug = _resolve_plugin_loc(p)
    return {"valid": plugins.isValid(idx, slot, ug) == 1}


def h_plugins_name(p):
    target, error = _plugin_target(p)
    if error:
        return error
    idx, slot, ug = target
    return {"name": plugins.getPluginName(idx, slot, 0, ug)}


def h_plugins_param_count(p):
    target, error = _plugin_target(p)
    if error:
        return error
    idx, slot, ug = target
    return {"count": plugins.getParamCount(idx, slot, ug)}


def h_plugins_params(p):
    target, error = _plugin_target(p)
    if error:
        return error
    idx, slot, ug = target
    limit = _int_arg(p.get("limit", 128), "limit")
    offset = _int_arg(p.get("offset", 0), "offset")
    n = plugins.getParamCount(idx, slot, ug)
    out = []
    for i in range(offset, min(offset + limit, n)):
        try:
            out.append({
                "idx": i,
                "name": plugins.getParamName(i, idx, slot, ug),
                "value": plugins.getParamValue(i, idx, slot, ug),
                "value_string": _param_value_string(i, idx, slot, ug),
            })
        except Exception as e:
            out.append({"idx": i, "error": "%s: %s" % (type(e).__name__, e)})
    return {"total": n, "params": out}


def h_plugins_get_param(p):
    target, error = _plugin_target(p)
    if error:
        return error
    idx, slot, ug = target
    pid = _int_arg(p["param"], "param")
    result = {
        "value": plugins.getParamValue(pid, idx, slot, ug),
        "value_string": _param_value_string(pid, idx, slot, ug),
    }
    if p.get("target") is not None:
        target = _parse_amount(p["target"])
        if target is None:
            raise ValueError("Expected a numeric parameter target with optional units")
        reading = _param_amount(result["value_string"], target[1], _param_display_unit(pid, idx, slot, ug))
        result["verified"] = _close_enough(reading, *target)
    return result


def h_plugins_set_param(p):
    target, error = _plugin_target(p)
    if error:
        return error
    idx, slot, ug = target
    pid = _int_arg(p["param"], "param"); v = _float_arg(p["value"], "value")
    # setParamValue(value, paramIndex, index, slotIndex, pickupMode, useGlobalIndex)
    # — pickupMode comes BEFORE useGlobalIndex; keep pickup off (0).
    plugins.setParamValue(v, pid, idx, slot, 0, ug)
    # Mixer effects report the old getParamValue until the next callback, while
    # the value string is already current (FL 26.1.7), so echo the value set.
    return {
        "value": v,
        "value_string": _param_value_string(pid, idx, slot, ug),
    }


def h_plugins_set_param_value(p):
    """Set a parameter to a real-unit value ("-6 dB", "2.5 kHz", "30%") by searching the
    normalized value whose display text matches. FL's display string updates inside the
    callback, so the whole search runs in this one call."""
    target, error = _plugin_target(p)
    if error:
        return error
    idx, slot, ug = target
    pid = _int_arg(p["param"], "param")
    want = _parse_amount(p.get("target"))
    if want is None or want[0] in (float("inf"), float("-inf")):
        raise ValueError("target must be a number with an optional unit, e.g. '-6 dB', '2.5 kHz', "
                         "'120 ms' or '30%%' (got %r)" % (p.get("target"),))
    original = plugins.getParamValue(pid, idx, slot, ug)
    display_unit = _param_display_unit(pid, idx, slot, ug)
    current_display = _param_value_string(pid, idx, slot, ug)
    current_amount = _parse_amount(current_display)
    if (want[1] and current_amount is not None and not current_amount[1]
            and _param_amount(current_display, want[1], display_unit) is None):
        return {"ok": False, "error": f"Parameter display {current_display!r} has no compatible unit for {p['target']!r}.",
                "hint": "Use a parameter with a recognized unit or set a normalized value with plugin_set_param."}
    shown = {}

    def read(v):
        plugins.setParamValue(v, pid, idx, slot, 0, ug)
        text = _param_value_string(pid, idx, slot, ug)
        shown[v] = text
        return _param_amount(text, want[1], display_unit)

    found = _bisect_control(read, want[0])
    if found is None or (shown.get(0.0) == shown.get(1.0) and not _close_enough(found[1], *want)):
        plugins.setParamValue(original, pid, idx, slot, 0, ug)
        return {"ok": False, "error": "parameter shows %r and %r at its ends, not a number in %r"
                % (shown.get(0.0), shown.get(1.0), want[1] or "any unit"),
                "hint": "Read it with plugin_get_param and set a normalized value with plugin_set_param."}
    value, reading, clamped = found
    plugins.setParamValue(value, pid, idx, slot, 0, ug)
    return {"value": value, "value_string": _param_value_string(pid, idx, slot, ug),
            "target": p.get("target"), "clamped": clamped,
            "verified": _close_enough(reading, *want),
            "range": [shown.get(0.0), shown.get(1.0)]}


def h_plugins_find_param(p):
    target, error = _plugin_target(p)
    if error:
        return error
    idx, slot, ug = target
    needle = (p.get("name_contains") or "").lower()
    n = plugins.getParamCount(idx, slot, ug)
    hits = []
    for i in range(n):
        try:
            nm = plugins.getParamName(i, idx, slot, ug)
            if needle in nm.lower():
                hits.append({"idx": i, "name": nm,
                             "value": plugins.getParamValue(i, idx, slot, ug)})
        except Exception:
            pass
    return {"matches": hits}


def h_plugins_preset_count(p):
    target, error = _plugin_target(p)
    if error:
        return error
    idx, slot, ug = target
    return {"count": plugins.getPresetCount(idx, slot, ug)}


def h_plugins_next_preset(p):
    target, error = _plugin_target(p)
    if error:
        return error
    idx, slot, ug = target
    plugins.nextPreset(idx, slot, ug)
    return {"ok": True}


def h_plugins_prev_preset(p):
    target, error = _plugin_target(p)
    if error:
        return error
    idx, slot, ug = target
    plugins.prevPreset(idx, slot, ug)
    return {"ok": True}


def h_plugins_set_preset(p):
    idx, slot, ug = _resolve_plugin_loc(p)
    preset = _int_arg(p["preset"], "preset")
    if not hasattr(plugins, "setPreset"):
        return {"ok": False, "unchanged": True,
                "error": "plugins.setPreset is not exposed by FL's Python API; "
                         "step presets with plugin_next_preset / plugin_prev_preset."}
    plugins.setPreset(preset, idx, slot, ug)
    return {"ok": True, "preset": preset}


def h_plugins_show_editor(p):
    idx, slot, ug = _resolve_plugin_loc(p)
    show = p.get("show")
    try:
        # showEditor(index, value=-1, useGlobalIndex): value -1 toggles.
        channels.showEditor(idx, -1 if show is None else (1 if show else 0), ug)
    except Exception:
        pass
    return {"ok": True}


def h_plugins_describe_params(p):
    """Read-only descriptor sweep: name, normalized value and display text per
    parameter (paged). Endpoint probing mutates, so it is a separate write
    action (plugins.probeParamEndpoints)."""
    target, error = _plugin_target(p)
    if error:
        return error
    idx, slot, ug = target
    count = plugins.getParamCount(idx, slot, ug)
    limit = max(1, min(_int_arg(p.get("limit", 128), "limit"), 512))
    offset = max(0, _int_arg(p.get("offset", 0), "offset"))
    params = []
    unnamed = 0
    for pid in range(offset, min(offset + limit, count)):
        name = _safe(plugins.getParamName, pid, idx, slot, ug)
        if not isinstance(name, str) or not name:
            # VSTs expose up to 4240 slots, most of them empty ("" names).
            unnamed += 1
            continue
        entry = {"idx": pid, "name": name}
        try:
            entry["value"] = plugins.getParamValue(pid, idx, slot, ug)
        except Exception:
            pass
        try:
            text = _param_value_string(pid, idx, slot, ug)
            if isinstance(text, str) and text:
                entry["display"] = text
        except Exception:
            pass
        params.append(entry)
    return {"count": count, "offset": offset, "params": params,
            "unnamed_skipped": unnamed, "truncated": offset + limit < count}


def h_plugins_probe_param_endpoints(p):
    """Write action for ONE parameter: read the display text at normalized 0, 0.5
    and 1 (three bounded writes), then restore the original value. The display
    string is the only physical-unit oracle FL exposes, so this feeds the
    offline descriptor cache without assuming any mapping."""
    target, error = _plugin_target(p)
    if error:
        return error
    idx, slot, ug = target
    pid = _int_arg(p["param"], "param")
    count = plugins.getParamCount(idx, slot, ug)
    if not 0 <= pid < count:
        raise ValueError(f"param {pid} out of range (count {count})")
    name = _safe(plugins.getParamName, pid, idx, slot, ug)
    original = plugins.getParamValue(pid, idx, slot, ug)
    display_unit = _param_display_unit(pid, idx, slot, ug)
    original_display = None
    try:
        original_display = _param_value_string(pid, idx, slot, ug)
    except Exception:
        pass

    def probe(v):
        plugins.setParamValue(v, pid, idx, slot, 0, ug)
        try:
            text = _param_value_string(pid, idx, slot, ug)
        except Exception:
            text = None
        # _param_amount yields the display unit's numeric amount (a float);
        # _parse_amount also names the unit it recognized.
        amount = _param_amount(text, "", display_unit) if text else None
        parsed = _parse_amount(text) if text else None
        return {"value": v, "display": text, "amount": amount,
                "unit": parsed[1] if parsed is not None else None}

    # Exception-safe restore (round-2 audit): a failing restore must never
    # mask the outcome nor leave the knob silently moved without saying so -
    # same discipline as h_plugins_resolve_param_target.
    restore_dispatched = True
    try:
        endpoints = [probe(v) for v in (0.0, 0.5, 1.0)]
    finally:
        try:
            plugins.setParamValue(original, pid, idx, slot, 0, ug)
        except Exception:
            restore_dispatched = False
    restored = None
    try:
        restored = _param_value_string(pid, idx, slot, ug)
    except Exception:
        pass
    same = (restored == original_display)
    if not same and restored is not None and original_display is not None:
        got, want = _parse_amount(restored), _parse_amount(original_display)
        same = (got is not None and want is not None
                and got[1] == want[1] and _close_enough(got[0], want[0], got[1]))
    note = ("normalized restore dispatched in the same callback; "
            "mixer-slot value reads may lag one callback"
            if restore_dispatched else
            "RESTORE DISPATCH FAILED - the parameter may still sit at a probed "
            "endpoint; set it back manually before relying on its value")
    return {"param": pid, "name": name if isinstance(name, str) else "",
            "original": original, "original_display": original_display,
            "endpoints": endpoints, "restored": bool(same) and restore_dispatched,
            "restore_note": note}


def h_plugins_preset_names(p):
    """Enumerate preset names via plugins.getName(.., FPN_Preset, i): documented
    (API 13, flag 6) but previously unmapped. Plugins that refuse the query
    report per-preset error entries instead of failing the sweep."""
    target, error = _plugin_target(p)
    if error:
        return error
    idx, slot, ug = target
    count = plugins.getPresetCount(idx, slot, ug)
    limit = max(1, min(_int_arg(p.get("limit", 256), "limit"), 1024))
    offset = max(0, _int_arg(p.get("offset", 0), "offset"))
    flag = getattr(midi, "FPN_Preset", 6)
    names = []
    errors = []
    for i in range(offset, min(offset + limit, count)):
        try:
            name = plugins.getName(idx, slot, flag, i, ug)
        except Exception as exc:
            errors.append({"index": i, "error": str(exc)})
            continue
        names.append({"index": i, "name": name if isinstance(name, str) else ""})
    return {"count": count, "offset": offset, "names": names, "errors": errors,
            "truncated": offset + limit < count}


_FINGERPRINT_CAP = 128


def h_plugins_param_fingerprint(p):
    """Read-only parameter fingerprint (first _FINGERPRINT_CAP params, rounded).
    Preset stepping applies after the callback, so the BEFORE fingerprint comes
    from this action in one callback and the AFTER fingerprint from a second
    call -- never compare across a step inside one callback."""
    target, error = _plugin_target(p)
    if error:
        return error
    idx, slot, ug = target
    total = plugins.getParamCount(idx, slot, ug)
    cap = min(total, _FINGERPRINT_CAP)
    # `count` reports the plugin's TRUE parameter count (consumers must not
    # confuse it with the number of fingerprinted values, which is capped).
    return {"count": total, "capped": cap < total,
            "values": [round(plugins.getParamValue(i, idx, slot, ug), 4)
                       for i in range(cap)]}


def h_plugins_step_preset(p):
    """Relative preset stepping (next/prev x times, one callback). Whether a
    preset actually loaded is NOT decided here: FL applies preset changes after
    the callback, so the caller takes plugins.paramFingerprint in a fresh call
    and compares with preset_changed."""
    target, error = _plugin_target(p)
    if error:
        return error
    idx, slot, ug = target
    direction = p.get("direction")
    if direction not in ("next", "prev"):
        raise ValueError("direction must be 'next' or 'prev'")
    times = _int_arg(p.get("times", 1), "times")
    if not 1 <= times <= 256:
        raise ValueError("times must be 1..256 (all steps run in one callback)")
    step = plugins.nextPreset if direction == "next" else plugins.prevPreset
    for _ in range(times):
        step(idx, slot, ug)
    return {"ok": True, "direction": direction, "times": times}


def h_plugins_resolve_param_target(p):
    """Resolve a real-unit target string ("-6 dB", "2.5 kHz") to the normalized
    0..1 value that produces it, leaving the parameter at its ORIGINAL value.
    The bisection writes inside this callback are bounded (~40) and always
    restored; the verified result feeds offline automation planning."""
    target, error = _plugin_target(p)
    if error:
        return error
    idx, slot, ug = target
    pid = _int_arg(p["param"], "param")
    want = _parse_amount(p.get("target"))
    if want is None or want[0] in (float("inf"), float("-inf")):
        raise ValueError("target must be a number with an optional unit, e.g. '-6 dB', "
                         "'2.5 kHz', '120 ms' or '30%%' (got %r)" % (p.get("target"),))
    original = plugins.getParamValue(pid, idx, slot, ug)
    display_unit = _param_display_unit(pid, idx, slot, ug)
    shown = {}

    def read(v):
        plugins.setParamValue(v, pid, idx, slot, 0, ug)
        text = _param_value_string(pid, idx, slot, ug)
        shown[v] = text
        return _param_amount(text, want[1], display_unit)

    restored = False
    try:
        found = _bisect_control(read, want[0])
    finally:
        # Restore in a finally so ANY bisection failure leaves the knob at its
        # original position; the restore itself is guarded so it can never mask
        # the original error.
        try:
            plugins.setParamValue(original, pid, idx, slot, 0, ug)
            restored = True
        except Exception:
            pass
    if found is None or (shown.get(0.0) == shown.get(1.0) and not _close_enough(found[1], *want)):
        return {"ok": False,
                "error": "parameter shows %r and %r at its ends, not a number in %r"
                         % (shown.get(0.0), shown.get(1.0), want[1] or "any unit"),
                "hint": "Stepped parameters cannot resolve unit targets; "
                        "set exact normalized positions instead."}
    value, reading, clamped = found
    return {"value": value, "reading": reading, "target": p.get("target"),
            "clamped": clamped, "verified": _close_enough(reading, *want),
            "restored": restored, "restored_to": original,
            "restore_note": "normalized restore dispatched in the same callback; "
                            "verify with plugins.getParam on the next call",
            "range": [shown.get(0.0), shown.get(1.0)]}


def h_plugins_list_mixer_track(p):
    tr = _mixer_track(p["track"])
    out = []
    for s in range(_slot_count(tr)):
        try:
            valid = plugins.isValid(tr, s, False) == 1
            out.append({
                "slot": s,
                "valid": valid,
                "name": plugins.getPluginName(tr, s, 0, False) if valid else None,
                "param_count": plugins.getParamCount(tr, s, False) if valid else 0,
            })
        except Exception:
            out.append({"slot": s, "valid": False, "name": None, "param_count": 0})
    return {"slots": out}


# ---- playlist --------------------------------------------------------------

def _pl_info(i):
    # getTrackHeight is NOT in FL's public API; use getattr so a missing
    # attribute doesn't blow up the whole call (the name is evaluated eagerly
    # as an argument, so `_safe(playlist.getTrackHeight, i)` would still raise).
    get_height = getattr(playlist, "getTrackHeight", None)
    return {
        "index": i,
        "name": _safe(playlist.getTrackName, i) or "",
        "color": _int_to_color_hex(_safe(playlist.getTrackColor, i) or 0),
        "is_muted": _safe(playlist.isTrackMuted, i) == 1,
        "is_solo": _safe(playlist.isTrackSolo, i) == 1,
        "height": _safe(get_height, i) if get_height else None,
    }


def h_playlist_count(_):
    return {"count": playlist.trackCount()}


def h_playlist_select_tool(p):
    if not hasattr(playlist, "selectTool"):
        return _unsupported("Playlist tool selection", "FL Studio 2025.2.4 or newer")
    tools = {
        "pencil": ("Pencil", 0), "brush": ("Brush", 1), "delete": ("Del", 2),
        "interpolate": ("IP", 3), "select": ("Sel", 4), "zoom": ("Zoom", 5),
        "slice": ("Cut", 6), "playback": ("Play", 7), "slip": ("Slip", 8),
        "mute": ("Mute", 9), "step": ("Step", 10),
    }
    tool = p["tool"]
    if tool not in tools:
        raise ValueError("Unknown Playlist tool; choose " + ", ".join(tools))
    name, default = tools[tool]
    tool_id = getattr(midi, "EETool_" + name, default)
    playlist.selectTool(tool_id)
    return {"ok": True, "tool": tool, "tool_id": tool_id}


def h_playlist_track_info(p):
    return _pl_info(_int_arg(p["track"], "track"))


def h_playlist_all_tracks(p):
    include_empty = bool(p.get("include_empty", False))
    out = []
    for i in range(playlist.trackCount()):
        info = _pl_info(i)
        if not include_empty and not info["name"]:
            continue
        out.append(info)
    return {"tracks": out}


def h_playlist_set_track_name(p):
    tr = _int_arg(p["track"], "track"); name = p.get("name", "")
    playlist.setTrackName(tr, name)
    return _pl_info(tr)


def h_playlist_set_track_color(p):
    tr = _int_arg(p["track"], "track")
    playlist.setTrackColor(tr, _color_to_int(p["color"], strict=True))
    return _pl_info(tr)


def h_playlist_mute_track(p):
    tr = _int_arg(p["track"], "track"); muted = p.get("muted")
    # muteTrack(index, value=-1): -1 toggles, 0/1 set explicitly.
    playlist.muteTrack(tr, -1 if muted is None else (1 if muted else 0))
    return _pl_info(tr)


def h_playlist_solo_track(p):
    tr = _int_arg(p["track"], "track"); solo = p.get("solo")
    # soloTrack(index, value=-1, inGroup=False): -1 toggles, 0/1 set explicitly.
    playlist.soloTrack(tr, -1 if solo is None else (1 if solo else 0))
    return _pl_info(tr)


def h_playlist_list_clips(p):
    track = p.get("track")
    clips = []
    # FL API: no direct clip enumeration for playlist exists; best effort via liveRange
    try:
        for t in (range(playlist.trackCount()) if track is None else [int(track)]):
            # we cannot enumerate clips on a playlist track via the public Python API
            # so expose the track info only and mark this limitation
            pass
    except Exception:
        pass
    return {"clips": clips, "note": "Playlist clip enumeration is not exposed by the FL Python API. Use resource fl://project for pattern usage."}


def h_playlist_place_pattern(p):
    # Verified against the official 2026 scripting reference (API 46): the
    # playlist module exposes no clip-placement function (its only "clip"
    # surface is performance-mode triggerLiveClip). The qualified alternative
    # is the offline copy-on-write arrange (project_flp_arrange), which places
    # pattern clips at exact bars with no pattern-loop cap.
    return {"ok": False, "unchanged": True,
            "error": "playlist.placePattern is not exposed by FL's Python API (verified against the "
                     "official 2026 scripting reference); use the offline project_flp_arrange to write "
                     "pattern clips into a saved .flp, then reopen it."}


def h_playlist_delete_clip(p):
    return {"ok": False, "unchanged": True, "error": "playlist.deleteClip is not exposed by FL's Python API. "
                           "A selection + ui.delete() fallback was attempted (Batch 07) and did not "
                           "delete clips on FL 26.2.1; use the offline flp clip operations instead."}


def h_playlist_refresh(_):
    # FL's public API has no general "repaint the playlist" call (it repaints
    # automatically). refreshLiveClips only touches performance-mode clips.
    if hasattr(playlist, "refreshLiveClips"):
        _safe(playlist.refreshLiveClips, 0)
    return {"ok": True,
            "note": "FL repaints the playlist automatically; no general refresh "
                    "function is exposed by the public Python API."}


MAX_MARKERS = 256


def h_playlist_list_markers(_):
    """Marker names by absolute index. FL exposes names only, not positions; an
    index past the last marker returns an empty name."""
    if not hasattr(arrangement, "getMarkerName"):
        return _unsupported("Marker listing", "arrangement.getMarkerName")
    names = []
    for i in range(MAX_MARKERS):
        try:
            name = arrangement.getMarkerName(i)
        except Exception:
            break
        if not name:
            break
        names.append({"index": i, "name": name})
    return {"ok": True, "markers": names,
            "note": "FL reports marker names only, not their positions; "
                    "arrangement_jump_marker moves the playhead to them."}


def h_playlist_add_marker(p):
    """Add an auto-time marker at `position_bars`.

    `position_bars` is a 0-based offset (0.0 = bar 1). `beats_per_bar` must be
    the project's actual quarter-notes-per-bar — read it from
    `transport.status.quarters_per_bar` — because the tick math below used to
    hardcode 4/4 and landed markers at wrong ticks under other signatures
    (Batch 07 fix)."""
    pos_bars = float(p.get("position_bars", 0))
    beats_per_bar = float(p.get("beats_per_bar", 4))
    name = p.get("name", "")
    if pos_bars != pos_bars or pos_bars < 0 or pos_bars == float("inf"):
        raise _RejectedBeforeDispatch("Expected a finite nonnegative position in bars")
    if beats_per_bar != beats_per_bar or not 0.5 <= beats_per_bar <= 32 \
            or beats_per_bar == float("inf"):
        raise _RejectedBeforeDispatch("Expected quarter-notes per bar between 0.5 and 32")
    try:
        ppq = general.getRecPPQ()
        ticks = int(round(pos_bars * ppq * beats_per_bar))
        if hasattr(arrangement, "addAutoTimeMarker"):
            arrangement.addAutoTimeMarker(ticks, name)
            return {"ok": True, "position_bars": pos_bars, "name": name,
                    "beats_per_bar": beats_per_bar, "ticks": ticks}
    except Exception as e:
        return {"ok": False, "error": str(e)}
    return {"ok": False, "unchanged": True, "error": "arrangement.addAutoTimeMarker not available"}


def h_playlist_delete_marker(p):
    return {"ok": False, "unchanged": True, "error": "arrangement.* does not expose deleteMarker."}


def h_arr_current(_):
    """FL's public API doesn't enumerate arrangements; return what we can."""
    return {"index": None, "name": None, "verified": False,
            "note": "FL's Python API does not expose authoritative arrangement identity."}


def h_arr_list(_):
    return {"arrangements": None, "verified": False,
            "note": "FL's Python API doesn't expose arrangement enumeration."}


def h_arr_select(p):
    return {"ok": False, "unchanged": True, "error": "arrangement switching is not exposed by FL's Python API."}


def h_arr_selection_status(_):
    start, end = arrangement.selectionStart(), arrangement.selectionEnd()
    active = (bool(arrangement.selectionIsActive()) if hasattr(arrangement, "selectionIsActive")
              else end > start >= 0)
    return {"active": active, "start_tick": start, "end_tick": end,
            "ticks_per_bar": general.getRecPPB(),
            "can_set": hasattr(arrangement, "selectionSet") and hasattr(arrangement, "selectionClear")}


def h_arr_set_selection(p):
    if not hasattr(arrangement, "selectionSet"):
        return _unsupported("Playlist selection", "arrangement.selectionSet")
    if "start_tick" in p and "end_tick" in p:
        start, end = _int_arg(p["start_tick"], "start_tick"), _int_arg(p["end_tick"], "end_tick")
    else:
        ticks = general.getRecPPB()
        start = round((_float_arg(p["start_bar"], "start_bar") - 1) * ticks)
        end = round((_float_arg(p["end_bar"], "end_bar") - 1) * ticks)
    if not 0 <= start < end <= 2**31 - 1:
        raise _RejectedBeforeDispatch("Selection must convert to a nonempty supported native tick range")
    arrangement.selectionSet(start, end, False, True, False)
    observed = h_arr_selection_status({})
    if not observed["active"] or (observed["start_tick"], observed["end_tick"]) != (start, end):
        return {**observed, "ok": False, "status": "unknown", "error": "Selection readback mismatch"}
    return {**observed, "verified": True}


def h_arr_clear_selection(_):
    if not hasattr(arrangement, "selectionClear"):
        return _unsupported("Clear playlist selection", "arrangement.selectionClear")
    arrangement.selectionClear()
    observed = h_arr_selection_status({})
    if observed["active"]:
        return {**observed, "ok": False, "status": "unknown", "error": "Selection clear readback mismatch"}
    return {**observed, "verified": True}


def h_arr_jump_marker(p):
    direction = _int_arg(p.get("direction", 1), "direction")
    if hasattr(arrangement, "jumpToMarker"):
        arrangement.jumpToMarker(direction, False)
        return {"direction": direction}
    return {"ok": False, "unchanged": True, "error": "arrangement.jumpToMarker not available"}


def h_arr_play_time(_):
    try:
        return {
            "position_ticks": transport.getSongPos(2),
            "position_bars": transport.getSongPos(3),
            "position_seconds": transport.getSongPos(1),
        }
    except Exception:
        return {}


# ---- automation -------------------------------------------------------------
#
# Automation is recorded live: arm + play the transport, then write parameter
# values at the right musical times so FL captures an automation clip. The naive
# approach (time.sleep between points) would block FL's main thread inside
# OnIdle and FREEZE the whole UI for the duration. Instead we schedule each
# point as an absolute monotonic deadline and apply it from a callback without
# sleeping — FL stays fully responsive while the clip records.

def _seconds_per_bar():
    bpm = mixer.getCurrentTempo() / 1000.0
    return (60.0 / max(1e-6, bpm)) * 4.0


def _rec_tempo(bpm):
    general.processRECEvent(
        midi.REC_Tempo,
        int(round(bpm * 1000)),
        midi.REC_Control | midi.REC_UpdateControl,
    )


# Arming Record makes FL ask "What would you like to record?" in a modal
# "Recording" dialog, unless the user ticked "Don't show this in the future".
# While it is open every edit raises "Operation unsafe at current time", and
# transport.start() closes it and cancels the arm. Starting in the same callback
# that armed Record cancels the arm too. Verified on FL 26.1.7. So the recording
# arms in one tick, waits for the prompt to be answered (the MCP server answers it
# on Windows), starts playback in a later tick, and times points from there.
RECORD_PROMPT_CAPTION = "Recording"
AUTO_START_TIMEOUT = 20.0   # seconds to wait for the prompt and for playback to start
AUTO_ARM_SETTLE = 0.3       # seconds between arming and starting (the prompt appears late)
AUTO_LATE_LIMIT = 2.0       # seconds an "unsafe" point is retried past its time
AUTO_MAX_JOBS = 16
AUTO_MAX_POINTS = 4096
AUTO_MAX_SECONDS = 600.0


def _set_auto_state(state):
    global _auto_state, _auto_since, _last_heartbeat, _auto_identity
    _auto_state = state
    _auto_since = time.monotonic()
    if state is None:
        _auto_identity = None
        _last_heartbeat = float("-inf")   # report "done" in this tick's heartbeat


def _record_prompt_open():
    if not hasattr(ui, "getFocusedFormCaption"):
        return False
    return _safe(ui.getFocusedFormCaption) == RECORD_PROMPT_CAPTION


def _invalidate_automation(reason):
    # A stale job must not stop or disarm transport in the newly active project.
    if _auto_state is not None or _auto_jobs:
        _log("automation invalidated: %s" % reason)
        if _auto_result is not None:
            _auto_result["status"] = "partial" if _auto_result["applied"] else "cancelled"
            _auto_result["reason"] = reason
    del _auto_jobs[:]
    _set_auto_state(None)


def _abort_automation(reason):
    _log("automation aborted: %s" % reason)
    if _auto_result is not None:
        _auto_result["status"] = "partial" if _auto_result["applied"] else "failed"
        _auto_result["reason"] = reason
    del _auto_jobs[:]
    _set_auto_state("finish")


def _enqueue_automation(points, apply_value, value_key="value", label=""):
    """Schedule `points` ([{time_bars, <value_key>}]) for callback processing.
    `apply_value(float)` writes one value. Returns immediately."""
    global _auto_identity, _auto_result
    if not isinstance(points, list) or not 1 <= len(points) <= AUTO_MAX_POINTS:
        return {"ok": False, "error": "Expected 1 to %d automation points" % AUTO_MAX_POINTS}
    if len(_auto_jobs) >= AUTO_MAX_JOBS or _auto_state == "finish":
        return {"ok": False, "error": "Automation scheduler is busy"}
    if _auto_state is not None and _auto_identity != _identity():
        _invalidate_automation("controller/project identity changed")
        return {"ok": False, "error": "Automation target changed"}
    try:
        spb = _seconds_per_bar()
        if not math.isfinite(spb) or spb <= 0:
            raise ValueError("Invalid project tempo")
        low, high = (10.0, 522.0) if value_key == "bpm" else (
            (-1.0, 1.0) if label == "channel_pan" else (0.0, 1.0))
        sched = []
        for pt in points:
            if not isinstance(pt, dict):
                raise ValueError("Automation points must be objects")
            t_bars, value = pt.get("time_bars", 0.0), pt.get(value_key)
            if (type(t_bars) not in (int, float) or not math.isfinite(t_bars)
                    or not 0 <= t_bars * spb <= AUTO_MAX_SECONDS
                    or type(value) not in (int, float) or not math.isfinite(value)
                    or not low <= value <= high):
                raise ValueError("Invalid automation time or value")
            sched.append((t_bars * spb, float(value)))
        sched.sort(key=lambda x: x[0])
        job = {"sched": sched, "idx": 0, "apply": apply_value, "label": label, "t0": None}

        if _auto_state is None:
            if transport.isRecording() != 0 or transport.isPlaying() != 0:
                return {"ok": False, "error": "Automation cannot take over active transport"}
            _auto_identity = _identity()
            _auto_result = {"status": "pending", "scheduled": 0, "applied": 0, "failed": 0}
            _song_transport()
            transport.record()   # arm; FL may now show its "Recording" prompt
            _set_auto_state("arm")
        elif _auto_state == "roll":
            job["t0"] = time.monotonic()
        _auto_jobs.append(job)
        _auto_result["scheduled"] += len(sched)
        total_bars = max((float(pt.get("time_bars", 0.0)) for pt in points), default=0.0)
        return {
            "ok": True,
            "scheduled": len(sched),
            "label": label,
            "approx_duration_sec": round(total_bars * spb, 2),
            "start_timeout_sec": AUTO_START_TIMEOUT,
            "mode": "async",
            "status": "pending",
            "note": "Recording live without blocking FL's UI; playback starts once "
                    "Record is armed and the clip finishes after the last point. "
                    "FL records what its recording filter allows (right-click "
                    "Record): 'Automation' must be on, and with 'Audio into Edison' "
                    "on FL also opens Edison and records audio.",
        }
    except Exception as e:
        return {"ok": False, "error": "%s: %s" % (type(e).__name__, e)}


def _apply_due_points(now):
    for job in _auto_jobs:
        sched = job["sched"]
        while job["idx"] < len(sched) and job["t0"] + sched[job["idx"]][0] <= now:
            try:
                job["apply"](sched[job["idx"]][1])
            except Exception as e:
                late = now - (job["t0"] + sched[job["idx"]][0])
                if "unsafe" in str(e).lower() and late < AUTO_LATE_LIMIT:
                    break   # FL is busy (dialog, plugin loading); retry next tick
                _log("automation apply (%s) failed: %s" % (job.get("label"), e))
                if _auto_result is not None:
                    _auto_result["failed"] += 1
            else:
                if _auto_result is not None:
                    _auto_result["applied"] += 1
            job["idx"] += 1
    _auto_jobs[:] = [j for j in _auto_jobs if j["idx"] < len(j["sched"])]


def _process_automation():
    """Advance the live automation recording. Runs on every bridge tick, never sleeps.

    States: "arm" (Record was armed during this tick), "start" (waiting for the
    record prompt to be answered), "starting" (playback requested), "roll"
    (applying points), "finish" (stopping playback and disarming Record)."""
    if _auto_state is None:
        return
    if _auto_identity != _identity() or _project_state != "ready":
        _invalidate_automation("controller/project identity changed")
        return
    now = time.monotonic()
    waited = now - _auto_since
    try:
        if _auto_state == "arm":
            _set_auto_state("start")
        elif _auto_state == "start":
            if _record_prompt_open():
                if waited > AUTO_START_TIMEOUT:
                    _abort_automation("FL's 'What would you like to record?' prompt "
                                      "was not answered")
            elif waited < AUTO_ARM_SETTLE:
                pass    # give the prompt time to appear before touching the transport
            elif transport.isRecording() == 0:
                _abort_automation("Record is not armed (the record prompt was closed?)")
            else:
                if transport.isPlaying() != 0:
                    _invalidate_automation("playback started outside automation workflow")
                    return
                _song_transport()
                transport.start()   # toggles play/pause, so only once
                _set_auto_state("starting")
        elif _auto_state == "starting":
            if transport.isPlaying() == 1:
                for job in _auto_jobs:
                    job["t0"] = now
                _set_auto_state("roll")
                if _auto_result is not None:
                    _auto_result["status"] = "running"
            elif waited > AUTO_START_TIMEOUT:
                _abort_automation("playback did not start")
        if _auto_state == "roll":
            if transport.isPlaying() != 1 or transport.isRecording() != 1:
                _invalidate_automation("transport changed during automation")
                return
            _apply_due_points(now)
            if not _auto_jobs:
                _set_auto_state("finish")
        if _auto_state == "finish":
            _song_transport()
            if transport.isPlaying() == 1:
                transport.stop()
            if transport.isRecording() == 1:
                transport.record()  # disarm; never toggles Record on
            if _auto_result is not None and _auto_result["status"] == "running":
                _auto_result["status"] = ("completed" if not _auto_result["failed"] else
                                          "partial" if _auto_result["applied"] else "failed")
            _set_auto_state(None)
    except Exception as e:
        # Usually "Operation unsafe" while FL is busy: retry on the next tick.
        if waited > AUTO_START_TIMEOUT:
            _log("automation gave up in state %s: %s" % (_auto_state, e))
            _invalidate_automation("scheduler failed to reconcile transport")


def h_automation_record_tempo(p):
    return _enqueue_automation(p.get("points", []), _rec_tempo,
                               value_key="bpm", label="tempo")


def h_automation_record_channel_volume(p):
    ch = _int_arg(p["channel"], "channel")
    return _enqueue_automation(
        p.get("points", []),
        lambda v: channels.setChannelVolume(ch, v, 0, True),
        label="channel_volume")


def h_automation_record_channel_pan(p):
    ch = _int_arg(p["channel"], "channel")
    return _enqueue_automation(
        p.get("points", []),
        lambda v: channels.setChannelPan(ch, v, 0, True),
        label="channel_pan")


def h_automation_record_mixer_volume(p):
    tr = _mixer_track(p["track"])
    return _enqueue_automation(
        p.get("points", []),
        lambda v: mixer.setTrackVolume(tr, v),
        label="mixer_volume")


def h_automation_record_plugin_param(p):
    idx = _int_arg(p["channel"], "channel"); slot = _int_arg(p.get("slot", -1), "slot")
    ug = (p.get("location", "channel") == "channel")
    param = _int_arg(p["param"], "param")
    return _enqueue_automation(
        p.get("points", []),
        lambda v: plugins.setParamValue(v, param, idx, slot, 0, ug),
        label="plugin_param")


# ---- project ---------------------------------------------------------------

def h_project_metadata(_):
    changed = _safe(general.getChangedFlag) if hasattr(general, "getChangedFlag") else None
    return {
        "version": _safe(general.getVersion),
        "tempo": mixer.getCurrentTempo() / 1000.0,
        "ppq": _safe(general.getRecPPQ),
        "ppb": _safe(general.getRecPPB) if hasattr(general, "getRecPPB") else None,
        "channel_count": channels.channelCount(True),
        "mixer_tracks": mixer.trackCount(),
        "pattern_count": patterns.patternCount(),
        "selected_pattern": patterns.patternNumber(),
        "selected_channel": channels.selectedChannel(canBeNone=True, indexGlobal=True),
        "is_playing": transport.isPlaying() == 1,
        "is_recording": transport.isRecording() == 1,
        "loop_mode": "song" if transport.getLoopMode() == 1 else "pattern",
        "metronome": _safe(general.getUseMetronome) if hasattr(general, "getUseMetronome") else None,
        "has_unsaved_changes": None if changed is None else bool(changed),
        **{key: _safe(getattr(general, fn)) for key, fn in (
            ("title", "getProjectTitle"), ("author", "getProjectAuthor"), ("genre", "getProjectGenre"))
           if hasattr(general, fn)},
    }


def h_project_snapshot(_):
    summary = h_mixer_snapshot({})
    fed = {c["fx_track"] for c in summary["channels"]}
    buses = {dst for t in summary["tracks"] for dst in (t["sends"] or []) if dst}
    tracks = []
    for track in summary["tracks"]:
        index = track["index"]
        if (index == 0 or index in fed or index in buses or track["slots"] or track["peak"]
                or track["is_solo"] or track["is_muted"] or track["is_armed"]
                or track["name"] not in ("", "Insert %d" % index)
                or track["sends"] not in (None, [0]) or track["pan"] or track["stereo_separation"]
                or abs(track["volume"] - 0.8) > 0.001):
            if track["volume_db"] is not None and not math.isfinite(track["volume_db"]):
                track["volume_db"] = None
            tracks.append(track)
    return {"metadata": h_project_metadata({}), "transport": h_transport_status({}),
            "patterns": h_patterns_list({})["patterns"], "channels": summary["channels"],
            "mixer_tracks": tracks}


def h_project_new(p):
    return {"ok": False, "unchanged": True, "error": "project.new requires UI interaction (File > New); not exposed by the Python API."}


def h_project_open(p):
    return {"ok": False, "unchanged": True, "error": "opening files requires UI interaction; not supported via API."}


def h_project_save(_):
    fpt = _fpt("FPT_Save")
    if fpt is None:
        return {"ok": False, "error": "midi.FPT_Save not available — user must press Ctrl+S."}
    transport.globalTransport(fpt, 1)
    return {"ok": False, "status": "dispatched", "dispatched": True,
            "verified": False, "error": "Save dispatched; disk persistence requires independent verification"}


def h_project_save_as(_):
    # FPT_SaveNew increments the current filename. It cannot select the
    # destination requested by the caller or open the native Save As dialog.
    raise _RejectedBeforeDispatch("Save As requires FL Studio's File > Save as command to select a destination")


def h_project_load_status(_):
    """What FL reported in the last OnProjectLoad callback (None before any load)."""
    return {"ok": True, "last_project_load": _LAST_PROJECT_LOAD}


def h_project_changed_flag(_):
    """general.getChangedFlag(): 0 = saved, 1 = changed, 2 = changed but auto-saved."""
    if not hasattr(general, "getChangedFlag"):
        return _unsupported("The project changed flag (general.getChangedFlag)", "FL Studio with API version 1+")
    flag = general.getChangedFlag()
    if type(flag) is not int or flag not in (0, 1, 2):
        return {"ok": False, "error": "Invalid native changed flag"}
    return {"ok": True, "changed": bool(flag), "flag": flag}


def h_project_undo(_):
    general.undoUp()
    return {"ok": True}


def h_project_redo(_):
    general.undoDown()
    return {"ok": True}


def h_project_undo_history(_):
    """FL's API exposes count + current position + a hint for the topmost entry,
    but NOT per-index names. Return what we can."""
    try:
        count = general.getUndoHistoryCount()
        pos = general.getUndoHistoryPos() if hasattr(general, "getUndoHistoryPos") else None
        last = general.getUndoHistoryLast() if hasattr(general, "getUndoHistoryLast") else None
        hint = general.getUndoLevelHint() if hasattr(general, "getUndoLevelHint") else None
        return {"count": count, "position": pos, "last": last, "hint": hint}
    except Exception as e:
        return {"count": 0, "error": str(e)}


def h_project_save_undo(p):
    general.saveUndo(p.get("name", "fLMCP edit"), _int_arg(p.get("flags", 0), "flags"))
    return {"ok": True}


def h_project_render(p):
    return {"ok": False, "unchanged": True, "error": "Rendering requires FL's render dialog; call ui.showWindow('playlist') then user triggers Ctrl+R."}


def h_project_version(_):
    """FL's getVersion() returns an int; convert to x.y.z string for convenience."""
    v = _safe(general.getVersion)
    if isinstance(v, int):
        return {"version_int": v,
                "version": "%d.%d.%d" % ((v >> 24) & 0xFF, (v >> 16) & 0xFF, v & 0xFFFF)}
    return {"version": v or "unknown"}


# ---- ui --------------------------------------------------------------------

# FL exposes widPluginEffect / widPluginGenerator (there is no single
# `widPlugin`). "plugin" defaults to the generator (instrument) editor, which is
# the usual intent for a channel plugin; the two specific names are also exposed.
_WIN_IDS = {
    "mixer": getattr(midi, "widMixer", 0),
    "channel_rack": getattr(midi, "widChannelRack", 1),
    "playlist": getattr(midi, "widPlaylist", 2),
    "piano_roll": getattr(midi, "widPianoRoll", 3),
    "browser": getattr(midi, "widBrowser", 4),
    "plugin": getattr(midi, "widPluginGenerator", 7),
    "plugin_generator": getattr(midi, "widPluginGenerator", 7),
    "plugin_effect": getattr(midi, "widPluginEffect", 6),
}


def h_ui_focused(_):
    # ui.getFocused(widget) returns whether THAT widget is focused, so scan the
    # known windows to find which one currently has focus.
    focused_name = None
    focused_id = None
    for name, wid in _WIN_IDS.items():
        try:
            if ui.getFocused(wid) == 1:
                focused_name = name
                focused_id = wid
                break
        except Exception:
            pass
    return {
        "focused_window": focused_name,
        "window_id": focused_id,
        "focused_form_id": _safe(ui.getFocusedFormID),
        "focused_form_caption": (_safe(ui.getFocusedFormCaption)
                                 if hasattr(ui, "getFocusedFormCaption") else None),
        "in_popup_menu": bool(_safe(ui.isInPopupMenu) == 1),
    }


def h_ui_show_window(p):
    wid = _WIN_IDS.get(p.get("name", "channel_rack"), 1)
    ui.showWindow(wid)
    if p.get("focus", True):
        try:
            ui.setFocused(wid)
        except Exception:
            pass
    return {"shown": p.get("name")}


def h_ui_hide_window(p):
    wid = _WIN_IDS.get(p.get("name", "channel_rack"), 1)
    try:
        ui.hideWindow(wid)
    except Exception:
        pass
    return {"hidden": p.get("name")}


def h_ui_hint(p):
    ui.setHintMsg(p.get("message", ""))
    return {"ok": True}


def h_ui_show_picker(p):
    """ui.showPicker(mode, category) exists from FL 2026 (26.1): 0 = plugins, 1 = project."""
    _reject_busy_ui()
    if not hasattr(ui, "showPicker"):
        return _unsupported("The picker panel", "FL Studio 2026 (26.1+)")
    modes = {"plugin": 0, "plugins": 0, "project": 1}
    mode = modes.get(str(p.get("mode", "plugin")).lower())
    if mode is None:
        raise _RejectedBeforeDispatch("mode must be 'plugin' or 'project'")
    ui.showPicker(mode, _int_arg(p.get("category", -1), "category"))
    return {"ok": True, "shown": "plugin" if mode == 0 else "project"}


def _browser_focus():
    out = {}
    for key, fn in (("caption", "getFocusedNodeCaption"), ("file_type", "getFocusedNodeFileType")):
        getter = getattr(ui, fn, None)
        out[key] = _safe(getter) if getter is not None else None
    return out


def _int_param(p, key, default=None):
    value = p.get(key, default)
    if value is None:
        return None
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or not math.isfinite(value) or value != int(value)):
        # A malformed caller argument must finalize as a non-blocking
        # rejection, never a blocking unknown receipt (round-3 audit finding 3).
        raise _RejectedBeforeDispatch("%s must be an integer" % key)
    return int(value)


def h_ui_browser_navigate(p):
    """Move the browser selection. direction > 0 = next, < 0 = previous (FL's 0),
    0 = stay; shift expands folders. `tab` < 0 / > 0 switches one browser tab left /
    right (ui.navigateBrowserTabs takes FPT_Left / FPT_Right, not a signed step)."""
    _reject_busy_ui()
    direction = _int_param(p, "direction", 0)
    tab = _int_param(p, "tab")
    shift = bool(p.get("shift", False))
    needed = ["getFocusedNodeCaption"]
    if direction:
        needed.append("navigateBrowser")
    if tab:
        needed.append("navigateBrowserTabs")
    missing = [name for name in needed if not hasattr(ui, name)]
    if missing:
        return _unsupported("Browser navigation (ui.%s)" % ", ui.".join(missing), "FL Studio 20.7+ (API 20+)")
    out = {"ok": True}
    if tab:
        out["tab"] = ui.navigateBrowserTabs(_fpt("FPT_Left", 42) if tab < 0 else _fpt("FPT_Right", 43))
    if direction:
        # FL reads 0 as "previous" and > 0 as "next".
        out["item"] = ui.navigateBrowser(1 if direction > 0 else 0, shift)
    out["direction"] = direction
    out["shift"] = shift
    out.update(_browser_focus())
    return out


_BROWSER_SELECT = {
    "select": "selectBrowserMenuItem",
    "preview": "previewBrowserMenuItem",
    "toggle": "toggleBrowserNode",
}


def h_ui_browser_select(p):
    """Act on the highlighted browser item: select (click), preview (play) or toggle (expand)."""
    _reject_busy_ui()
    action = str(p.get("action", "select")).strip().lower()
    fn_name = _BROWSER_SELECT.get(action)
    if fn_name is None:
        raise _RejectedBeforeDispatch("action must be one of: %s" % ", ".join(sorted(_BROWSER_SELECT)))
    fn = getattr(ui, fn_name, None)
    if fn is None:
        return _unsupported("Browser %s (ui.%s)" % (action, fn_name), "FL Studio 20.7+ (API 20+)")
    fn()
    out = {"ok": True, "action": action}
    out.update(_browser_focus())
    return out


# Settable snap modes, in FL's order: (name, midi constant, value in FL 2026's midi.py).
_SNAP_MODES = (
    ("line", "Snap_Line", 0),
    ("cell", "Snap_Cell", 1),
    ("none", "Snap_None", 3),
    ("sixth_step", "Snap_SixthStep", 4),
    ("fourth_step", "Snap_FourthStep", 5),
    ("third_step", "Snap_ThirdStep", 6),
    ("half_step", "Snap_HalfStep", 7),
    ("step", "Snap_Step", 8),
    ("sixth_beat", "Snap_SixthBeat", 9),
    ("fourth_beat", "Snap_FourthBeat", 10),
    ("third_beat", "Snap_ThirdBeat", 11),
    ("half_beat", "Snap_HalfBeat", 12),
    ("beat", "Snap_Beat", 13),
    ("bar", "Snap_Bar", 14),
    ("events", "Snap_Events", 16),
    ("markers", "Snap_Markers", 17),
)


def _snap_codes():
    """[(name, code)] in FL's order, read from midi.py where it defines them."""
    return [(name, getattr(midi, const, default)) for name, const, default in _SNAP_MODES]


def _snap_name(code):
    for name, value in _snap_codes():
        if value == code:
            return name
    return None


def _snap_mode_param(p):
    """The requested snap code (a midi.Snap_* value or a name like 'half_beat'), or None."""
    value = p.get("mode")
    if isinstance(value, str):
        text = value.strip()
        if text.lstrip("-").isdigit():
            value = int(text)
        else:
            key = "".join(ch for ch in text.lower() if ch.isalnum())
            for name, code in _snap_codes():
                if key in (name.replace("_", ""), "snap" + name.replace("_", "")):
                    return code
            raise ValueError("Unknown snap mode %r; use one of: %s"
                             % (text, ", ".join(name for name, _ in _snap_codes())))
    mode = _int_param({"mode": value}, "mode")
    if mode is None:
        return None
    if mode not in [code for _, code in _snap_codes()]:
        raise ValueError("mode %d is not a settable midi.Snap_* value; valid: %s"
                         % (mode, ", ".join("%d=%s" % (code, name) for name, code in _snap_codes())))
    return mode


def h_ui_snap_mode(p):
    """Read the global snap mode, and set it when `mode` (a midi.Snap_* value or name) is given."""
    if not hasattr(ui, "getSnapMode"):
        return _unsupported("Snap mode (ui.getSnapMode)", "FL Studio 20.7+")
    previous = _safe(ui.getSnapMode)
    mode = _snap_mode_param(p)
    if mode is None:
        return {"ok": True, "mode": previous, "name": _snap_name(previous)}
    if hasattr(ui, "setSnapMode"):
        ui.setSnapMode(mode)
        how = "absolute"
    elif hasattr(ui, "snapMode") and _snap_name(previous) is not None:
        # Relative shift through FL's list, which skips the unused codes (2, 15).
        order = [code for _, code in _snap_codes()]
        ui.snapMode(order.index(mode) - order.index(previous))
        how = "relative"
    else:
        return _unsupported("Setting the snap mode (ui.setSnapMode)", "FL Studio 20.7+")
    # Report the requested mode: readbacks can lag until this callback returns.
    return {"ok": True, "mode": mode, "name": _snap_name(mode), "previous": previous, "method": how}


def _reject_busy_ui():
    """Refuse before any GUI state change while FL cannot accept edits.

    FL raises "Operation unsafe at current time" from edit calls while a popup
    menu or tool dialog is up (live 2026-12-27: a Piano Roll limiter/
    transposer form opened by a stray Tools-menu activation wedged a whole
    remote session). Raising _RejectedBeforeDispatch keeps the receipt a clean
    non-blocking rejection instead of a mid-dispatch unknown.
    """
    if hasattr(ui, "isInPopupMenu") and int(_safe(ui.isInPopupMenu) or 0) == 1:
        raise _RejectedBeforeDispatch("FL's popup menu is open; close it before editing")
    caption = (_safe(ui.getFocusedFormCaption)
               if hasattr(ui, "getFocusedFormCaption") else None)
    if isinstance(caption, str) and caption.strip().casefold().startswith("piano roll - "):
        raise _RejectedBeforeDispatch("FL's '%s' dialog is open; answer or close it at FL first" % caption)


def h_ui_open_piano_roll(p):
    _reject_busy_ui()
    ch = (channels.selectedChannel(canBeNone=True, indexGlobal=True)
          if p.get("channel") is None else p["channel"])
    pat = p.get("pattern")
    if type(ch) is not int or not 0 <= ch < channels.channelCount(True):
        raise _RejectedBeforeDispatch("Select a valid global channel before opening its piano roll")
    if pat is not None and (type(pat) is not int or not 1 <= pat <= _pattern_max()):
        raise _RejectedBeforeDispatch("Select a valid integer pattern index")
    # showWindow alone can retain another channel's score even after the
    # Channel Rack selection changes. Use the documented channel event editor.
    if not all(hasattr(module, name) for module, name in (
            (channels, "getRecEventId"), (ui, "openEventEditor"),
            (midi, "REC_Chan_PianoRoll"), (midi, "EE_PR"))):
        raise _RejectedBeforeDispatch("Channel-specific Piano Roll event editor unavailable")
    event = channels.getRecEventId(ch, True)
    if type(event) is not int or event < 0:
        raise _RejectedBeforeDispatch("Channel Piano Roll event ID unavailable")
    if pat is not None:
        patterns.jumpToPattern(pat)
    channels.selectOneChannel(ch, True)
    ui.openEventEditor(event + midi.REC_Chan_PianoRoll, midi.EE_PR)
    return {"ok": True, "channel": ch, "target_method": "event_editor"}


def h_ui_selected_channel(_):
    idx = channels.selectedChannel(canBeNone=True, indexGlobal=True)
    if idx is None or idx < 0:
        return {"channel": None}
    return {"channel": _ch_info(idx)}


def h_ui_scroll_to_channel(p):
    # Best effort — there's no direct 'scrollTo' API for channel rack.
    channels.selectOneChannel(_int_arg(p["channel"], "channel"), True)
    return {"ok": True}


# ---- piano roll (staging only — real edit happens in pyscript via keystroke) ----

def _stage_piano_roll_request(request):
    try:
        with open(PR_REQUEST, "r", encoding="utf-8") as request_file:
            existing = json.load(request_file)
    except Exception:
        existing = []
    if not isinstance(existing, list):
        existing = []
    existing.append(request)
    _write_json(PR_REQUEST, existing)


def _prepare_piano_roll(channel, pattern):
    """Make sure the right channel's piano roll is open before keystroke is sent."""
    _reject_busy_ui()
    if pattern is not None:
        patterns.jumpToPattern(int(pattern))
    channels.selectOneChannel(int(channel), True)
    ui.showWindow(_WIN_IDS["piano_roll"])
    try:
        ui.setFocused(_WIN_IDS["piano_roll"])
    except Exception:
        pass


def _read_piano_roll_state():
    try:
        with open(PR_STATE, "r", encoding="utf-8") as state_file:
            return json.load(state_file)
    except Exception:
        return None


def h_pianoroll_add_notes(p):
    _prepare_piano_roll(p["channel"], p.get("pattern"))
    if p.get("clear_first"):
        _stage_piano_roll_request({"action": "clear"})
    _stage_piano_roll_request({"action": "add_notes", "notes": p.get("notes", [])})
    return {"staged": True, "needs_keystroke": True, "request_file": str(PR_REQUEST)}


def h_pianoroll_add_chord(p):
    _prepare_piano_roll(p["channel"], p.get("pattern"))
    _stage_piano_roll_request({
        "action": "add_chord",
        "time": float(p.get("time_bars", 0.0)) * 4,
        "duration": float(p.get("duration_bars", 1.0)) * 4,
        "notes": [{"midi": n, "velocity": float(p.get("velocity", 0.8))} for n in p["midi_notes"]],
    })
    return {"staged": True, "needs_keystroke": True, "request_file": str(PR_REQUEST)}


def h_pianoroll_add_arpeggio(p):
    """Expand arpeggio to linear notes before staging."""
    notes_midi = list(p["midi_notes"])
    direction = p.get("direction", "up")
    if direction == "down":
        notes_midi.reverse()
    elif direction == "updown":
        notes_midi = notes_midi + notes_midi[-2:0:-1]
    elif direction == "random":
        import random
        random.shuffle(notes_midi)

    step_bars = float(p.get("step_bars", 0.25))
    dur_bars = float(p.get("note_duration_bars", 0.25))
    start_bars = float(p.get("time_bars", 0.0))
    repeats = _int_arg(p.get("repeats", 1), "repeats")

    total_notes = len(notes_midi) * repeats
    out = []
    for i in range(total_notes):
        out.append({
            "midi": notes_midi[i % len(notes_midi)],
            "time": (start_bars + i * step_bars) * 4,  # quarter-notes for pyscript
            "duration": dur_bars * 4,
            "velocity": float(p.get("velocity", 0.8)),
        })
    _prepare_piano_roll(p["channel"], p.get("pattern"))
    _stage_piano_roll_request({"action": "add_notes", "notes": out})
    return {"staged": True, "needs_keystroke": True, "notes": len(out)}


def h_pianoroll_delete_notes(p):
    _prepare_piano_roll(p["channel"], p.get("pattern"))
    # pyscript expects time in quarter notes
    norm = [{"midi": n["midi"], "time": float(n["time_bars"]) * 4} for n in p.get("notes", [])]
    _stage_piano_roll_request({"action": "delete_notes", "notes": norm})
    return {"staged": True, "needs_keystroke": True}


def h_pianoroll_clear(p):
    _prepare_piano_roll(p["channel"], p.get("pattern"))
    _stage_piano_roll_request({"action": "clear"})
    return {"staged": True, "needs_keystroke": True}


def h_pianoroll_read(p):
    """The pyscript writes the current state file on every run. We return the last known state."""
    _prepare_piano_roll(p["channel"], p.get("pattern"))
    # Staging a no-op action so the pyscript refreshes the state file
    _stage_piano_roll_request({"action": "export_only"})
    state = _read_piano_roll_state()
    return {"staged": True, "needs_keystroke": True, "last_state": state}


def h_pianoroll_quantize(p):
    _prepare_piano_roll(p["channel"], p.get("pattern"))
    _stage_piano_roll_request({
        "action": "quantize",
        "grid": float(p.get("grid_bars", 0.25)) * 4,
        "strength": float(p.get("strength", 1.0)),
    })
    return {"staged": True, "needs_keystroke": True}


def h_pianoroll_transpose(p):
    _prepare_piano_roll(p["channel"], p.get("pattern"))
    _stage_piano_roll_request({"action": "transpose", "semitones": _int_arg(p.get("semitones", 0), "semitones")})
    return {"staged": True, "needs_keystroke": True}


def h_pianoroll_humanize(p):
    _prepare_piano_roll(p["channel"], p.get("pattern"))
    _stage_piano_roll_request({
        "action": "humanize",
        "timing_jitter": float(p.get("timing_jitter_bars", 0.02)) * 4,
        "velocity_jitter": float(p.get("velocity_jitter", 0.1)),
    })
    return {"staged": True, "needs_keystroke": True}


def h_pianoroll_duplicate(p):
    _prepare_piano_roll(p["channel"], p.get("pattern"))
    _stage_piano_roll_request({
        "action": "duplicate",
        "source_time": _float_arg(p["source_time_bars"], "source_time_bars") * 4,
        "length": _float_arg(p["length_bars"], "length_bars") * 4,
        "dest_time": _float_arg(p["dest_time_bars"], "dest_time_bars") * 4,
    })
    return {"staged": True, "needs_keystroke": True}


# ----------------------------------------------------------------------------
# Handler table
# ----------------------------------------------------------------------------

_HANDLERS = {
    "channels.getStepParams": h_channels_get_step_params,
    "channels.setStepParam": h_channels_set_step_param,
    "channels.fillEachNSteps": h_channels_fill_steps,
    "patterns.move": h_patterns_move,
    "patterns.duplicateData": h_patterns_duplicate_data,
    "plugins.fpcPads": h_plugins_fpc_pads,
    # meta
    "meta.ping": h_meta_ping,
    "meta.info": h_meta_info,
    "meta.introspect": h_meta_introspect,
    # transport
    "transport.start": h_transport_start,
    "transport.stop": h_transport_stop,
    "transport.record": h_transport_record,
    "transport.status": h_transport_status,
    "transport.setPosition": h_transport_set_position,
    "transport.length": h_transport_length,
    "transport.setLoopMode": h_transport_set_loop_mode,
    "transport.setPlaybackSpeed": h_transport_set_playback_speed,
    "transport.setTempo": h_transport_set_tempo,
    "transport.tapTempo": h_transport_tap_tempo,
    "transport.setTimeSignature": h_transport_set_time_signature,
    "transport.toggleMetronome": h_transport_toggle_metronome,
    "transport.toggleCountdownBeforeRec": h_transport_toggle_countdown,
    "transport.recordingOptions": h_transport_recording_options,
    "transport.setRecordingOptions": h_transport_set_recording_options,
    "transport.jog": h_transport_jog,
    "transport.stepEdit": h_transport_step_edit,
    # patterns
    "patterns.count": h_patterns_count,
    "patterns.current": h_patterns_current,
    "patterns.list": h_patterns_list,
    "patterns.select": h_patterns_select,
    "patterns.create": h_patterns_create,
    "patterns.rename": h_patterns_rename,
    "patterns.setColor": h_patterns_set_color,
    "patterns.delete": h_patterns_delete,
    "patterns.clone": h_patterns_clone,
    "patterns.setLength": h_patterns_set_length,
    "patterns.clear": h_patterns_clear,
    "patterns.findByName": h_patterns_find_by_name,
    "patterns.jumpNext": h_patterns_jump_next,
    "patterns.jumpPrev": h_patterns_jump_prev,
    # channels
    "channels.count": h_channels_count,
    "channels.getSwing": h_channels_get_swing,
    "channels.setSwing": h_channels_set_swing,
    "channels.rerollLoopStarter": h_channels_reroll_loop_starter,
    "channels.info": h_channels_info,
    "channels.all": h_channels_all,
    "channels.selected": h_channels_selected,
    "channels.select": h_channels_select,
    "channels.setVolume": h_channels_set_volume,
    "channels.setPan": h_channels_set_pan,
    "channels.setPitch": h_channels_set_pitch,
    "channels.mute": h_channels_mute,
    "channels.solo": h_channels_solo,
    "channels.setName": h_channels_set_name,
    "channels.setColor": h_channels_set_color,
    "channels.routeToMixer": h_channels_route_to_mixer,
    "channels.triggerNote": h_channels_trigger_note,
    "channels.getGridBit": h_channels_get_grid_bit,
    "channels.setGridBit": h_channels_set_grid_bit,
    "channels.getStepSequence": h_channels_get_step_sequence,
    "channels.setStepSequence": h_channels_set_step_sequence,
    "channels.clearStepSequence": h_channels_clear_step_sequence,
    "channels.setStepVelocityContour": h_channels_set_step_velocity_contour,
    "channels.quickQuantize": h_channels_quick_quantize,
    # mixer
    "mixer.count": h_mixer_count,
    "mixer.trackInfo": h_mixer_track_info,
    "mixer.allTracks": h_mixer_all_tracks,
    "mixer.setVolume": h_mixer_set_volume,
    "mixer.setPan": h_mixer_set_pan,
    "mixer.mute": h_mixer_mute,
    "mixer.solo": h_mixer_solo,
    "mixer.arm": h_mixer_arm,
    "mixer.setName": h_mixer_set_name,
    "mixer.setColor": h_mixer_set_color,
    "mixer.colorValue": h_mixer_color_value,
    "mixer.setStereoSep": h_mixer_set_stereo_sep,
    "mixer.setSendLevel": h_mixer_set_send_level,
    "mixer.route": h_mixer_route,
    "mixer.fxSlots": h_mixer_fx_slots,
    "mixer.setSlot": h_mixer_set_slot,
    "mixer.setSlotsEnabled": h_mixer_set_slots_enabled,
    "mixer.loadEffect": h_mixer_load_effect,
    "mixer.peaks": h_mixer_peaks,
    "mixer.checkpointTrack": h_mixer_checkpoint_track,
    "mixer.snapshot": h_mixer_snapshot,
    "mixer.setVolumeDb": h_mixer_set_volume_db,
    "mixer.select": h_mixer_select,
    "mixer.getEQ": h_mixer_get_eq,
    "mixer.setEQBand": h_mixer_set_eq_band,
    "mixer.linkChannelToTrack": h_mixer_link_channel,
    # plugins
    "plugins.isValid": h_plugins_is_valid,
    "plugins.name": h_plugins_name,
    "plugins.paramCount": h_plugins_param_count,
    "plugins.params": h_plugins_params,
    "plugins.getParam": h_plugins_get_param,
    "plugins.setParam": h_plugins_set_param,
    "plugins.setParamValue": h_plugins_set_param_value,
    "plugins.findParam": h_plugins_find_param,
    "plugins.presetCount": h_plugins_preset_count,
    "plugins.nextPreset": h_plugins_next_preset,
    "plugins.prevPreset": h_plugins_prev_preset,
    "plugins.setPreset": h_plugins_set_preset,
    "plugins.showEditor": h_plugins_show_editor,
    "plugins.listMixerTrack": h_plugins_list_mixer_track,
    "plugins.describeParams": h_plugins_describe_params,
    "plugins.probeParamEndpoints": h_plugins_probe_param_endpoints,
    "plugins.presetNames": h_plugins_preset_names,
    "plugins.stepPreset": h_plugins_step_preset,
    "plugins.paramFingerprint": h_plugins_param_fingerprint,
    "plugins.resolveParamTarget": h_plugins_resolve_param_target,
    # playlist
    "playlist.trackCount": h_playlist_count,
    "playlist.selectTool": h_playlist_select_tool,
    "playlist.trackInfo": h_playlist_track_info,
    "playlist.allTracks": h_playlist_all_tracks,
    "playlist.setTrackName": h_playlist_set_track_name,
    "playlist.setTrackColor": h_playlist_set_track_color,
    "playlist.muteTrack": h_playlist_mute_track,
    "playlist.soloTrack": h_playlist_solo_track,
    "playlist.listClips": h_playlist_list_clips,
    "playlist.placePattern": h_playlist_place_pattern,
    "playlist.deleteClip": h_playlist_delete_clip,
    "playlist.refresh": h_playlist_refresh,
    "playlist.listMarkers": h_playlist_list_markers,
    "playlist.addMarker": h_playlist_add_marker,
    "playlist.deleteMarker": h_playlist_delete_marker,
    # arrangement
    "arrangement.current": h_arr_current,
    "arrangement.list": h_arr_list,
    "arrangement.select": h_arr_select,
    "arrangement.jumpMarker": h_arr_jump_marker,
    "arrangement.selectionStatus": h_arr_selection_status,
    "arrangement.setSelection": h_arr_set_selection,
    "arrangement.clearSelection": h_arr_clear_selection,
    "arrangement.playTime": h_arr_play_time,
    # automation
    "automation.recordTempo": h_automation_record_tempo,
    "automation.recordChannelVolume": h_automation_record_channel_volume,
    "automation.recordChannelPan": h_automation_record_channel_pan,
    "automation.recordMixerVolume": h_automation_record_mixer_volume,
    "automation.recordPluginParam": h_automation_record_plugin_param,
    # project
    "project.snapshot": h_project_snapshot,
    "project.metadata": h_project_metadata,
    "project.new": h_project_new,
    "project.open": h_project_open,
    "project.save": h_project_save,
    "project.saveAs": h_project_save_as,
    "project.undo": h_project_undo,
    "project.loadStatus": h_project_load_status,
    "project.changedFlag": h_project_changed_flag,
    "project.redo": h_project_redo,
    "project.undoHistory": h_project_undo_history,
    "project.saveUndo": h_project_save_undo,
    "project.render": h_project_render,
    "project.version": h_project_version,
    # ui
    "ui.focusedWindow": h_ui_focused,
    "ui.showWindow": h_ui_show_window,
    "ui.hideWindow": h_ui_hide_window,
    "ui.hint": h_ui_hint,
    "ui.showPicker": h_ui_show_picker,
    "ui.openPianoRoll": h_ui_open_piano_roll,
    "ui.selectedChannel": h_ui_selected_channel,
    "ui.scrollToChannel": h_ui_scroll_to_channel,
    "ui.browserNavigate": h_ui_browser_navigate,
    "ui.browserSelect": h_ui_browser_select,
    "ui.snapMode": h_ui_snap_mode,
    # piano roll (stage)
    "pianoroll.addNotes": h_pianoroll_add_notes,
    "pianoroll.addChord": h_pianoroll_add_chord,
    "pianoroll.addArpeggio": h_pianoroll_add_arpeggio,
    "pianoroll.deleteNotes": h_pianoroll_delete_notes,
    "pianoroll.clear": h_pianoroll_clear,
    "pianoroll.read": h_pianoroll_read,
    "pianoroll.quantize": h_pianoroll_quantize,
    "pianoroll.transpose": h_pianoroll_transpose,
    "pianoroll.humanize": h_pianoroll_humanize,
    "pianoroll.duplicate": h_pianoroll_duplicate,
}


# ----------------------------------------------------------------------------
# FL Studio callbacks
# ----------------------------------------------------------------------------

def OnInit():
    global _started_at, _idle_calls, _midi_wakes, _last_id, _pending_response
    global _controller_generation, _project_generation, _project_state, _LAST_PROJECT_LOAD, _auto_result
    try:
        _invalidate_automation("controller initialized")
        _auto_result = None
        _started_at = time.monotonic()
        _controller_generation = "%s:%s:%s" % (os.getpid(), time.time_ns(), time.monotonic_ns())
        _project_generation = 0
        _project_state = "ready"
        _LAST_PROJECT_LOAD = None
        _idle_calls = _midi_wakes = 0
        _pending_response = None
        # Suppress any command left by a previous controller session.
        old_id = _read_command().get("id")
        if type(old_id) is int:
            _last_id = max(_last_id, old_id)
        _write_heartbeat(force=True)
        _log("bridge %s ready in %s" % (BRIDGE_VERSION, SCRIPT_DIR))
    except Exception as e:
        _log("initialization failed: %s" % e)


def OnDeInit():
    try:
        _invalidate_automation("controller deinitialized")
        _write_heartbeat(force=True, stopped=True)
        _log("bridge stopped")
    except Exception as e:
        _log("deinitialization failed: %s" % e)


def OnIdle():
    global _idle_calls
    try:
        _idle_calls += 1
        _run_bridge_tick()
    except Exception as e:
        _log("idle callback failed: %s" % e)


_PROJECT_LOAD_STATES = (("PL_Start", 0, "start"), ("PL_LoadOk", 100, "loaded"),
                        ("PL_LoadError", 101, "error"))


def OnProjectLoad(status):
    global _LAST_PROJECT_LOAD, _last_heartbeat, _project_generation, _project_state
    try:
        status = int(status)
        state = "unknown"
        for name, default, label in _PROJECT_LOAD_STATES:
            if status == getattr(midi, name, default):
                state = label
                break
        _invalidate_automation("project load callback")
        _project_generation += 1
        _project_state = {"loaded": "ready", "start": "loading"}.get(state, "error")
        _LAST_PROJECT_LOAD = {
            "status": status,
            "state": state,
            "ok": status == getattr(midi, "PL_LoadOk", 100),
            "ts": time.time(),
        }
        _last_heartbeat = float("-inf")   # publish it in the next heartbeat
        _write_heartbeat(force=True)
    except Exception as e:
        _log("project load callback failed: %s" % e)


def _is_note_message(status):
    return 0x80 <= (status or 0) <= 0x9F


def OnMidiMsg(event):
    global _midi_wakes
    try:
        if event.status == WAKE_STATUS and event.data1 == WAKE_CONTROLLER and 1 <= event.data2 <= 127:
            event.handled = True
            _midi_wakes += 1
            _run_bridge_tick()
        elif _STEP_EDIT_PASSTHROUGH is not None and _is_note_message(event.status):
            # True: leave notes unhandled so FL routes them into the Step Edit cursor.
            # False (transport_step_edit(passthrough_notes=False)): swallow them.
            # None (default): untouched, so shared ports keep working.
            event.handled = not _STEP_EDIT_PASSTHROUGH
    except Exception as e:
        _log("MIDI callback failed: %s" % e)
