"""Operator-run, isolated official Secure MCP Tunnel launcher (Windows first)."""
from __future__ import annotations

import argparse
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

# Start from an allowlist, never from the existing tunnel's environment.
_OS_ENV = frozenset({
    "SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "COMSPEC", "PATH", "PATHEXT",
    "TEMP", "TMP", "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "APPDATA",
    "LOCALAPPDATA", "PROGRAMDATA", "USERNAME", "PROGRAMFILES",
    "PROGRAMFILES(X86)", "PROGRAMW6432", "PROCESSOR_ARCHITECTURE",
    "NUMBER_OF_PROCESSORS", "LANG", "LC_ALL", "HOME",
})
_REMOTE_ENV = frozenset({
    "FLMCP_REMOTE_PROFILE", "FLMCP_REMOTE_TARGET", "FLMCP_REMOTE_TEMPOS",
    "FLMCP_REMOTE_OPERATOR_BOUND", "FLMCP_REMOTE_OPERATOR_FINGERPRINT",
    "FLMCP_MIDI_PORT", "FLMCP_USER_DATA_DIR", "FLMCP_BRIDGE_DIR",
})
_KEY_ENV = "FLSP_TUNNEL_RUNTIME_KEY"
_PROFILE = "fl-studio-plugin-pro"


def clean_environment(source, *, server=False):
    allowed = _OS_ENV | (_REMOTE_ENV if server else frozenset())
    return {key: value for key, value in source.items() if key.upper() in allowed}


def remote_environment(source, profile, target, tempos, *, user_data_dir=None, bridge_dir=None,
                       midi_port="fLMCP"):
    from .bridge_client import parse_approved_tempos
    from .protocol import decode_object, valid_identity

    env = clean_environment(source)
    if profile not in ("full", "read", "tempo"):
        raise ValueError("Unsupported remote profile")
    if (not isinstance(midi_port, str) or not midi_port.strip()
            or len(midi_port) > 256 or any(ord(c) < 32 for c in midi_port)):
        raise ValueError("Expected an explicit MIDI port name")
    env.update(FLMCP_REMOTE_PROFILE=profile, FLMCP_MIDI_PORT=midi_port)
    if profile == "full":
        # Full remote access serves the whole surface; keep a durable audit
        # trail for remote mutations unless the operator pinned their own.
        env.setdefault("FLMCP_TOOLSETS", "all,compact,unsupported")
        env.setdefault("FLMCP_JOURNAL_PERSIST", "1")
    for name, value in (("FLMCP_USER_DATA_DIR", user_data_dir), ("FLMCP_BRIDGE_DIR", bridge_dir)):
        if value is not None:
            directory = Path(value)
            if (not directory.is_absolute() or ".." in directory.parts or not directory.is_dir()
                    or os.path.expandvars(str(directory)) != str(directory)
                    or "$" in str(directory) or "%" in str(directory)):
                raise ValueError("Explicit FL configuration must be an existing absolute directory")
            regular_path(directory)
            env[name] = str(directory)
    if target:
        identity = decode_object(target.encode("utf-8"))
        if not valid_identity(identity):
            raise ValueError("Invalid explicit controller/project generation")
        env["FLMCP_REMOTE_TARGET"] = json.dumps(identity, separators=(",", ":"))
    if profile == "tempo":
        if not target or not tempos:
            raise ValueError("Tempo profile requires an explicit target and approved pair")
        values = parse_approved_tempos(tempos)
        env["FLMCP_REMOTE_TEMPOS"] = ",".join(str(v / 1000) for v in values)
    elif tempos and profile != "full":
        raise ValueError("Read profile does not accept an approved tempo pair")
    return env


def regular_path(path: Path):
    """Refuse linked/reparse-point paths, including existing ancestors."""
    for item in (path, *path.parents):
        info = item.lstat()
        if item.is_symlink() or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("Linked configuration or executable path refused")


def profile_arguments(client, directory, tunnel_id, python):
    if re.fullmatch(r"tunnel_[a-z0-9]{32}", tunnel_id) is None:
        raise ValueError("Expected a newly provisioned official tunnel ID")
    # Forward-slash paths avoid Windows backslash escape ambiguity in the
    # official client's command parser. Neither the ID nor the key is in argv
    # of the MCP subprocess.
    command = f'"{Path(python).as_posix()}" -I -m fl_studio_mcp.tunnel_launch --stdio'
    base = [str(client), "init", "--sample", "sample_mcp_stdio_local",
            "--profile", _PROFILE, "--profile-dir", str(directory)]
    return base + ["--tunnel-id", tunnel_id, "--mcp-command", command,
                   "--control-plane-api-key-ref", "env:" + _KEY_ENV,
                   "--health-listen-addr", "127.0.0.1:0"]


