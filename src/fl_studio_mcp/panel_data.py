"""Real backend state for the control panel pages (`flmcp panel`).

``collect(page, query=None)`` returns exactly the template keys
docs/PANEL_CONTRACT.md lists for one page (overview / connections /
capabilities / activity / settings); ``query`` carries the page's GET filter
parameters. Every value comes from a real surface listed in docs/DESIGN.md
("Real backend state per page"); no status is invented.

Bounding: every provider is bounded so the panel never hangs with FL closed —
the bridge probe uses ``BridgeClient(timeout=3)`` wrapped in try/except, the
tunnel state is the bounded run-directory scan ``cli._doctor_tunnel`` uses
(via the ``startup`` helpers), and everything else is a small local file scan,
an ``importlib.util.find_spec`` check or a module constant.

Failure mapping: a provider failure becomes the design's truthful state
(Disconnected / Unknown / Not detected) plus a note — ``collect`` never raises
except ``ValueError("unknown page")`` for an unknown page name.

Status vocabulary is the design's fixed words; the class per word follows
``panel_templates/styles.css`` semantics (``ok``/``warn``/``err``/``muted``):

* ``ok``    -> Connected, Verified, Configured, Qualified
* ``warn``  -> In progress, Unresolved, Limited
* ``err``   -> Unavailable, Unsupported, Failed
* ``muted`` -> Disconnected, Not detected, Unknown, Checking

The tunnel credential never renders as a value: once a protected store exists
the panel shows only the fixed ``CREDENTIAL_TEXT`` string, never the key.

List keys (``stdio_clients``, ``capability_rows``, ``activity_rows``,
``unresolved``, ``paths``, ``midi_rows``, ``audio_deps``, ``startup_prefs``,
``diagnostics_status``) are pre-rendered HTML row strings in the design's own
markup (see ``panel.py``'s renderer contract): every dynamic cell is escaped
here, and the renderer inserts them verbatim.
"""
from __future__ import annotations

import html
import os
from datetime import datetime
from pathlib import Path

from . import paths
from . import protocol
from . import startup
from . import __version__

__all__ = ["collect", "CREDENTIAL_TEXT"]

# The fixed credential display string (docs/PANEL_CONTRACT.md Safety section):
# the stored key itself is never read, logged or rendered.
CREDENTIAL_TEXT = "Protected credential stored"

_TUNNEL_IMAGE = "tunnel-client.exe"  # same expectation as cli._doctor_tunnel / startup.stop
_MAX_CONFIG_SNIPPET = 65536  # bound the client-config existence probe
_NOTE_CLIPPED = 120  # recovery.jsonl tail characters shown, like the doctor

_OK, _WARN, _ERR, _MUTED = "ok", "warn", "err", "muted"
_UNKNOWN = "Unknown"
_DASH = "—"
_SAMPLE_NOTE = ("Runtime values from the real backend surfaces — each health "
                "signal reports its detected state independently.")


# ---------------------------------------------------------------------------
# Escaping and row builders (design markup, panel.py inserts these verbatim)
# ---------------------------------------------------------------------------

def _esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def _status_chip(text: str, cls: str) -> str:
    return f'<span class="status {cls}"><span class="dot"></span>{_esc(text)}</span>'


def _path_span(text: str) -> str:
    return f'<span class="path" title="{_esc(text)}">{_esc(text)}</span>'


# ---------------------------------------------------------------------------
# Bounded probes (each returns a truthful state, never raises)
# ---------------------------------------------------------------------------

def _call(fn, *args, default=None):
    """Call a discovery helper; any failure collapses to `default`."""
    try:
        return fn(*args)
    except Exception:  # noqa: BLE001 - a provider failure is a state, not a crash
        return default


def _probe_bridge(timeout: float = 3.0):
    """(ping, client, error) from one bounded BridgeClient; error is a short
    truthful string or None. FL closed surfaces as the design's Disconnected."""
    from . import bridge_client

    try:
        client = bridge_client.BridgeClient(timeout=timeout)
        return client.ping(), client, None
    except Exception as exc:  # noqa: BLE001 - RPCError/OSError become Disconnected
        return None, None, f"{type(exc).__name__}: {exc}"


def _fl_instances() -> int:
    from . import fl_render

    try:
        return int(fl_render.fl_instance_count())
    except Exception:  # noqa: BLE001 - undetectable counts as 0 (Not detected)
        return 0


def _receipt() -> dict:
    """The latest local native-mutation receipt; never dispatches or replays."""
    from . import bridge_client

    try:
        return dict(bridge_client.BridgeClient(timeout=3).recovery_status())
    except Exception as exc:  # noqa: BLE001 - unreadable receipt is Unknown
        return {"status": "unknown", "error": f"receipt unreadable "
                f"({type(exc).__name__}: {exc})"}


