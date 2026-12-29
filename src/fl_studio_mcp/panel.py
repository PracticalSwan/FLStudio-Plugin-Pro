"""Loopback control-panel server (`flmcp panel`). Contract: docs/PANEL_CONTRACT.md.

Serves the Batch 11 design pages on 127.0.0.1 only, with REAL values injected
from :mod:`fl_studio_mcp.panel_data` (single source of the values). Stdlib
``http.server`` only: ThreadingHTTPServer, ephemeral port by default, one
stderr line on start, Ctrl+C shuts the panel down. No background service.

Route table
-----------

==========================  ====================================================
``GET /``                   overview page rendered through ``panel_data.collect``
``GET /<page>.html``        for overview/connections/capabilities/activity/
                            settings: rendered the same way
``GET /styles.css``         ``panel_templates/styles.css`` (fallback:
                            the repo checkout's ``design/styles.css``)
``GET /<variant>.html``     any other ``*.html`` served VERBATIM from
                            ``panel_templates/variants/`` (the six
                            state-annotation pages; design copies, no
                            substitution), plus ``tokens`` if present
``POST /action/tunnel-start``  pre-validates config + credential, then
                            spawns the ``flmcp start`` supervisor detached
                            (own process group, logged output); 409 with the
                            exact missing step when a precondition fails
``POST /action/tunnel-stop``   the ``flmcp stop`` code path (startup.stop)
``POST /action/doctor``        the ``flmcp doctor`` code path, read-only
``POST /action/profile``       stores the remote profile (value=full|read|tempo)
``POST /action/settings``      stores tunnel-start configuration fields
                               (blank = keep stored; launcher-identical rules)
anything else               404; GET on an action is 405; POST on a page 405
==========================  ====================================================

Template renderer contract (tiny on purpose)
--------------------------------------------

``{{key}}`` is replaced with ``html.escape(str(value))`` — quote-escaping
included, so values are safe in element text AND attribute position. Missing
keys render as the empty string (defaults live in panel_data, per the
contract). NEVER use str.format/% on HTML here.

Two deliberate exceptions, both documented in ``docs/PANEL_CONTRACT.md`` and
``panel_templates/README.md``:

* List-region keys (``stdio_clients``, ``capability_rows``, ``activity_rows``,
  ``unresolved``, ``paths``, ``midi_rows``, ``audio_deps``, ...) arrive from
  panel_data as PRE-RENDERED HTML row strings using only the design's own
  classes. They are joined and inserted verbatim (they are trusted builder
  output, not user data — panel_data escapes the cells it renders).
* ``can_start`` / ``can_stop`` sit in attribute position on the Start/Stop
  buttons. The contract value is ``"1"`` (allowed) or ``""`` (not allowed);
  the renderer maps that to "" / ``disabled`` so the button is disabled
  exactly when the operation is not available. The literal token
  ``disabled`` is accepted too, so either encoding stays truthful.

Action mapping (nothing new is authorized)
------------------------------------------

Actions reuse the exact CLI code paths and require ``confirm=yes`` in the
form body; the response re-renders the page's truthful state afterwards.

* ``tunnel-stop`` → ``startup.stop(startup.load_config(None, {}))``: bounded
  (deadline loops inside), never prompts.
* ``doctor`` → ``cli.cmd_doctor(Namespace(fix=False, install_loopmidi=False))``:
  read-only diagnostics; the report prints on the panel console.
* ``tunnel-start`` → pre-validates the recorded configuration and stored
  credential (409 with the exact missing step — client, tunnel ID, or a
  credential whose one-time enrollment still needs an interactive terminal),
  then spawns ``flmcp start`` DETACHED (own process group, logged output) —
  operator decision 2026-12-27: the GUI manages the tunnel like the CLI.
  The full profile needs no approval capture; the restricted profiles still
  record an operator binding inside the detached child.

Safety posture: bind 127.0.0.1 only and refuse anything else (stricter than
server.py's HTTP transport, which still allows authenticated remote
profiles); no credential values ever reach a template (panel_data renders the
store-existence state: "Protected credential stored" or "Not detected");
every dynamic value is escaped; static names are matched against
``[A-Za-z0-9_-]+`` so no path traversal is possible.
"""
from __future__ import annotations