def runtime_arguments(client, directory, verb):
    args = [str(client), verb, "--profile", _PROFILE, "--profile-dir", str(directory),
            "--allow-remote-ui=false", "--log.http-raw-unsafe=false",
            "--cloudflared.managed=false", "--open-web-ui=false"]
    if verb == "doctor":
        return args + ["--explain"]
    if verb != "run":
        raise ValueError("Unsupported runtime command")
    return args + ["--health.url-file", str(directory / "health.url"),
                   "--pid.file", str(directory / "runtime.pid")]


def server_main():
    # The official stdio subprocess inherits the runtime environment.
    # Scrub all but the minimal OS and selected remote settings before imports.
    clean = clean_environment(os.environ, server=True)
    os.environ.clear()
    os.environ.update(clean)
    from .remote_profile import main
    main()


def _masked_input(read_char, stream):
    """Read console characters without ever echoing their values."""
    chars = []
    try:
        while True:
            char = read_char()
            if char in ("\r", "\n"):
                return "".join(chars)
            if char in ("\x03", "\x1a", "\x1b"):
                raise KeyboardInterrupt
            if char in ("\x00", "\xe0"):
                read_char()  # Consume the Windows extended-key scan code.
                continue
            if char == "\b":
                if chars:
                    chars.pop()
                    stream.write("\b \b")
                    stream.flush()
                continue
            if not re.fullmatch(r"[A-Za-z0-9_-]", char):
                raise SystemExit("Invalid character in runtime API key")
            chars.append(char)
            stream.write("*")
            stream.flush()
    finally:
        chars.clear()
        stream.write("\n")
        stream.flush()


def read_runtime_key():
    """Require the local Windows console; never fall back to visible input."""
    if (os.name != "nt" or not sys.stdin.isatty() or not sys.stderr.isatty()
            or sys.stdin is not sys.__stdin__):
        raise SystemExit("Use a local interactive terminal for the protected key prompt")
    import msvcrt

    sys.stderr.write("Dedicated FL Studio runtime API key (masked): ")
    sys.stderr.flush()
    return _masked_input(msvcrt.getwch, sys.stderr)


def stored_key_path(tunnel_id):
    if re.fullmatch(r"tunnel_[a-z0-9]{32}", tunnel_id) is None:
        raise ValueError("Invalid tunnel identity")
    return Path(os.environ["LOCALAPPDATA"]) / "FLStudioPluginPro" / (tunnel_id + ".dpapi")


def _dpapi(data, *, context, decrypt=False):
    """Current-user Windows DPAPI; no plaintext credential file."""
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_ubyte))]

    buffer = ctypes.create_string_buffer(data)
    source = Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte)))
    # Bind the encrypted record to this product and tunnel identity. A blob
    # copied to a different tunnel's credential path must not authenticate it.
    entropy_bytes = ("FLStudioPluginPro:runtime:v1:" + context).encode("utf-8")
    entropy_buffer = ctypes.create_string_buffer(entropy_bytes)
    entropy = Blob(len(entropy_bytes), ctypes.cast(entropy_buffer, ctypes.POINTER(ctypes.c_ubyte)))
    output = Blob()
    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    method = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    method.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p,
                       ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
    method.restype = wintypes.BOOL
    try:
        if not method(ctypes.byref(source), None, ctypes.byref(entropy), None, None, 1, ctypes.byref(output)):
            raise OSError("Windows credential protection failed")
        return ctypes.string_at(output.data, output.size)
    finally:
        ctypes.memset(buffer, 0, len(buffer))
        if output.data:
            ctypes.memset(output.data, 0, output.size)
            kernel.LocalFree(output.data)


def valid_key(key):
    return isinstance(key, str) and key.startswith("sk-") and re.fullmatch(r"[A-Za-z0-9_-]+", key) is not None


def load_runtime_key(path):
    regular_path(path.parent)
    if not os.path.lexists(path):
        return None
    regular_path(path)
    if not path.is_file() or not 0 < path.stat().st_size <= 65536:
        raise ValueError("Invalid protected credential file")
    key = _dpapi(path.read_bytes(), context=path.name, decrypt=True).decode("ascii")
    if not valid_key(key):
        raise ValueError("Stored runtime credential invalid")
    return key