def _tunnel_state() -> dict:
    """Dedicated-tunnel state via the bounded run-directory scan the doctor
    uses (cli._doctor_tunnel): newest run-*/runtime.pid, the live process
    image via startup._process_image_name, STOP_MARKER presence and the
    recovery.jsonl tail. Configuration comes from startup.load_config(None, {}).
    """
    from .tunnel_launch import STOP_MARKER

    state = {
        "tunnel_id": "", "profile": "", "status": "Not detected", "class": _MUTED,
        "state_note": "", "run": "", "pid": "", "live": False,
        "recovery_log_path": "", "recovery_note": "", "supervisor_note": "",
        "stop_markers": 0, "config_note": "",
    }
    config: dict = {}
    try:
        config = startup.load_config(None, {}) or {}
    except Exception as exc:  # noqa: BLE001 - doctor reports config problems, never raises
        state["config_note"] = f"tunnel config unreadable ({type(exc).__name__}: {exc})"
    tunnel_id = str(config.get("tunnel_id") or "")
    state["tunnel_id"] = tunnel_id
    state["profile"] = str(config.get("profile") or "read")

    if tunnel_id:
        import re

        if re.fullmatch(startup._TUNNEL_ID, tunnel_id) is None:
            # A hand-edited or corrupt config must not steer reads outside the
            # runs root; the mutating paths (launch/stop/credential) validate
            # this already, this read-only consumer must too.
            state["tunnel_id"] = ""
            tunnel_id = ""
            state["config_note"] = "stored tunnel id is invalid; fix it in Settings or flmcp start"
    root = startup._RUNS / tunnel_id if tunnel_id else None
    if root is None or not root.is_dir():
        note = "no dedicated tunnel run directory (flmcp start has not been used)"
        state["state_note"] = f"{state['config_note']}; {note}" if state["config_note"] else note
        return state

    # Newest runtime locator, exactly like the doctor: newest mtime wins.
    newest = None
    for pid_file in root.glob("run-*/runtime.pid"):
        try:
            stamp = pid_file.stat().st_mtime
        except OSError:
            continue
        if newest is None or stamp > newest[0]:
            newest = (stamp, pid_file)

    state["stop_markers"] = len(list(root.glob("run-*/" + STOP_MARKER)))

    # Newest recovery log with content (the supervisor's restart record).
    last_recovery = None
    for record in root.glob("run-*/recovery.jsonl"):
        try:
            stamp = record.stat().st_mtime
            lines = record.read_text(encoding="utf-8").strip().splitlines()
        except OSError:
            continue
        if lines and (last_recovery is None or stamp > last_recovery[0]):
            last_recovery = (stamp, record, len(lines), lines[-1])
    if last_recovery is not None:
        _, record, count, tail = last_recovery
        state["recovery_log_path"] = str(record)
        state["recovery_note"] = (f"{count} restart line(s) in {record.parent.name}; "
                                  f"last: {tail[:_NOTE_CLIPPED]}")

    if newest is None:
        state["state_note"] = ("no runtime.pid under the tunnel run directory; run "
                               "`flmcp start` to launch the supervised runtime")
    else:
        pid_file = newest[1]
        state["run"] = pid_file.parent.name
        try:
            pid = int(pid_file.read_text(encoding="ascii").strip())
        except (OSError, ValueError):
            pid = None
        image = startup._process_image_name(pid) if pid else None
        if image == _TUNNEL_IMAGE:
            state["status"], state["class"], state["live"] = "Connected", _OK, True
            state["pid"] = str(pid)
        elif pid is None:
            state["status"], state["class"] = _UNKNOWN, _MUTED
            state["state_note"] = f"invalid runtime pid file {pid_file}"
        else:
            state["status"], state["class"] = "Disconnected", _MUTED
            state["pid"] = str(pid)
            state["state_note"] = (f"runtime pid {pid} not running "
                                   f"(locator {pid_file.parent.name}); run `flmcp start` to launch")

    if state["stop_markers"]:
        if state["live"]:
            # The live runtime outruns the markers: they sit in retired runs,
            # so the stand-down advice would contradict the Connected status.
            marker_note = (f"{state['stop_markers']} stop-requested marker(s) "
                           "present in older run directories")
        else:
            marker_note = (f"{state['stop_markers']} stop-requested marker(s) present — "
                           "a supervisor seeing them stands down; run `flmcp start` "
                           "for a fresh run")
        state["state_note"] = f"{state['state_note']}; {marker_note}" if state["state_note"] else marker_note
    if state["recovery_note"] and not state["state_note"]:
        state["state_note"] = state["recovery_note"]
    if state["live"]:
        state["supervisor_note"] = (
            f"Watching {state['run']} — restarts a failed runtime with backoff and gives "
            "up after 5 failures within 10 minutes; each attempt is recorded in the recovery log.")
    elif state["recovery_note"]:
        state["supervisor_note"] = ("No supervised runtime is running. " + state["recovery_note"])
    else:
        state["supervisor_note"] = ("No supervised runtime is running; `flmcp start` launches "
                                    "one and records readiness and recovery in the run directory.")
    return state


def _credential_state(tunnel_id: str) -> tuple[str, str]:
    """(display text, class). Existence of the DPAPI-protected store only —
    the credential value itself is never read here. No tunnel identity means
    nothing could ever have been enrolled: Not detected."""
    from .tunnel_launch import stored_key_path

    if not tunnel_id:
        return "Not detected", _MUTED
    try:
        path = stored_key_path(tunnel_id)
    except ValueError:  # invalid identity — no canonical store can exist
        return "Not detected", _MUTED
    except Exception:  # noqa: BLE001 - cannot query the per-user location
        return _UNKNOWN, _MUTED
    try:
        stored = path.is_file()
    except OSError:
        return _UNKNOWN, _MUTED
    # The text must follow the store's existence, never lead it: an enrolled
    # tunnel without a stored key is "Not detected" (caught by the settings
    # credential test — the old code returned the stored text with a muted
    # class, inventing state the store did not back).
    if stored:
        return CREDENTIAL_TEXT, _OK
    return "Not detected", _MUTED


# ---------------------------------------------------------------------------
# Capability rows — the recorded qualification inventory (docs/LIMITATIONS,
# docs/CAPABILITIES), verbatim the same 13 rows as design/capabilities.html.
# ---------------------------------------------------------------------------