import argparse
import html
import os
import re
import sys
import traceback
import webbrowser
from collections import namedtuple
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Mapping
from urllib.parse import parse_qs, urlsplit

LOOPBACK_HOST = "127.0.0.1"
DATA_PAGES = ("overview", "connections", "capabilities", "activity", "settings")
ACTION_PAGES = {"tunnel-start": "connections", "tunnel-stop": "connections",
                "doctor": "settings", "profile": "connections",
                "settings": "settings"}

TEMPLATES_DIR = Path(__file__).resolve().parent / "panel_templates"
VARIANTS_DIR = TEMPLATES_DIR / "variants"

_MAX_BODY_BYTES = 65536
_MAX_DRAIN_BYTES = 1024 * 1024  # bodies this small are drained fully: the 413
                                # is then reliably delivered, keep-alive intact
_MAX_TEMPLATE_BYTES = 1 << 20
_MAX_STATIC_BYTES = 4 << 20

_PLACEHOLDER = re.compile(r"\{\{\s*([A-Za-z0-9_]+)\s*\}\}")
_PAGE_ROUTE = re.compile(r"/([A-Za-z0-9_-]+)\.html")
_ACTION_ROUTE = re.compile(r"/action/([a-z][a-z-]*)")
_GATING_KEYS = frozenset({"can_start", "can_stop"})
_DISABLED_TOKENS = frozenset({"", "0", "disabled", "false", "no", "none"})
_HEADER_UNSAFE = re.compile(r"[\r\n\x00-\x1f]+")

Resp = namedtuple("Resp", "status content_type body headers")


def _windows() -> bool:
    """The tunnel start/stop code path is qualified on Windows only (indirection
    exists so tests can exercise the action gates without patching os.name)."""
    return os.name == "nt"


# ---------------------------------------------------------------------------
# Template rendering
# ---------------------------------------------------------------------------

def render_template(template: str, data: Mapping[str, object]) -> str:
    """Replace ``{{key}}`` with escaped values; see the module contract."""
    def replace(match: re.Match[str]) -> str:
        key = match.group(1)
        if key in _GATING_KEYS:
            return _gate_value(data.get(key))
        value = data.get(key, "")
        if value is None:
            return ""
        if isinstance(value, (list, tuple)):
            # Pre-rendered HTML rows from panel_data (trusted builder output,
            # design classes only) — inserted verbatim, never re-escaped.
            return "".join(str(item) for item in value)
        return html.escape(str(value), quote=True)

    return _PLACEHOLDER.sub(replace, template)


def _gate_value(value: object) -> str:
    """can_start/can_stop contract value "1"/"" -> ""/`disabled` attribute."""
    text = "" if value is None else str(value).strip().casefold()
    return "" if text not in _DISABLED_TOKENS else "disabled"


def _with_note(page_html: str, note: str) -> str:
    """Prepend the action outcome as a design-class .state-note (escaped), so
    the browser shows WHY the state looks the way it does without a template
    placeholder for it."""
    block = f'<div class="state-note">{html.escape(note, quote=True)}</div>'
    anchor = '<main class="main">'
    index = page_html.find(anchor)
    if index >= 0:
        cut = index + len(anchor)
        return page_html[:cut] + block + page_html[cut:]
    return block + page_html


def _header_safe(reason: str) -> str:
    # BaseHTTPRequestHandler encodes header values as Latin-1; the escaped
    # UTF-8 page retains the full localized reason.
    return _HEADER_UNSAFE.sub(" ", reason)[:400].encode("latin-1", "replace").decode("latin-1")


# ---------------------------------------------------------------------------
# panel_data access (tolerates the module's absence / partial state)
# ---------------------------------------------------------------------------

def _panel_data_module():
    """panel_data is owned by a parallel workstream and may be absent or
    broken; the import is retried per request so it is picked up the moment
    it lands. A failure keeps the panel serving placeholder pages."""
    try:
        from . import panel_data
        return panel_data
    except Exception:  # noqa: BLE001 - absence/broken state must not kill GETs
        return None


def _collect(page: str, query: dict | None = None) -> dict:
    module = _panel_data_module()
    if module is None:
        return {}
    collected = module.collect(page, query)
    return collected if isinstance(collected, dict) else {}