def store_runtime_key(path, key, *, replace=False):
    if not valid_key(key):
        raise ValueError("Invalid runtime API key format")
    regular_path(path.parent)
    if os.path.lexists(path):
        regular_path(path)
        if not replace or not path.is_file():
            raise FileExistsError("Protected credential already exists")
    encrypted = _dpapi(key.encode("ascii"), context=path.name)
    # A unique same-directory file prevents partial credential publication.
    temporary = None
    owned = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".credential-", delete=False) as output:
            temporary = Path(output.name)
            owned = os.fstat(output.fileno())
            output.write(encrypted)
            output.flush()
            os.fsync(output.fileno())
        if replace:
            os.replace(temporary, path)
        else:
            os.rename(temporary, path)  # Windows refuses an existing destination.
    finally:
        if temporary is not None and owned is not None and os.path.lexists(temporary):
            regular_path(temporary)
            current = temporary.stat()
            if (temporary.parent == path.parent and temporary.name.startswith(".credential-")
                    and stat.S_ISREG(current.st_mode) and os.path.samestat(owned, current)):
                temporary.unlink()



# Keep the non-inheritable job handle open until this launcher process exits.
# Closing it while the launcher belongs to the job terminates the launcher too.
_lifecycle_job = None


def claim_lifecycle(tunnel_id):
    """Atomically own one tunnel lifecycle and all descendants on Windows."""
    import ctypes
    from ctypes import wintypes

    global _lifecycle_job
    if re.fullmatch(r"tunnel_[a-z0-9]{32}", tunnel_id) is None:
        raise ValueError("Invalid tunnel identity")
    if _lifecycle_job is not None:
        raise RuntimeError("Launcher already owns a tunnel lifecycle")

    class BasicLimits(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64),
                    ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", wintypes.DWORD),
                    ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t),
                    ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t),
                    ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD)]

    class ExtendedLimits(ctypes.Structure):
        _fields_ = [("BasicLimitInformation", BasicLimits),
                    ("IoInfo", ctypes.c_uint64 * 6),
                    ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t)]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL
    kernel.SetInformationJobObject.argtypes = [
        wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel.SetInformationJobObject.restype = wintypes.BOOL
    kernel.GetCurrentProcess.argtypes = []
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel.AssignProcessToJobObject.restype = wintypes.BOOL
    # The same name also refuses a competing launcher during orphan cleanup.
    ctypes.set_last_error(0)
    job = kernel.CreateJobObjectW(None, r"Global\FLStudioPluginPro-" + tunnel_id)
    error = ctypes.get_last_error()
    if not job:
        raise OSError("Could not acquire dedicated Windows tunnel lifecycle")
    if error == 183:  # ERROR_ALREADY_EXISTS
        kernel.CloseHandle(job)
        raise RuntimeError("Dedicated tunnel lifecycle is already owned")
    limits = ExtendedLimits()
    limits.BasicLimitInformation.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not kernel.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
        kernel.CloseHandle(job)
        raise OSError("Could not configure dedicated Windows tunnel lifecycle")
    if not kernel.AssignProcessToJobObject(job, kernel.GetCurrentProcess()):
        kernel.CloseHandle(job)
        raise OSError("Could not bind launcher to its dedicated Windows lifecycle")
    _lifecycle_job = job


# Only normal, successfully authenticated exits get this marker. Failed,
# interrupted, legacy and unexpected profiles are retained for diagnosis.
STOP_MARKER = "stop-requested"
_RUN_FILES = frozenset({_PROFILE + ".yaml", "health.url", "runtime.pid",
                        "recovery.jsonl", "operator-target-binding.json",
                        STOP_MARKER})
COMPLETED_MARKER = ".completed.json"
_KEEP_COMPLETED = 5

# Automatic tunnel recovery (operator-directed): the supervisor relaunches the
# official runtime when it exits on its own, unless `flmcp stop` recorded a
# stop marker in every live run directory before touching any process.
_BACKOFF_START_SECONDS = 2.0
_BACKOFF_MAX_SECONDS = 60.0
_RESTART_WINDOW_SECONDS = 600.0
_RESTART_CAP = 4  # give up on the (cap + 1)-th exit inside the window
_TENURE_RESET_SECONDS = 300.0  # one healthy tenure this long clears the count


def mark_completed(directory):
    regular_path(directory)
    entries = list(directory.iterdir())
    if not entries or not all(item.name in _RUN_FILES for item in entries):
        return
    manifest = {}
    for item in entries:
        regular_path(item)
        info = item.stat()
        if not stat.S_ISREG(info.st_mode):
            return
        manifest[item.name] = [info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns]
    with (directory / COMPLETED_MARKER).open("x", encoding="utf-8") as output:
        json.dump(manifest, output)


def completed_profile(directory):
    """Return exact previously marked file identities, or refuse cleanup."""
    try:
        regular_path(directory)
        if not directory.is_dir() or re.fullmatch(r"run-[a-z0-9_]+", directory.name) is None:
            return None
        marker = directory / COMPLETED_MARKER
        regular_path(marker)
        marker_info = marker.stat()
        if not stat.S_ISREG(marker_info.st_mode) or not 0 < marker_info.st_size <= 4096:
            return None
        manifest = json.loads(marker.read_text(encoding="utf-8"))
        if (not isinstance(manifest, dict) or not manifest
                or not set(manifest) <= _RUN_FILES
                or {p.name for p in directory.iterdir()} != set(manifest) | {COMPLETED_MARKER}):
            return None
        identities = {marker: marker_info}
        for name, recorded in manifest.items():
            item = directory / name
            regular_path(item)
            info = item.stat()
            if (not stat.S_ISREG(info.st_mode)
                    or recorded != [info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns]):
                return None
            identities[item] = info
        return identities
    except (OSError, ValueError, TypeError):
        return None


def prune_completed_profiles(root, *, keep=_KEEP_COMPLETED, preserve=None):
    """Bound clean-run retention in this tunnel's directory only, under its job."""
    regular_path(root)
    candidates = []
    for directory in root.iterdir():
        if directory != preserve and completed_profile(directory) is not None:
            candidates.append(directory)
    # Newest marker first. Do not touch unmarked, linked or changed directories.
    candidates.sort(key=lambda p: (p / COMPLETED_MARKER).stat().st_mtime_ns, reverse=True)
    for directory in candidates[max(0, keep - (preserve is not None)):]:
        directory_info = directory.stat()
        identities = completed_profile(directory)
        if identities is None or directory.parent != root:
            continue
        # Revalidate the entire set before unlinking; never recurse or follow links.
        regular_path(directory)
        if not os.path.samestat(directory_info, directory.stat()):
            continue
        for item, info in identities.items():
            regular_path(item)
            current = item.stat()
            if (not os.path.samestat(info, current) or current.st_size != info.st_size
                    or current.st_mtime_ns != info.st_mtime_ns):
                break
        else:
            if set(directory.iterdir()) != set(identities):
                continue
            ordered = [p for p in identities if p.name != COMPLETED_MARKER] + [directory / COMPLETED_MARKER]
            for item in ordered:
                regular_path(item)
                current = item.stat()
                info = identities[item]
                if (not os.path.samestat(directory_info, directory.stat())
                        or not os.path.samestat(info, current)
                        or current.st_size != info.st_size or current.st_mtime_ns != info.st_mtime_ns):
                    raise RuntimeError("Completed run changed during cleanup")
                item.unlink()
                if os.path.lexists(item):
                    raise RuntimeError("Completed run file remained after cleanup")
            if list(directory.iterdir()) or not os.path.samestat(directory_info, directory.stat()):
                raise RuntimeError("Completed run directory changed during cleanup")
            directory.rmdir()
            if os.path.lexists(directory):
                raise RuntimeError("Completed run directory remained after cleanup")


def record_operator_approval(env, metadata):
    """Bind the remote process to the operator-approved project state.

    Operator-mediated explicit binding (approved smallest alternative for the API
    45 identity limitation): the operator running the approval at this machine
    vouches for the pinned generation and its structural fingerprint, taken from
    a fresh `project.metadata`. Both reach the remote process together; the
    profile refuses a flag without the fingerprint, so the marker alone can never
    satisfy the target gate. Returns the recorded fingerprint.
    """
    from .remote_profile import project_state

    state = project_state(metadata if isinstance(metadata, dict) else {})
    if any(state[key] is None for key in state):
        raise ValueError("Operator approval requires a complete project fingerprint")
    env["FLMCP_REMOTE_OPERATOR_BOUND"] = "1"
    env["FLMCP_REMOTE_OPERATOR_FINGERPRINT"] = json.dumps(state, sort_keys=True, separators=(",", ":"))
    print("Operator approval binds project "
          f"{json.dumps(state['title'])} (channels={state['channel_count']}, patterns={state['pattern_count']}, "
          f"mixer tracks={state['mixer_tracks']}, PPQ={state['ppq']}); verify this is the "
          "project you just checked at the FL window", flush=True)
    return state


def capture_consistent_approval(client, ping, env):
    """Capture the operator-approved fingerprint consistently (audit A08).

    Identity arrives in one bridge exchange and the fingerprint in a second, so
    a same-process project transition during capture could pair the approved
    generation's identity with another project's fingerprint. Read metadata
    twice around a second ping and require both to be stable; any drift refuses
    the approval and the operator re-runs it with the intended project open.
    A transition that completes entirely before the capture stays the
    documented operator-vouching risk, not something this check can detect.
    """
    from .remote_profile import project_state

    first = client.call("project.metadata")
    recheck = client.ping()
    second = client.call("project.metadata")
    if recheck.get("identity") != ping.get("identity") or recheck.get("project_state") != "ready":
        raise ValueError("The bridge identity changed during approval capture")
    state = project_state(first if isinstance(first, dict) else {})
    if state != project_state(second if isinstance(second, dict) else {}):
        raise ValueError("The loaded project changed during approval capture; "
                         "re-run approval with the intended project open")
    return record_operator_approval(env, first)


def approved_http_environment(profile, tempos, *, operator_approve):
    """FLMCP_REMOTE_* variables for `flmcp serve-http`, bound to the live target.

    The launcher's checks and operator decision without a tunnel: the bridge must
    be ready and match this build; when the controller cannot prove which project
    is loaded, `operator_approve` records the project fingerprint. The result
    holds no secrets; serve-http still needs OAuth or a loopback static token.
    """
    from . import __version__
    from .bridge_client import BridgeClient
    from .protocol import PROTOCOL, valid_identity

    client = BridgeClient()
    ping = client.ping()
    if (ping.get("project_state") != "ready" or ping.get("protocol") != PROTOCOL
            or ping.get("bridge_version") != __version__
            or not valid_identity(ping.get("identity"))):
        raise SystemExit("Selected project generation is not ready; refusing to bind")
    env = remote_environment({}, profile, json.dumps(ping["identity"]), tempos)
    if ping.get("project_binding_verified") is not True:
        if not operator_approve:
            raise SystemExit(
                "Native project binding is not verified; refusing to bind (pass "
                "--operator-approve-target after personally verifying the loaded "
                "project at the FL window)")
        try:
            capture_consistent_approval(client, ping, env)
        except ValueError as exc:
            raise SystemExit(f"Refusing target approval: {exc}") from None
    return env


def approve_operator_target(ping, directory: Path, state, *, auto_rebind: bool = False) -> None:
    """Record an operator-mediated target binding (approved smallest alternative).

    API 45 provides no reliable native project identity, so `project_binding_verified`
    can never be produced. The operator running this approval at the machine vouches
    for the currently ready generation; the binding record documents that vouching
    and the project fingerprint every later remote call must still match. Identity
    drift and fingerprint drift both fail closed. With ``auto_rebind`` the record
    instead describes the fingerprint-matching inference made by `flmcp start`
    after an identity rotation - no human re-vouched, and the text says so.
    """
    identity = ping.get("identity")
    if auto_rebind:
        limitation = (
            "Recorded by automatic re-bind: the controller identity rotated (FL "
            "restart) but the loaded project's structural fingerprint (title, "
            "channel/pattern/mixer-track counts, PPQ) still matches this binding, "
            "so `flmcp start` re-bound without a new operator vouching. A different "
            "file sharing those structural fields would be accepted. Identity drift "
            "refuses further remote access; a same-process project transition is "
            "detected only through the recorded project fingerprint.")
    else:
        limitation = (
            "API 45 provides no native project identity; the operator "
            "personally verified the loaded project and vouches for this "
            "generation. Identity drift refuses further remote access; a "
            "same-process project transition is detected only through the "
            "recorded project fingerprint (title, channel/pattern/mixer-track "
            "counts, PPQ).")
    record = {
        "binding": "operator-mediated",
        "identity": identity,
        "pid": ping.get("pid"),
        "project_state": ping.get("project_state"),
        "project_fingerprint": state,
        "timestamp": time.time(),
        "limitation": limitation,
    }
    path = directory / "operator-target-binding.json"
    path.write_text(json.dumps(record, indent=1), encoding="utf-8")
    print("Operator-mediated target binding recorded:", path, flush=True)


def main():
    if sys.argv[1:] == ["--stdio"]:
        server_main()
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--client", required=True, type=Path, help="Verified separate official binary")
    parser.add_argument("--tunnel-id", required=True, help="New FL Studio tunnel ID, not CodexPro")
    parser.add_argument("--profile", choices=("full", "read", "tempo"), default="read")
    parser.add_argument("--target", help="Explicit locally approved controller/project identity JSON")
    parser.add_argument("--tempos", help="Two approved BPM values, required only for tempo profile")
    parser.add_argument("--user-data-dir", type=Path, help="Explicit existing FL user-data directory")
    parser.add_argument("--bridge-dir", type=Path, help="Explicit existing shared bridge directory")
    parser.add_argument("--midi-port", default="fLMCP", help="Explicit local MIDI wake port")
    parser.add_argument("--operator-approve-target", action="store_true",
                        help="Operator-mediated target binding: vouch for the currently ready "
                             "generation at this machine (API 45 identity limitation). Requires "
                             "the project verified ready in FL Studio; drift still fails closed.")
    parser.add_argument("--auto-rebind", action="store_true",
                        help="With --operator-approve-target: the parent `flmcp start` re-bound "
                             "an identity rotation automatically because the loaded project's "
                             "structural fingerprint matches the recorded binding; the record "
                             "must describe that inference, not a fresh human vouch.")
    parser.add_argument("--prepare-only", action="store_true", help="Create a nonsecret local profile; no network or key")
    parser.add_argument("--replace-key", action="store_true", help="Prompt for and validate a replacement runtime key")
    args = parser.parse_args()
    if os.name != "nt":
        parser.error("The dedicated launcher is currently qualified on Windows only")
    client = args.client.absolute()
    regular_path(client)
    if not client.is_file() or client.suffix.casefold() != ".exe":
        parser.error("Verified official tunnel-client executable required")
    env = remote_environment(os.environ, args.profile, args.target, args.tempos,
                             user_data_dir=args.user_data_dir, bridge_dir=args.bridge_dir,
                             midi_port=args.midi_port)
    if re.fullmatch(r"tunnel_[a-z0-9]{32}", args.tunnel_id) is None:
        parser.error("Expected a newly provisioned official tunnel ID")
    # Claim before creating profiles, prompting, rotating or launching children.
    try:
        claim_lifecycle(args.tunnel_id)
    except RuntimeError as exc:
        # A live supervisor (or one parked at the key prompt) owns the job: a
        # bare traceback told the user nothing about the tunnel actually
        # still running (round-3 seams finding).
        raise SystemExit(
            f"{exc}. The dedicated tunnel for this ID is already running and "
            "still supervised - keep using it, or run `flmcp stop` first to "
            "replace it.") from None
    # Match the native preflight to the child environment, not inherited overrides.
    os.environ.clear()
    os.environ.update(env)
    root = Path(os.environ["LOCALAPPDATA"]) / "FLStudioPluginPro" / "tunnel-runs"
    regular_path(root.parent.parent)
    root.parent.mkdir(exist_ok=True)
    regular_path(root.parent)
    root.mkdir(exist_ok=True)
    regular_path(root)
    # The new per-tunnel subdirectory isolates retention from older unmarked
    # run directories and other products. Never remove legacy evidence.
    root = root / args.tunnel_id
    root.mkdir(exist_ok=True)
    regular_path(root)
    prune_completed_profiles(root)
    directory = Path(tempfile.mkdtemp(prefix="run-", dir=root))
    regular_path(directory)
    init = profile_arguments(client, directory, args.tunnel_id, sys.executable)
    subprocess.run(init, env=env, check=True)
    print("Dedicated profile:", directory, flush=True)
    if args.prepare_only:
        print("Profile prepared; no remote connection attempted.", flush=True)
        return
    if args.target:
        from .bridge_client import BridgeClient
        from . import __version__
        from .midi_wake import midi_output_names, wake_port_name
        from .protocol import PROTOCOL
        if wake_port_name(midi_output_names()) is None:
            raise SystemExit("Selected MIDI wake port is unavailable; refusing to start")
        ping = BridgeClient().ping()
        # Establish the launch conditions before anything is approved or recorded.
        if (ping.get("identity") != json.loads(env["FLMCP_REMOTE_TARGET"])
                or ping.get("project_state") != "ready" or ping.get("protocol") != PROTOCOL
                or ping.get("bridge_version") != __version__):
            raise SystemExit("Selected project generation is not ready; refusing to start")
        if ping.get("project_binding_verified") is not True:
            if not args.operator_approve_target:
                raise SystemExit(
                    "Native project binding is not verified; refusing target approval "
                    "(pass --operator-approve-target after personally verifying the "
                    "loaded project at the FL window to vouch for this generation)")
            try:
                # Distinct name: `client` is the verified tunnel-client executable
                # path that run_authenticated executes below.
                bridge = BridgeClient()
                state = capture_consistent_approval(bridge, ping, env)
            except ValueError as exc:
                raise SystemExit(f"Refusing target approval: {exc}") from None
            approve_operator_target(ping, directory, state, auto_rebind=args.auto_rebind)
    run_authenticated(client, directory, env, stored_key_path(args.tunnel_id),
                      replace_key=args.replace_key)
    mark_completed(directory)
    prune_completed_profiles(root, preserve=directory)


def await_runtime_ready(client, directory, process, env, *, timeout=90):
    """Require the official health probe and an authenticated control-plane poll."""
    deadline = time.monotonic() + timeout
    # Do not pass the runtime credential to the independent health subprocess.
    probe_env = clean_environment(env)
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError("Dedicated runtime exited before readiness")
        health = directory / "health.url"
        pid_file = directory / "runtime.pid"
        if health.is_file() and pid_file.is_file():
            regular_path(health)
            regular_path(pid_file)
            if health.stat().st_size > 256 or pid_file.stat().st_size > 32:
                raise RuntimeError("Invalid runtime readiness locator")
            url = health.read_text(encoding="ascii").strip()
            port = re.fullmatch(r"http://127[.]0[.]0[.]1:([0-9]{1,5})/?", url)
            if port is None or not 1 <= int(port[1]) <= 65535:
                raise RuntimeError("Invalid loopback runtime readiness URL")
            if pid_file.read_text(encoding="ascii").strip() == str(process.pid):
                try:
                    result = subprocess.run(
                        [str(client), "health", "--url", url, "--pid", str(process.pid),
                         "--require-control-plane-poll"],
                        env=probe_env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                        timeout=min(10, max(1, deadline-time.monotonic())), check=False)
                    if result.returncode == 0 and process.poll() is None:
                        return
                except subprocess.TimeoutExpired:
                    pass  # Read-only readiness probe, not a mutation retry.
        time.sleep(0.25)
    raise TimeoutError("Dedicated runtime did not become authenticated and ready")


def stop_requested(directory) -> bool:
    """True when `flmcp stop` marked this run directory for shutdown."""
    try:
        return (Path(directory) / STOP_MARKER).is_file()
    except OSError:
        return False


def record_recovery(directory, *, exit_code, restart, delay) -> None:
    """Append one durable recovery line; logging must never break recovery."""
    line = json.dumps({"ts": time.time(), "exit_code": exit_code,
                       "restart": restart, "delay_seconds": delay})
    try:
        with (Path(directory) / "recovery.jsonl").open("a", encoding="utf-8") as out:
            out.write(line + "\n")
    except OSError:
        pass


def _clear_stale_locators(directory) -> None:
    """Drop the previous generation's readiness locators so the relaunched
    client republishes them (await_runtime_ready refuses mismatches)."""
    for name in ("health.url", "runtime.pid"):
        target = Path(directory) / name
        try:
            if target.exists():
                regular_path(target)
                target.unlink()
        except (OSError, ValueError):
            pass  # a reparse-point locator must not kill the supervisor


def supervise_runtime(client, directory, env, key, credential, *, enroll,
                      replace_key=False, ready=None, popen=None, sleep=None,
                      mono=None, loader=None):
    """Own the official runtime for the whole session, recovering exits.

    Automatic tunnel recovery (operator-directed, matching the CodexPro full
    runtime's behavior): when the client exits on its own - crash, control-
    plane restart, network death - relaunch it in the SAME prepared profile
    with the SAME approved binding, so remote clients reconnect without
    operator action. A deliberate `flmcp stop` writes a stop marker into the
    run directory before touching any process; a clean exit never recovers.
    Restarts back off exponentially. More than _RESTART_CAP exits inside
    _RESTART_WINDOW_SECONDS gives up loudly: a flapping runtime or a fatal
    credential problem needs an operator, not a loop. One healthy tenure of
    _TENURE_RESET_SECONDS clears the count, so isolated blips never trip the
    cap. The first (operator-attended) attempt still surfaces readiness
    failures instead of looping.
    """
    ready = ready or await_runtime_ready
    popen = popen or (lambda: subprocess.Popen(
        runtime_arguments(client, directory, "run"), env=env))
    sleep = sleep or time.sleep
    mono = mono or time.monotonic
    loader = loader or load_runtime_key
    restarts: list[float] = []
    delay = _BACKOFF_START_SECONDS
    while True:
        if stop_requested(directory):
            return  # stop landed while we were backing off: do not spawn again
        env[_KEY_ENV] = key if enroll else loader(credential)
        started = mono()
        exit_code = 0
        failed_ready = None
        try:
            with popen() as process:
                try:
                    ready(client, directory, process, env)
                    if process.poll() is not None:
                        raise RuntimeError(
                            "Dedicated runtime exited before credential publication")
                    if enroll:
                        store_runtime_key(credential, key, replace=replace_key)
                        print("Dedicated runtime credential stored using Windows "
                              "current-user protection.", flush=True)
                        enroll = False
                    if stop_requested(directory):
                        process.terminate()
                        process.wait(timeout=10)
                        return
                    exit_code = process.wait()
                finally:
                    if process.poll() is None:
                        # The Popen handle is owned by this invocation, never an
                        # arbitrary PID.
                        process.terminate()
                        process.wait(timeout=10)
        except (RuntimeError, TimeoutError) as exc:
            if not restarts:
                raise  # operator-attended first attempt reports honestly
            failed_ready = exc
        finally:
            env.pop(_KEY_ENV, None)
        if failed_ready is None and (exit_code == 0 or stop_requested(directory)):
            return
        now = mono()
        restarts = [stamp for stamp in restarts
                    if now - stamp < _RESTART_WINDOW_SECONDS]
        if now - started >= _TENURE_RESET_SECONDS:
            restarts.clear()
        restarts.append(now)
        if len(restarts) > _RESTART_CAP:
            raise SystemExit(
                f"Dedicated tunnel runtime failed {len(restarts)} times within "
                f"{_RESTART_WINDOW_SECONDS // 60} minutes; giving up so a broken "
                "runtime cannot loop forever. Inspect " + str(directory) +
                " and run `flmcp start` again.")
        if (failed_ready is not None and isinstance(failed_ready, (ValueError, OSError))
                and not isinstance(failed_ready, TimeoutError)):
            # A corrupt credential blob or locked file is an operator problem:
            # surface it with the same guidance the crash loop gets instead of
            # a bare traceback (round-3 audit).
            raise SystemExit(
                f"Dedicated tunnel runtime could not be relaunched: {failed_ready}. "
                "Inspect " + str(directory) + " and run `flmcp start` again.")
        reason = (f"readiness failed ({failed_ready})" if failed_ready is not None
                  else f"exited with code {exit_code}")
        print(f"Dedicated tunnel runtime {reason}; recovering in {delay:.0f}s "
              f"(restart {len(restarts)} within "
              f"{_RESTART_WINDOW_SECONDS // 60} min)", flush=True)
        record_recovery(directory, exit_code=-1 if failed_ready is not None else exit_code,
                        restart=len(restarts), delay=delay)
        _clear_stale_locators(directory)
        sleep(delay)
        delay = min(delay * 2, _BACKOFF_MAX_SECONDS)


def run_authenticated(client, directory, env, credential, *, replace_key=False):
    key = None if replace_key else load_runtime_key(credential)
    enroll = key is None
    if enroll:
        key = read_runtime_key()
    if not valid_key(key):
        raise SystemExit("Invalid runtime API key format")
    env[_KEY_ENV] = key
    try:
        subprocess.run(runtime_arguments(client, directory, "doctor"), env=env, check=True)
    finally:
        env.pop(_KEY_ENV, None)
    supervise_runtime(client, directory, env, key, credential,
                      enroll=enroll, replace_key=replace_key)


if __name__ == "__main__":
    main()