_CAPABILITY_ROWS = (
    ("fl_patterns", "Step-sequence edits (step set/clear)", "Qualified", "ok",
     "Exact tick matching is the default",
     "fLMCP bridge controller script",
     "Grid API reaches the selected pattern only; non-current patterns jump and restore selection."),
    ("fl_patterns", "pattern_set_length / pattern_clear", "Qualified", "ok",
     "FL 2026+ (26.1) — patterns.setPatternLength", "—",
     "Older FL returns ok:false with a hint; clear may open a confirm dialog (pending_confirmation)."),
    ("fl_mixer", "3-band EQ read/write (mixer_get_eq, mixer_set_eq_band)", "Qualified", "ok",
     "—", "—",
     "Hz/dB reads checked on FL 26.1.7; loudness metrics need a full 400 ms block (3 s for short-term/LRA)."),
    ("fl_piano_roll", "Note add/edit/quantize via flpianoroll.score", "Qualified", "ok",
     "Score mutation protocol 2; controller revision 2–3",
     "Corrected score script installed",
     "Score identity not independently authenticated; verify controller generation and selection around dispatch."),
    ("fl_samples", "Validate → download → import → attach with license provenance", "Qualified", "ok",
     "Operator-approved sources only (per-user allowlist, fail-closed)",
     "Managed per-user samples folder",
     "Files validated by magic bytes, never extensions; browser-attach proven not viable; downloads refused without an approved source."),
    ("fl_audio", "Polyphonic voice transcription (Basic Pitch)", "Limited", "warn",
     "Python 3.12: install with --no-deps (TensorFlow pin)",
     "Optional polyphonic extra; ONNX runtime",
     "Missing install returns a structured hint; the monophonic librosa pyin path still works."),
    ("fl_project", "project.open", "Unsupported", "err", "—", "—",
     "API limitation — opening a project requires FL's UI; legacy placeholders need FLMCP_TOOLSETS=all,unsupported."),
    ("fl_project", "CLI mp3 render (project_render)", "Unsupported", "err",
     "Windows tested install (FL 26.2.1 build 5875, API 45)",
     "FL executable; interactive instance closed first",
     "Failed on all 5 tested fixtures (Batch 09 render matrix); CLI renders export the default arrangement only."),
    ("fl_plugins", "Loading generators into the Channel Rack", "Unsupported", "err", "—", "—",
     'No API; ui_show_picker("plugin") opens the picker for one manual user click, then parameters automate fully.'),
    ("fl_channels", "channel_set_pitch", "Limited", "warn", "—", "—",
     "API semitone mode 2 is broken; pitch is set in cents (mode 1) and clamped to the channel's pitch range."),
    ("fl_transport", "Recording-options toggles (metronome / countdown)", "Qualified", "ok",
     "Revision 3 required (validated before dispatch)", "—",
     "Live-qualified 2026-12-19 with independent readback; overdub has no getter; post-dispatch failures remain uncertain."),
    ("fl_playlist", "Clip editing (place / delete / move)", "Limited", "warn",
     "Offline only — copy-on-write via project_flp_arrange", "—",
     "FL exposes no native clip accessors; live in-place clip editing still goes through the controller bridge."),
    ("fl_compose", "Chord / bassline / companion-part emission (compose_companion)", "Qualified", "ok",
     "Emission lands through the protocol-2 score path", "Corrected score script installed",
     "Theory primitives run offline; live ii-V-I emission verified with independent readback (12 notes, target verified)."),
)


def _capability_families() -> list[str]:
    """Registry families in first-appearance order (drives the filter select)."""
    seen: list[str] = []
    for family, _, _, _, _, _, _ in _CAPABILITY_ROWS:
        if family not in seen:
            seen.append(family)
    return seen


def _capability_rows(family: str = "", q: str = "") -> list[str]:
    """Rows for the capabilities table, optionally narrowed by the GET filter:
    an exact registry family and/or a case-insensitive substring across the
    row's joined text columns. An unknown family or a non-matching query
    yields no rows (the template shows the honest no-match row)."""
    needle = q.strip().casefold()
    rows = []
    for family_name, capability, qualification, cls, restriction, deps, limits in _CAPABILITY_ROWS:
        if family and family_name != family:
            continue
        if needle and needle not in " ".join(
                (family_name, capability, qualification, restriction, deps, limits)).casefold():
            continue
        rows.append(
            "<tr>"
            f'<td class="mono">{_esc(family_name)}</td>'
            f"<td>{_esc(capability)}</td>"
            f"<td>{_status_chip(qualification, cls)}</td>"
            f"<td>{_esc(restriction)}</td>"
            f"<td>{_esc(deps)}</td>"
            f"<td>{_esc(limits)}</td>"
            "</tr>"
        )
    return rows


def _options(options: list[str], selected: str, all_label: str) -> list[str]:
    """Server-rendered <option> strings for a GET filter select (no page JS).
    Returned as a list so render_template inserts them verbatim. ``selected``
    is matched case-insensitively against the display values."""
    parts = [f'<option value=""{" selected" if not selected else ""}>'
             f"{_esc(all_label)}</option>"]
    for value in options:
        mark = " selected" if selected and value.casefold() == selected.casefold() else ""
        parts.append(f'<option value="{_esc(value)}"{mark}>{_esc(value)}</option>')
    return parts


# ---------------------------------------------------------------------------
# Overview
# ---------------------------------------------------------------------------

def _edition(ping: dict) -> str:
    version = ping.get("fl_version")
    if isinstance(version, str) and version and version != "unknown":
        return f"FL v{version}"
    return _UNKNOWN


def _compat(ping: dict | None) -> str:
    if (ping is not None and ping.get("protocol") == protocol.PROTOCOL
            and ping.get("bridge_version") == __version__):
        return "Verified"
    return _UNKNOWN


def _project_fields(metadata: dict | None) -> dict:
    keys = ("title", "channel_count", "pattern_count", "mixer_tracks")
    if not isinstance(metadata, dict):
        return {key: _UNKNOWN for key in keys}
    return {key: metadata.get(key, _UNKNOWN) for key in keys}


def _project_status(ping: dict, metadata: dict, tunnel_id: str) -> tuple[str, str]:
    """Verified only when the recorded operator binding still covers this
    generation and project structure (startup.binding_is_current); otherwise
    the design's 'binding verification awaits operator confirmation' state."""
    from .remote_profile import project_state as fingerprint

    try:
        binding = startup.newest_binding(tunnel_id) if tunnel_id else None
        live = {"ping": ping, "fingerprint": fingerprint(metadata)}
        if startup.binding_is_current(binding, live):
            return "Verified", _OK
    except Exception:  # noqa: BLE001 - binding reads never break the page
        pass
    return _UNKNOWN, _WARN


_RECEIPT_CHIP = {
    "none": ("Not detected", _MUTED),
    "pending": ("In progress", _WARN),
    "dispatched": ("In progress", _WARN),
    "acknowledged": ("In progress", _WARN),
    "reconciled": ("Verified", _OK),
    "operator_acknowledged": ("Verified", _OK),
    "failed": ("Failed", _ERR),
    "rejected": ("Failed", _ERR),
    # An abandoned receipt is a RESOLVED disposition (explicitly inspected and
    # written off) — rendering it as Unresolved would overstate the block.
    "abandoned": ("Abandoned", _MUTED),
    # not_applied: readback proved the request never took effect — resolved.
    "not_applied": ("Not applied", _MUTED),
    "unknown": ("Unresolved", _WARN),
    "partial": ("Unresolved", _WARN),
    "invalid": ("Unresolved", _WARN),
}