# ---------------------------------------------------------------------------
# Response builders
# ---------------------------------------------------------------------------

def _text_resp(status: int, page_html: str,
               headers: tuple[tuple[str, str], ...] = ()) -> Resp:
    return Resp(status, "text/html; charset=utf-8",
                page_html.encode("utf-8"), headers)


def _placeholder_html(lines: list[str]) -> str:
    body = "".join(f"<p>{html.escape(line, quote=True)}</p>" for line in lines)
    return ('<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
            '<title>FL Studio Plugin Pro panel</title>'
            '<link rel="stylesheet" href="/styles.css"></head>'
            f'<body><main class="main">{body}</main></body></html>')


def _not_found() -> Resp:
    return _text_resp(404, _placeholder_html(["No such panel page."]))


def _read_file(path: Path, limit: int) -> bytes | None:
    try:
        if not path.is_file() or path.stat().st_size > limit:
            return None
        return path.read_bytes()
    except OSError:
        return None


def _page_response(name: str, note: str | None = None,
                   query: dict | None = None) -> Resp:
    """Render one data page through panel_data; a missing template falls back
    to a placeholder listing what has not landed yet (integration must not
    block on the parallel template workstream). ``query`` carries the page's
    GET filter parameters (capabilities: family/q, activity: result/q)."""
    template_path = TEMPLATES_DIR / f"{name}.html"
    raw = _read_file(template_path, _MAX_TEMPLATE_BYTES)
    if raw is None:
        lines = [f"This page is not rendered yet: its template has not landed "
                 f"in panel_templates/ ({name}.html)."]
        if _panel_data_module() is None:
            lines.append("The panel_data module is not importable yet; live "
                         "values cannot be collected.")
        missing = [p for p in DATA_PAGES if not (TEMPLATES_DIR / f"{p}.html").is_file()]
        if missing:
            lines.append("Templates still missing: " + ", ".join(missing))
        return _text_resp(200, _placeholder_html(lines))
    try:
        data = _collect(name, query)
    except Exception as exc:  # noqa: BLE001 - partial panel_data must not kill GETs
        traceback.print_exc(file=sys.stderr)
        return _text_resp(500, _placeholder_html([
            f"Collecting live values for '{name}' failed; the panel kept serving.",
            f"Reason: {type(exc).__name__}: {exc}"]))
    page = render_template(raw.decode("utf-8", "replace"), data)
    if note:
        page = _with_note(page, note)
    return _text_resp(200, page)


def _variant_response(name: str) -> Resp:
    path = (VARIANTS_DIR / f"{name}.html").resolve()
    if not path.is_relative_to(VARIANTS_DIR.resolve()):
        return _not_found()  # unreachable given the route regex; belt & suspenders
    raw = _read_file(path, _MAX_STATIC_BYTES)
    if raw is None:
        return _not_found()
    return Resp(200, "text/html; charset=utf-8", raw, ())


def _styles_response() -> Resp:
    repo_copy = Path(__file__).resolve().parents[2] / "design" / "styles.css"
    for candidate in (TEMPLATES_DIR / "styles.css", repo_copy):
        raw = _read_file(candidate, _MAX_STATIC_BYTES)
        if raw is not None:
            return Resp(200, "text/css; charset=utf-8", raw, ())
    return _not_found()


def _query_of(path: str) -> dict[str, str]:
    """First value of each query-string parameter on a GET (filters only;
    actions stay POST-only). C0 control characters are stripped from echoed
    values (defense-in-depth; html.escape already blocks attribute breakout)."""
    parsed = parse_qs(urlsplit(path).query, keep_blank_values=True)
    out = {}
    for key, values in parsed.items():
        if not values:
            continue
        value = values[0]
        out[key] = "".join(ch for ch in value if ord(ch) >= 0x20)
    return out