def _receipt_chip(receipt: dict) -> tuple[str, str]:
    return _RECEIPT_CHIP.get(str(receipt.get("status")), (_UNKNOWN, _MUTED))


def _overview(query: dict | None = None) -> dict:
    ping, client, bridge_err = _probe_bridge()
    instances = _fl_instances()
    fl_running = instances > 0

    if ping is not None:
        fl_status, fl_class = "Connected", _OK
        fl_pid = str(ping.get("pid")) if isinstance(ping.get("pid"), int) else _UNKNOWN
        fl_edition = _edition(ping)
        fl_api = str(ping.get("api_version")) if ping.get("api_version") is not None else _UNKNOWN
        bridge_status, bridge_class = "Connected", _OK
        bridge_protocol = str(ping.get("protocol")) if ping.get("protocol") is not None else _UNKNOWN
        bridge_version = str(ping.get("bridge_version")) if ping.get("bridge_version") else _UNKNOWN
    elif fl_running:
        # The process is detected but its details need a live bridge.
        fl_status, fl_class = "Connected", _OK
        fl_pid = fl_edition = fl_api = _UNKNOWN
        bridge_status, bridge_class = "Disconnected", _MUTED
        bridge_protocol = bridge_version = _UNKNOWN
    else:
        fl_status, fl_class = "Not detected", _MUTED
        fl_pid = fl_edition = fl_api = _UNKNOWN
        bridge_status, bridge_class = "Disconnected", _MUTED
        bridge_protocol = bridge_version = _UNKNOWN

    tunnel = _tunnel_state()

    if ping is None or client is None:
        project_status, project_class = "Disconnected", _MUTED
        project = _project_fields(None)
    else:
        metadata = _call(client.call, "project.metadata", default=None)
        if isinstance(metadata, dict):
            project_status, project_class = _project_status(ping, metadata, tunnel["tunnel_id"])
        else:
            project_status, project_class = _UNKNOWN, _WARN
        project = _project_fields(metadata if isinstance(metadata, dict) else None)

    receipt = _receipt()
    operation_status, operation_class = _receipt_chip(receipt)
    operation_name = str(receipt.get("action")) if receipt.get("action") else _DASH
    operation_request_id = str(receipt.get("request_id")) if receipt.get("request_id") else _DASH
    if receipt.get("status") == "none":
        operation_receipt_note = ("Unresolved receipts: none. Pending, unknown or abandoned "
                                  "receipts wait for an explicit operator decision — never an "
                                  "automatic retry.")
    elif receipt.get("error"):
        operation_receipt_note = str(receipt["error"])
    else:
        operation_receipt_note = (f"Receipt status {receipt.get('status')!r}; a receipt is not "
                                  "proof of an audible or persistent change — verify actual state.")

    tunnel_id_display = tunnel["tunnel_id"] or "not configured"
    recovery_note = tunnel["recovery_log_path"] or "no recovery log recorded"
    compat = _compat(ping)
    # Header chip: the FL detection truth, identical on every page (the UX
    # lane caught the hardcoded "Not detected" contradicting a live body).
    header_status, header_class = fl_status, fl_class
    # A recorded run/pid without a live process is history — say so inline.
    tunnel_run_display = tunnel["run"] or _DASH
    tunnel_pid_display = tunnel["pid"] or _DASH
    if tunnel["run"] and not tunnel["live"]:
        tunnel_run_display += " (not running)"

    return {
        "header_status": header_status, "header_status_class": header_class,
        "fl_status": fl_status, "fl_status_class": fl_class,
        "fl_edition": fl_edition, "fl_pid": fl_pid, "fl_api": fl_api,
        "bridge_status": bridge_status, "bridge_status_class": bridge_class,
        "bridge_protocol": bridge_protocol, "bridge_version": bridge_version,
        "bridge_compat": compat,
        "bridge_compat_class": _OK if compat == "Verified" else _MUTED,
        "tunnel_status": tunnel["status"], "tunnel_status_class": tunnel["class"],
        "tunnel_id": tunnel_id_display,
        "tunnel_run": tunnel_run_display,
        "tunnel_pid": tunnel_pid_display,
        "tunnel_recovery_note": recovery_note,
        "project_status": project_status, "project_status_class": project_class,
        "project_title": project["title"],
        "project_channels": project["channel_count"],
        "project_patterns": project["pattern_count"],
        "project_mixer": project["mixer_tracks"],
        "operation_status": operation_status, "operation_status_class": operation_class,
        "operation_name": operation_name,
        "operation_request_id": operation_request_id,
        "operation_receipt_note": operation_receipt_note,
        "refreshed_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "sample_note": _SAMPLE_NOTE,
    }


# ---------------------------------------------------------------------------
# Connections
# ---------------------------------------------------------------------------

def _client_configured(path: Path) -> bool:
    """True when the client config exists and points at the local stdio server
    (a bounded existence + marker probe, never a full parse)."""
    try:
        if not path.is_file():
            return False
        text = path.read_text(encoding="utf-8", errors="replace")[:_MAX_CONFIG_SNIPPET]
    except OSError:
        return False
    return "fl_studio_mcp" in text or "flmcp" in text


def _stdio_client_rows() -> list[str]:
    from . import cli

    rows = [_client_row("ZCode", Path.home() / ".zcode" / "cli" / "config.json")]
    for client in _call(cli.known_clients, default=()):
        if getattr(client, "key", "") == "claude-desktop":
            rows.append(_client_row(client.label, client.path))
    return rows


def _client_row(name: str, path: Path) -> str:
    status = "Configured" if _client_configured(path) else "Not detected"
    return (f"<tr><td>{_esc(name)}</td>"
            f"<td>{_path_span(str(path))}</td>"
            f"<td>{_status_chip(status, _MUTED)}</td></tr>")