def handle_get(path: str) -> Resp:
    route = urlsplit(path).path
    if route in ("/", "/index.html"):
        return _page_response("overview", query=_query_of(path))
    if route == "/styles.css":
        return _styles_response()
    action = _ACTION_ROUTE.fullmatch(route)
    if action:
        if action.group(1) in _ACTIONS:
            # Actions are POST-only and confirm-gated; a GET must never run one.
            return _text_resp(405, _placeholder_html([f"Action '{action.group(1)}' "
                                                      f"is POST-only."]),
                              (("Allow", "POST"),))
        return _not_found()
    match = _PAGE_ROUTE.fullmatch(route)
    if match:
        name = match.group(1)
        if name in DATA_PAGES:
            return _page_response(name, query=_query_of(path))
        return _variant_response(name)
    return _not_found()


def _referer_page(referer: str | None, default: str) -> str:
    """Re-render the page the action was clicked on (PRG-less: the POST answer
    IS the refreshed page). Only local data-page names are honoured."""
    if referer:
        match = _PAGE_ROUTE.fullmatch(urlsplit(referer).path)
        if match and match.group(1) in DATA_PAGES:
            return match.group(1)
    return default


def handle_post(path: str, form: dict[str, str], referer: str | None) -> Resp:
    route = urlsplit(path).path
    match = _ACTION_ROUTE.fullmatch(route)
    if match:
        return _action_response(match.group(1), form, referer)
    if _PAGE_ROUTE.fullmatch(route) or route in ("/", "/index.html", "/styles.css"):
        return _text_resp(405, _placeholder_html(["Pages are read-only; use GET."]),
                          (("Allow", "GET"),))
    return _not_found()


# ---------------------------------------------------------------------------
# Actions — the same code paths the CLI exposes, confirm-gated
# ---------------------------------------------------------------------------

def _action_tunnel_stop(form: dict[str, str]) -> tuple[bool, str]:
    """`flmcp stop`: startup.stop() after startup.load_config(). Non-interactive
    and bounded (deadline loops inside stop); never prompts."""
    if not _windows():
        return False, "flmcp start/stop is currently qualified on Windows only"
    from . import startup

    try:
        code = startup.stop(startup.load_config(None, {}, launch=False))
    except startup.StartError as exc:
        return False, f"flmcp stop refused: {exc}"
    if code == 0:
        return True, "Tunnel stop completed; state re-read from the run directories."
    return False, f"flmcp stop exited with code {code}"


def _action_tunnel_start(form: dict[str, str]) -> tuple[bool, str]:
    """Launch `flmcp start` detached (operator decision 2026-12-27: the GUI
    manages the tunnel like every other setting). The panel pre-validates the
    recorded configuration and credential — naming the exact missing step —
    then spawns the supervisor in its own detached process group with output
    appended to the per-user data dir; the action returns immediately and the
    status is re-read from the run directories."""
    if not _windows():
        return False, "flmcp start/stop is currently qualified on Windows only"
    import subprocess
    from . import startup
    from .tunnel_launch import stored_key_path

    try:
        config = startup.load_config(None, {})
    except startup.StartError as exc:
        return False, f"flmcp start cannot run from the panel ({exc})"
    if not config.get("client"):
        return False, ("No tunnel-client executable recorded. Set it in Settings "
                       "below (or run `flmcp start --client <official "
                       "tunnel-client.exe>` once in a terminal).")
    try:
        credential = stored_key_path(str(config.get("tunnel_id") or ""))
    except (ValueError, KeyError):
        return False, ("No valid tunnel identity recorded. Set it in Settings "
                       "below (or run `flmcp start --tunnel-id <id>` once in a "
                       "terminal).")
    if not credential.is_file():
        return False, ("No stored runtime credential for this tunnel: enrollment "
                       "needs a local masked prompt. Run `flmcp start` once in a "
                       "terminal to enroll it, then start from the panel.")
    profile = str(config.get("profile", "full"))
    if profile == "tempo" and not str(config.get("tempos") or "").strip():
        return False, ("The stored profile is 'tempo' but no approved tempo pair is "
                       "recorded. Set it in Settings below (two approved BPM values) "
                       "or switch the profile to full/read.")
    log_path = startup._CONFIG.parent / "panel-start.log"
    try:
        # Single-generation size rotation: the appended supervisor log is pure
        # diagnostics, so one `.log.1` generation keeps it bounded (b18 audit:
        # every panel start appended without any cap).
        if log_path.exists() and log_path.stat().st_size > 2 * 1024 * 1024:
            rotated = log_path.with_name(log_path.name + ".1")
            rotated.unlink(missing_ok=True)
            log_path.replace(rotated)
    except OSError:
        pass  # rotation is best-effort; appending must keep working
    command = [sys.executable, "-m", "fl_studio_mcp.cli", "start", "--profile", profile]
    flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    try:
        with open(log_path, "ab") as log:
            subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=log,
                             stderr=subprocess.STDOUT, creationflags=flags,
                             close_fds=True)
    except OSError as exc:
        return False, f"Tunnel launch failed to spawn: {type(exc).__name__}: {exc}"
    return True, (f"Tunnel launch detached (profile {profile}); output appends to "
                  f"{log_path}. Status refreshes from the run directories; if a "
                  f"runtime is already up or FL Studio is closed, the supervisor "
                  f"records the exact refusal in that log.")