def _startup_config_values() -> dict:
    """The persisted tunnel-start configuration for the Settings editor and
    the Connections profile display. Never contains secrets: the runtime key
    is DPAPI-protected outside this file."""
    from . import startup

    try:
        config = startup.load_config(None, {})
    except Exception:
        import json

        try:
            config = json.loads(startup._CONFIG.read_text(encoding="utf-8"))
        except Exception:
            config = {}
    if not isinstance(config, dict):
        config = {}
    profile = str(config.get("profile", "full"))
    return {
        "config_profile": profile,
        "config_client": str(config.get("client", "")),
        "config_tunnel_id": str(config.get("tunnel_id", "")),
        "config_tempos": str(config.get("tempos", "")),
        "config_midi_port": str(config.get("midi_port", "")),
        "profile_full_disabled": "disabled" if profile == "full" else "",
        "profile_read_disabled": "disabled" if profile == "read" else "",
        "profile_tempo_disabled": "disabled" if profile == "tempo" else "",
    }


def _header_state() -> tuple[str, str]:
    """(word, class) for the shared header chip: the FL detection truth,
    identical on every page so the header can never contradict the body."""
    ping, _client, _err = _probe_bridge()
    if ping is not None or _fl_instances() > 0:
        return "Connected", _OK
    return "Not detected", _MUTED


def _connections(query: dict | None = None) -> dict:
    tunnel = _tunnel_state()
    credential_text, credential_class = _credential_state(tunnel["tunnel_id"])
    can_start = "1" if (os.name == "nt" and not tunnel["live"]) else ""
    can_stop = "1" if tunnel["live"] else ""
    tunnel_id_display = tunnel["tunnel_id"] or "not configured"
    header_status, header_class = _header_state()
    return {
        "header_status": header_status, "header_status_class": header_class,
        "stdio_clients": _stdio_client_rows(),
        "tunnel_status": tunnel["status"], "tunnel_status_class": tunnel["class"],
        "tunnel_state_note": tunnel["state_note"] or tunnel["status"],
        "tunnel_id": tunnel_id_display,
        "tunnel_profile": tunnel["profile"] or "read",
        "credential_state": credential_text,
        "credential_state_class": credential_class,
        "supervisor_note": tunnel["supervisor_note"],
        "recovery_log_path": tunnel["recovery_log_path"] or "no recovery log recorded",
        "can_start": can_start,
        "can_stop": can_stop,
        "sample_note": _SAMPLE_NOTE,
        **_startup_config_values(),
    }


# ---------------------------------------------------------------------------
# Activity
# ---------------------------------------------------------------------------

_TRUTHY = {"1", "true", "yes", "on"}


def _short_time(stamp: object) -> str:
    try:
        parsed = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
        return parsed.astimezone().strftime("%H:%M:%S")
    except (ValueError, TypeError, OSError):
        return str(stamp)


def _activity_row(time_text: str, operation: str, result: str, cls: str,
                  client: str, duration: str) -> str:
    return (f'<tr><td class="mono">{_esc(time_text)}</td>'
            f'<td class="mono">{_esc(operation)}</td>'
            f"<td>{_status_chip(result, cls)}</td>"
            f"<td>{_esc(client)}</td>"
            f'<td class="mono">{_esc(duration)}</td></tr>')


def _unresolved_row(request_id: str, action: str, note: str) -> str:
    return (f'<tr><td colspan="5"><span class="helper">Request '
            f'<span class="mono">{_esc(request_id)}</span> — {_esc(action)}: '
            f"{_esc(note)}</span></td></tr>")


def _journal_entries(limit: int = 25) -> tuple[list[tuple[str, str, str]], str]:
    """(searchable text, result word, rendered row) triples from the persisted
    ActionJournal when persistence is on. The panel process cannot read another
    process's in-memory journal, so without FLMCP_JOURNAL_PERSIST only the
    receipt-based rows are shown (the caller notes that)."""
    from .action_journal import ActionJournal, default_journal_path

    if os.environ.get("FLMCP_JOURNAL_PERSIST", "").strip().casefold() not in _TRUTHY:
        return [], ("The server Action Journal is in memory (default); set "
                    "FLMCP_JOURNAL_PERSIST=1 to show recorded operations here")
    path_env = os.environ.get("FLMCP_JOURNAL_PATH", "").strip()
    path = path_env or str(default_journal_path())
    try:
        journal = ActionJournal(persist_path=path)
        data = journal.history(limit=limit)
    except Exception as exc:  # noqa: BLE001 - an unreadable journal is a note, not a crash
        return [], f"journal at {path} unreadable ({type(exc).__name__}: {exc})"
    entries = []
    for entry in data.get("entries", []):
        ok = entry.get("ok") is True
        status = entry.get("status") or ("completed" if ok else "failed")
        if status in ("unknown", "partial"):
            result, cls = "unknown", _WARN
        elif status == "abandoned":
            result, cls = "abandoned", _MUTED
        elif ok:
            result, cls = "ok", _OK
        else:
            result, cls = "failed", _ERR
        operation = str(entry.get("tool", ""))
        entries.append((operation, result,
                        _activity_row(_short_time(entry.get("timestamp", "")),
                                      operation, result, cls, "Unknown", _DASH)))
    return entries, ""


_ACTIVITY_RESULT = {
    "none": None,  # no receipt row at all
    "pending": ("Unresolved", _WARN),
    "dispatched": ("Unresolved", _WARN),
    "acknowledged": ("Unresolved", _WARN),
    "reconciled": ("ok", _OK),
    "operator_acknowledged": ("ok", _OK),
    "not_applied": ("not applied", _MUTED),
    "failed": ("failed", _ERR),
    "rejected": ("failed", _ERR),
    "abandoned": ("abandoned", _MUTED),
    "unknown": ("unknown", _WARN),
    "partial": ("unknown", _WARN),
    "invalid": ("unknown", _WARN),
}

# Distinct result words an activity row can carry — the filter select's
# honest option set (derived, never hardcoded twice). "none" maps to None
# (no receipt row at all) and is excluded.
_ACTIVITY_RESULT_WORDS = sorted({pair[0] for pair in _ACTIVITY_RESULT.values()
                                 if pair is not None})


def _receipt_entries(receipt: dict) -> list[tuple[str, str, str]]:
    """The current receipt as one filterable activity entry (receipt-based
    evidence even when the journal itself is in-memory elsewhere)."""
    status = str(receipt.get("status"))
    mapped = _ACTIVITY_RESULT.get(status)
    if mapped is None:
        return []
    result, cls = mapped
    if status == "invalid":
        operation = "unreadable mutation receipt"
    else:
        operation = f"{receipt.get('action', '?')} (receipt {status})"
        request_id = str(receipt.get("request_id") or "")
        if request_id:
            operation = f"{operation}, request {request_id}"
    return [(operation, result,
             _activity_row(_DASH, operation, result, cls, "Unknown", _DASH))]