def _action_doctor(form: dict[str, str]) -> tuple[bool, str]:
    """`flmcp doctor` without --fix: read-only diagnostics via the same
    function the CLI dispatches to; the report prints on the panel console."""
    from . import cli as cli_module

    code = cli_module.cmd_doctor(argparse.Namespace(fix=False, install_loopmidi=False))
    if code == 0:
        return True, "Doctor finished: no problems found."
    return True, f"Doctor finished with exit code {code}; see the panel console."


_PROFILES = ("full", "read", "tempo")


def _load_stored_config() -> tuple[dict, str | None]:
    """Read the stored start config tolerantly. The GUI must be able to repair
    a configuration the launcher refuses (tempo without tempos, a moved client
    .exe), so fall back to the raw stored JSON when `load_config` refuses and
    let the caller validate the merged result before saving."""
    import json

    from . import startup

    try:
        config = startup.load_config(None, {})
        if isinstance(config, dict):
            return config, None
    except startup.StartError:
        pass
    try:
        raw = json.loads(startup._CONFIG.read_text(encoding="utf-8"))
    except Exception:
        return {}, f"stored configuration is unreadable; fix or delete {startup._CONFIG}"
    if not isinstance(raw, dict):
        return {}, "stored configuration is not a JSON object"
    return raw, None


def _validate_merged_config(config: dict) -> str | None:
    """Launcher rules on the merged result, applied before saving."""
    profile = str(config.get("profile", "full"))
    if profile not in _PROFILES:
        return f"Merged profile is invalid ({profile!r}); expected full, read or tempo."
    if profile == "tempo" and not str(config.get("tempos") or "").strip():
        return ("Profile 'tempo' needs two approved BPM values: fill the tempos "
                "field, or switch the profile to full/read first.")
    return None


def _action_profile(form: dict[str, str]) -> tuple[bool, str]:
    """Store the remote profile used by the next `flmcp start`."""
    value = (form.get("value") or "").strip()
    if value not in _PROFILES:
        return False, "Profile must be one of: full, read, tempo."
    from . import startup

    config, note = _load_stored_config()
    if note:
        return False, f"Cannot load the stored configuration ({note})"
    config["profile"] = value
    startup.save_config(None, config)
    note = (" — it needs two approved BPM values in Settings before starting"
            if value == "tempo" else "")
    return True, f"Remote profile set to {value}; stored for the next flmcp start{note}."