def _unresolved_rows(receipt: dict) -> list[str]:
    """One row per receipt that blocks on an explicit operator decision."""
    status = str(receipt.get("status"))
    request_id = str(receipt.get("request_id") or "unknown")
    action = str(receipt.get("action") or "unknown action")
    if status in ("pending", "unknown", "partial"):
        note = (f"unresolved ({status}): inspect actual native state and file persistence, "
                f"then acknowledge with flmcp recover --acknowledge-inspected {request_id}. "
                "Writers stay blocked until disposition; a disposition is not evidence of execution.")
        return [_unresolved_row(request_id, action, note)]
    if status == "abandoned":
        note = ("abandoned: the next dispatch neutralizes this receipt — inspect the actual "
                "native state before re-running the operation.")
        return [_unresolved_row(request_id, action, note)]
    if status == "invalid":
        note = str(receipt.get("error") or "Unreadable or incompatible mutation receipt; "
                    "flmcp recover shows the recorded state.")
        return [_unresolved_row(request_id, action, note)]
    return []


def _activity(query: dict | None = None) -> dict:
    params = query or {}
    result_filter = str(params.get("result") or "").strip().casefold()
    q = str(params.get("q") or "").strip().casefold()
    receipt = _receipt()
    journal_entries, note = _journal_entries()
    # Keep (searchable text, result word, rendered row) together so the GET
    # filter narrows real data instead of scraping rendered HTML.
    entries: list[tuple[str, str, str]] = list(journal_entries)
    entries.extend(_receipt_entries(receipt))
    if result_filter:
        # casefold both sides: the "Unresolved" display word must match its
        # own option value (the filter lane caught the one-sided casefold).
        entries = [e for e in entries if e[1].casefold() == result_filter]
    if q:
        entries = [e for e in entries if q in e[0].casefold()]
    filtered = bool(result_filter or q)
    rows = [html_row for _, _, html_row in entries]
    if not rows:
        if filtered:
            rows = [_no_match_row(5, "activity")]
        else:
            rows = [_activity_row(_DASH, "no recorded operations", "Unknown", _MUTED, "Unknown", _DASH)]
    header_status, header_class = _header_state()
    data = {
        "header_status": header_status, "header_status_class": header_class,
        "activity_rows": rows,
        "unresolved": _unresolved_rows(receipt),
        "result_options": _options(_ACTIVITY_RESULT_WORDS, result_filter, "All results"),
        "q": str(params.get("q") or "").strip(),
        # The journal note rides on the always-rendered sample note so the
        # template needs no empty-pill branch (UX lane: stray state-note).
        "sample_note": (_SAMPLE_NOTE + " " + note) if note else _SAMPLE_NOTE,
    }
    if note:
        # Contract allows a note key when only receipt-based rows are shown.
        data["note"] = note
    return data


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------

def _managed_root() -> Path:
    """The per-user managed root, mirroring startup's LOCALAPPDATA layout
    (%LOCALAPPDATA%\\FLStudioPluginPro)."""
    return Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))) \
        / "FLStudioPluginPro"


def _path_row(label: str, value: Path | None, exists: bool, ok_word: str, note: str) -> str:
    if value is None:
        value_text, status, cls = "Not detected", "Not detected", _MUTED
    else:
        value_text = str(value)
        status, cls = (ok_word, _OK) if exists else ("Not detected", _MUTED)
    return (f'<div class="field"><label>{_esc(label)}</label>'
            f'<div class="row"><span class="path">{_esc(value_text)}</span>'
            f"{_status_chip(status, cls)}</div>"
            f'<div class="helper">{_esc(note)}</div></div>')


def _path_rows() -> list[str]:
    install = _call(paths.fl_install_dir, default=None)
    user_data = _call(paths.user_data_dir, default=None)
    bridge = _call(paths.bridge_dir, default=None)
    database = _call(paths.plugin_database_dir, default=None)
    managed = _managed_root()
    return [
        _path_row("FL Studio installation", install,
                  bool(install and install.is_dir()), "Verified",
                  "Detected automatically (FLMCP_FL_INSTALL_DIR overrides); the FL "
                  "executable and Data folder live here."),
        _path_row("User data", user_data, bool(user_data and user_data.is_dir()), "Verified",
                  "Detected from the FL Studio configuration (FLMCP_USER_DATA_DIR "
                  "overrides). Read-only here; change it in FL Studio itself."),
        _path_row("Bridge directory", bridge, bool(bridge and bridge.is_dir()), "Configured",
                  "Controller scripts the FL side loads; override with FLMCP_BRIDGE_DIR. "
                  "A change requires a bridge restart."),
        _path_row("Plugin database", database, bool(database and database.is_dir()), "Verified",
                  "Detected under user data. Read-only; queries use it as-is."),
        _path_row("fLMCP managed dirs", managed, managed.is_dir(), "Configured",
                  "Managed dirs (tunnel-runs, journal, receipts) are created automatically. "
                  "No manual edits; cleanup only via documented procedures."),
    ]


def _midi_names() -> list[str]:
    from . import midi_wake

    try:
        return list(midi_wake.midi_output_names())
    except Exception:  # noqa: BLE001 - MIDI enumeration can fail on odd drivers
        return []


def _wake_state() -> tuple[str, bool, str]:
    """(name, detected, note) for the MIDI wake port."""
    from . import midi_wake

    configured = os.environ.get("FLMCP_MIDI_PORT", "").strip()
    if configured.casefold() == "virtual":
        name = _call(midi_wake.virtual_wake_port_name, default="fLMCP")
        return str(name), True, "virtual wake source (configured via FLMCP_MIDI_PORT=virtual)"
    matched = _call(midi_wake.wake_port_name, _midi_names(), default=None)
    if matched:
        return str(matched), True, "detected MIDI output matching the wake port marker"
    if configured:
        return configured, False, ("configured FLMCP_MIDI_PORT is not among the detected "
                                   "MIDI outputs")
    return ("loopMIDI port named 'fLMCP'", False,
            "no loopMIDI/fLMCP MIDI port detected — create one named 'fLMCP' "
            "(or set FLMCP_MIDI_PORT)")


def _midi_rows() -> list[str]:
    wake_name, wake_ok, wake_note = _wake_state()
    names = _midi_names()
    if names:
        shown = ", ".join(names[:6]) + ("…" if len(names) > 6 else "")
        outputs_row = (
            "<tr><td>FL Studio MIDI outputs</td>"
            f"<td>{_status_chip('Configured', _OK)}</td>"
            f'<td class="helper">Detected outputs: {_esc(shown)}</td></tr>'
        )
    else:
        outputs_row = (
            "<tr><td>FL Studio MIDI outputs</td>"
            f"<td>{_status_chip(_UNKNOWN, _MUTED)}</td>"
            '<td class="helper">Name list needs a live FL session</td></tr>'
        )
    wake_row = (
        f"<tr><td>{_esc(wake_name)}</td>"
        f"<td>{_status_chip('Configured' if wake_ok else 'Not detected', _OK if wake_ok else _MUTED)}</td>"
        f'<td class="helper">{_esc(wake_note)}</td></tr>'
    )
    return [wake_row, outputs_row]


def _module_found(name: str) -> bool:
    import importlib.util

    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def _module_version(name: str) -> str | None:
    import importlib.metadata

    try:
        return importlib.metadata.version(name)
    except Exception:  # noqa: BLE001 - metadata can be absent for namespace installs
        return None


def _audio_dep_rows() -> list[str]:
    from .cli import AUDIO_EXTRA_MODULES

    rows = []
    for name in AUDIO_EXTRA_MODULES:
        if _module_found(name):
            version = _module_version(name)
            note = f"Installed ✓ {version}" if version else "Installed ✓ (version not reported)"
            rows.append(
                '<div class="field">'
                f'<div class="row"><span class="mono">{_esc(name)}</span>'
                f"{_status_chip('Verified', _OK)}</div>"
                f'<div class="helper">{_esc(note)}</div></div>'
            )
        else:
            rows.append(
                '<div class="field">'
                f'<div class="row"><span class="mono">{_esc(name)}</span>'
                f"{_status_chip('Unavailable', _ERR)}</div>"
                f'<div class="helper">Not installed — install hint: pip install {_esc(name)}</div></div>'
            )
    return rows


def _pref_field(label: str, value: str, note: str) -> str:
    return (f'<div class="field"><label>{_esc(label)}</label>'
            f'<div class="row"><span class="mono">{_esc(value)}</span></div>'
            f'<div class="helper">{_esc(note)}</div></div>')


def _startup_pref_rows() -> list[str]:
    from .action_journal import default_journal_path

    if os.environ.get("FLMCP_JOURNAL_PERSIST", "").strip().casefold() in _TRUTHY:
        target = os.environ.get("FLMCP_JOURNAL_PATH", "").strip() or str(_call(default_journal_path))
        journal_value = f"Persist to file — {target}"
        journal_note = ("File mode honors FLMCP_JOURNAL_PATH (shown) or the default path; "
                        "applies on the next start.")
    else:
        journal_value = "Session memory (default)"
        journal_note = ("Set FLMCP_JOURNAL_PERSIST=1 to persist; file mode also honors "
                        "FLMCP_JOURNAL_PATH. Applies on the next start.")
    return [
        _pref_field("Journal persistence", journal_value, journal_note),
        _pref_field("Start bridge with FL Studio", "Manual start (flmcp start)",
                    "No auto-start preference is stored; the supervised tunnel launches "
                    "on demand with `flmcp start`."),
    ]


def _row_val(row: dict, key: str, default: str = "") -> str:
    want = key.casefold()
    for name, value in row.items():
        if str(name).casefold() == want:
            return str(value)
    return default


def _scripts_installed() -> bool:
    from .cli import BRIDGE_SCRIPT, PIANO_ROLL_SCRIPT

    bridge = _call(paths.bridge_dir, default=None)
    piano_roll = _call(paths.piano_roll_dir, default=None)
    return bool(bridge and (bridge / BRIDGE_SCRIPT).is_file()
                and piano_roll and (piano_roll / PIANO_ROLL_SCRIPT).is_file())


def _fl_input_state(fl_running: bool) -> tuple[str, str]:
    """(word, class) for 'FL input enabled': needs a live session, then the
    same check the doctor makes (a MIDI input whose ScriptFolder is the
    fLMCP Bridge and whose Enabled flag is set)."""
    if not fl_running:
        return _UNKNOWN, _MUTED
    from . import cli

    rows = _call(cli.fl_midi_inputs, default=())
    for row in rows:
        if (_row_val(row, "ScriptFolder") == "fLMCP Bridge"
                and _row_val(row, "Enabled") == "1"):
            return "Verified", _OK
    return "Not detected", _MUTED


def _diagnostic_rows() -> list[str]:
    scripts_ok = _scripts_installed()
    wake_name, wake_ok, _ = _wake_state()
    input_word, input_cls = _fl_input_state(_fl_instances() > 0)
    return [
        f'<div class="row">{_status_chip("Verified" if scripts_ok else "Not detected", _OK if scripts_ok else _MUTED)}'
        "<span>Scripts installed</span></div>",
        f'<div class="row">{_status_chip("Configured" if wake_ok else "Not detected", _OK if wake_ok else _MUTED)}'
        f"<span>Wake port ({_esc(wake_name)})</span></div>",
        f'<div class="row">{_status_chip(input_word, input_cls)}<span>FL input enabled</span></div>',
    ]


def _doctor_report_path() -> str:
    # The designated doctor-report location in the per-user managed root
    # (design/settings.html "Outputs"); the panel never writes it itself.
    return str(_managed_root() / "doctor-report.json")