def _action_settings(form: dict[str, str]) -> tuple[bool, str]:
    """Store tunnel-start configuration fields from the Settings editor.
    Blank fields mean 'keep the stored value'; every provided value is
    validated with the same rules the launcher applies."""
    from . import startup
    from .bridge_client import parse_approved_tempos

    config, load_note = _load_stored_config()
    if load_note:
        return False, f"Cannot load the stored configuration ({load_note})"
    updates: list[str] = []
    profile = (form.get("profile") or "").strip()
    if profile:
        if profile not in _PROFILES:
            return False, "Profile must be one of: full, read, tempo."
        config["profile"] = profile
        updates.append(f"profile={profile}")
    client = (form.get("client") or "").strip()
    if client:
        client_path = Path(client)
        try:
            startup.regular_path(client_path)
        except (ValueError, OSError) as exc:
            return False, f"Tunnel-client path refused: {exc}"
        if not client_path.is_file() or client_path.suffix.casefold() != ".exe":
            return False, "Tunnel-client path must be an existing .exe file."
        config["client"] = str(client_path.resolve())
        updates.append("client set")
    tunnel_id = (form.get("tunnel_id") or "").strip()
    if tunnel_id:
        if re.fullmatch(startup._TUNNEL_ID, tunnel_id) is None:
            return False, "Tunnel ID must be tunnel_ followed by 32 lowercase characters."
        config["tunnel_id"] = tunnel_id
        updates.append("tunnel_id set")
    tempos = (form.get("tempos") or "").strip()
    if tempos:
        try:
            parse_approved_tempos(tempos)
        except ValueError as exc:
            return False, f"Approved tempo pair refused: {exc}"
        config["tempos"] = tempos
        updates.append(f"tempos={tempos}")
    midi_port = (form.get("midi_port") or "").strip()
    if midi_port:
        if len(midi_port) > 256 or any(ord(ch) < 32 for ch in midi_port):
            return False, "MIDI port name must be short and printable."
        config["midi_port"] = midi_port
        updates.append(f"midi_port={midi_port}")
    if not updates:
        return False, "No changes submitted: fill at least one field."
    merged_error = _validate_merged_config(config)
    if merged_error:
        return False, merged_error
    startup.save_config(None, config)
    return True, "Stored tunnel configuration updated: " + ", ".join(updates) + "."


_ACTIONS = {
    "tunnel-start": _action_tunnel_start,
    "tunnel-stop": _action_tunnel_stop,
    "doctor": _action_doctor,
    "profile": _action_profile,
    "settings": _action_settings,
}


def _action_response(name: str, form: dict[str, str], referer: str | None) -> Resp:
    if name not in _ACTIONS:
        return _not_found()
    page = _referer_page(referer, ACTION_PAGES[name])
    if form.get("confirm") != "yes":
        return _text_resp(
            409,
            _placeholder_html([f"Action '{name}' requires confirm=yes in the POST form body."]),
            (("Allow", "POST"), ("X-Panel-Reason", _header_safe("confirm=yes missing"))))
    try:
        ok, reason = _ACTIONS[name](form)
    except Exception as exc:  # noqa: BLE001 - the panel must survive any action failure
        traceback.print_exc(file=sys.stderr)
        ok, reason = False, f"Action failed: {type(exc).__name__}: {exc}"
    rendered = _page_response(page, note=reason)
    return Resp(200 if ok else 409, rendered.content_type, rendered.body,
                rendered.headers + (("X-Panel-Reason", _header_safe(reason)),))


# ---------------------------------------------------------------------------
# HTTP plumbing
# ---------------------------------------------------------------------------

class PanelHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "flmcp-panel"
    sys_version = ""  # do not advertise the Python version
    timeout = 30  # bound a stalled/malformed client instead of pinning a thread

    def do_GET(self) -> None:
        self._dispatch(lambda: handle_get(self.path))

    def do_POST(self) -> None:
        def run() -> Resp:
            form, error = self._read_form()
            if error == "too-large":
                return _text_resp(413, _placeholder_html(["Request body too large."]))
            return handle_post(self.path, form, self.headers.get("Referer"))

        self._dispatch(run)

    def do_HEAD(self) -> None:
        self.do_GET()

    def _dispatch(self, producer) -> None:
        # Loopback fence: accept only the exact bound Host (kills DNS-rebinding
        # reads), and POSTs only without a foreign Origin header (browsers send
        # Origin on form/fetch POSTs; non-browser local clients omit it). The
        # surface stays unauthenticated by design; this keeps cross-site and
        # rebinding requests from reaching the handlers.
        expected = f"127.0.0.1:{self.server.server_address[1]}"
        origin = self.headers.get("Origin")
        if self.headers.get("Host") != expected:
            self._drain_body()
            self._send(_text_resp(421, _placeholder_html(
                ["Request does not match the loopback panel address."])))
            return
        if self.command == "POST" and origin is not None and origin != f"http://{expected}":
            # Consume an unread POST body first: closing with unread data
            # sends RST and aborts the client before it sees the response.
            self._drain_body()
            self._send(_text_resp(403, _placeholder_html(
                ["Cross-site panel POSTs are refused."])))
            return
        try:
            resp = producer()
        except Exception:  # noqa: BLE001 - a handler bug must not drop the connection
            traceback.print_exc(file=sys.stderr)
            resp = _text_resp(500, _placeholder_html(
                ["The panel hit an unexpected error; details are on its console."]))
        self._send(resp)

    def _drain_body(self) -> None:
        # Consume the declared request body so a keep-alive close cannot send
        # RST before the client reads the response. Bodies up to
        # _MAX_DRAIN_BYTES are drained fully (the response then stays
        # keep-alive); anything larger, a short socket, or an unparseable
        # length marks the connection for an explicit clean close.
        try:
            declared = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            self._unread_body = True
            return
        remaining = min(max(declared, 0), _MAX_DRAIN_BYTES)
        while remaining > 0:
            chunk = self.rfile.read(min(remaining, 65536))
            if not chunk:
                break
            remaining -= len(chunk)
        if remaining > 0 or declared > _MAX_DRAIN_BYTES:
            self._unread_body = True

    def _read_form(self) -> tuple[dict[str, str], str | None]:
        raw_length = self.headers.get("Content-Length")
        try:
            length = int(raw_length) if raw_length is not None else 0
        except ValueError:
            length = 0
            self._unread_body = True  # body present but unreadable: close, don't RST
        if length < 0:
            length = 0
        if length > _MAX_BODY_BYTES:
            if length <= _MAX_DRAIN_BYTES:
                self._drain_body()  # small overshoot: drain, then keep the connection
            else:
                self._unread_body = True  # absurd size: best-effort clean close
            return {}, "too-large"
        body = self.rfile.read(length) if length else b""
        parsed = parse_qs(body.decode("utf-8", "replace"), keep_blank_values=True)
        return {key: values[0] for key, values in parsed.items() if values}, None

    def _send(self, resp: Resp) -> None:
        if getattr(self, "_unread_body", False):
            self._unread_body = False
            self.close_connection = True
            resp = Resp(resp.status, resp.content_type, resp.body,
                        list(resp.headers) + [("Connection", "close")])
        self.send_response(resp.status)
        self.send_header("Content-Type", resp.content_type)
        self.send_header("Content-Length", str(len(resp.body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for key, value in resp.headers:
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(resp.body)

    def log_message(self, format, *args):  # noqa: A002 - stdlib signature
        # The contract logs exactly one stderr line on start; per-request
        # access noise stays off the operator console.
        pass


class PanelServer(ThreadingHTTPServer):
    daemon_threads = True  # Ctrl+C must win even if a handler thread is busy


def make_server(port: int | None = None, host: str = LOOPBACK_HOST) -> PanelServer:
    """Bind the panel to 127.0.0.1 ONLY (port None/0 -> ephemeral; the chosen
    port is on server.server_address[1]). Any other host raises ValueError."""
    if host != LOOPBACK_HOST:
        raise ValueError(
            f"The panel binds {LOOPBACK_HOST} only, refusing {host!r} — it is an "
            "unauthenticated local surface")
    if port is None:
        port = 0
    if not isinstance(port, int) or isinstance(port, bool) or not 0 <= port <= 65535:
        raise ValueError("port must be None or an integer in 0..65535")
    server = PanelServer((LOOPBACK_HOST, port), PanelHandler)
    if server.server_address[0] != LOOPBACK_HOST:  # post-bind assertion
        server.server_close()
        raise RuntimeError(f"panel bound to {server.server_address!r}, refusing")
    return server


def main(*, port: int | None = None, open_browser: bool = True) -> int:
    """Run the panel until Ctrl+C. One stderr line on start; the URL is also
    printed on stdout and opened in the system browser unless asked not to."""
    server = make_server(port)
    url = f"http://{LOOPBACK_HOST}:{server.server_address[1]}/"
    print(f"flmcp panel: serving {url} (Ctrl+C stops the panel)", file=sys.stderr)
    print(url)
    if open_browser:
        try:
            webbrowser.open(url)
        except Exception:  # noqa: BLE001 - a headless box must still serve
            print("flmcp panel: could not open a browser; open the URL manually",
                  file=sys.stderr)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