def _settings(query: dict | None = None) -> dict:
    tunnel_id = ""
    try:
        tunnel_id = str(_tunnel_state().get("tunnel_id") or "")
    except Exception:  # noqa: BLE001 - credential display never breaks the page
        pass
    credential_text, credential_class = _credential_state(tunnel_id)
    wake_name, wake_ok, _wake_note = _wake_state()
    header_status, header_class = _header_state()
    return {
        "header_status": header_status, "header_status_class": header_class,
        "paths": _path_rows(),
        "midi_rows": _midi_rows(),
        "audio_deps": _audio_dep_rows(),
        "startup_prefs": _startup_pref_rows(),
        "diagnostics_status": _diagnostic_rows(),
        "version": __version__,
        "doctor_report_path": _doctor_report_path(),
        "credential_state": credential_text,
        "credential_state_class": credential_class,
        "wake_port_name": wake_name,
        "wake_port_state": "Configured" if wake_ok else "Not detected",
        "wake_port_class": _OK if wake_ok else _MUTED,
        "sample_note": _SAMPLE_NOTE,
        **_startup_config_values(),
    }


# ---------------------------------------------------------------------------
# Dispatcher
# ---------------------------------------------------------------------------

def _capabilities(query: dict | None = None) -> dict:
    params = query or {}
    family = str(params.get("family") or "").strip()
    q = str(params.get("q") or "").strip()
    rows = _capability_rows(family, q)
    if not rows:
        rows = [_no_match_row(6, "capabilities")]
    header_status, header_class = _header_state()
    return {
        "header_status": header_status, "header_status_class": header_class,
        "capability_rows": rows,
        "family_options": _options(_capability_families(), family, "All families"),
        "q": q,
        "sample_note": _SAMPLE_NOTE,
    }


def _no_match_row(columns: int, page: str) -> str:
    return (f'<tr><td colspan="{columns}"><span class="helper">No {page} rows '
            f"match the active filter — clear the search or choose another "
            f"value.</span></td></tr>")


def _fallback(page: str, error: Exception) -> dict:
    """Last-resort truthful page: every status key becomes Unknown/Not
    detected with a note. collect() must never raise past this point."""
    reason = f"{type(error).__name__}: {error}"
    unknown = (_UNKNOWN, _MUTED)
    not_detected = ("Not detected", _MUTED)
    if page == "overview":
        keys = {"header_status": "Not detected", "header_status_class": _MUTED}
        for key in ("fl_status", "bridge_status", "tunnel_status", "project_status",
                    "operation_status"):
            word, cls = not_detected if key == "tunnel_status" else unknown
            keys[key] = word
            keys[key + "_class"] = cls
        keys.update({
            "fl_edition": _UNKNOWN, "fl_pid": _UNKNOWN, "fl_api": _UNKNOWN,
            "bridge_protocol": _UNKNOWN, "bridge_version": _UNKNOWN,
            "bridge_compat": _UNKNOWN, "bridge_compat_class": _MUTED,
            "tunnel_id": "not configured",
            "tunnel_run": _DASH, "tunnel_pid": _DASH,
            "tunnel_recovery_note": "no recovery log recorded",
            "project_title": _UNKNOWN, "project_channels": _UNKNOWN,
            "project_patterns": _UNKNOWN, "project_mixer": _UNKNOWN,
            "operation_name": _DASH, "operation_request_id": _DASH,
            "operation_receipt_note": reason,
            "refreshed_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "sample_note": _SAMPLE_NOTE,
        })
        return keys
    if page == "connections":
        return {
            "header_status": "Not detected", "header_status_class": _MUTED,
            "stdio_clients": [], "tunnel_status": not_detected[0],
            "tunnel_status_class": not_detected[1],
            "tunnel_state_note": reason, "tunnel_id": "not configured",
            "tunnel_profile": "read", "credential_state": _UNKNOWN,
            "credential_state_class": _MUTED,
            "supervisor_note": reason, "recovery_log_path": "no recovery log recorded",
            "can_start": "1" if os.name == "nt" else "", "can_stop": "",
            "config_profile": "full", "config_client": "", "config_tunnel_id": "",
            "config_tempos": "", "config_midi_port": "",
            "profile_full_disabled": "disabled", "profile_read_disabled": "",
            "profile_tempo_disabled": "",
            "sample_note": _SAMPLE_NOTE,
        }
    if page == "capabilities":
        return {
            "header_status": "Not detected", "header_status_class": _MUTED,
            "capability_rows": [], "sample_note": _SAMPLE_NOTE,
            "family_options": _options(_capability_families(), "", "All families"),
            "q": "",
        }
    if page == "activity":
        return {
            "header_status": "Not detected", "header_status_class": _MUTED,
            "activity_rows": [_activity_row(_DASH, "activity unavailable", "unknown", _WARN, "Unknown", _DASH)],
            "unresolved": [], "sample_note": _SAMPLE_NOTE, "note": reason,
            "result_options": _options(_ACTIVITY_RESULT_WORDS, "", "All results"),
            "q": "",
        }
    if page == "settings":
        return {
            "header_status": "Not detected", "header_status_class": _MUTED,
            "paths": [], "midi_rows": [], "audio_deps": [], "startup_prefs": [],
            "diagnostics_status": [], "version": __version__,
            "doctor_report_path": _doctor_report_path(),
            "credential_state": _UNKNOWN, "credential_state_class": _MUTED,
            "wake_port_name": "fLMCP", "wake_port_state": _UNKNOWN,
            "wake_port_class": _MUTED,
            "config_profile": "full", "config_client": "", "config_tunnel_id": "",
            "config_tempos": "", "config_midi_port": "",
            "sample_note": _SAMPLE_NOTE, "note": reason,
        }
    return {"sample_note": _SAMPLE_NOTE, "note": reason}


def collect(page: str, query: dict | None = None) -> dict:
    """The template keys for one panel page, from the real surfaces only.

    ``query`` carries the page's GET filter parameters (capabilities:
    family/q, activity: result/q); providers ignore unknown keys. Raises
    ValueError("unknown page") for a page name outside the contract; every
    other failure collapses into the design's truthful states.
    """
    name = str(page).strip().casefold()
    provider = {
        "overview": _overview,
        "connections": _connections,
        "capabilities": _capabilities,
        "activity": _activity,
        "settings": _settings,
    }.get(name)
    if provider is None:
        raise ValueError("unknown page")
    try:
        data = provider(query)
    except Exception as exc:  # noqa: BLE001 - rule 2: providers never break the panel
        data = _fallback(name, exc)
    return data
