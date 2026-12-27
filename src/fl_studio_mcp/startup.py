"""One-command startup for the dedicated tunnel + remote MCP chain (`flmcp start`).

The heavy lifting stays in :mod:`fl_studio_mcp.tunnel_launch` (identity gating,
approval capture, DPAPI-protected credential storage, native preflight and the
authenticated runtime). This module only removes the manual steps around it:

* reads a small per-user config (never the maintainer's paths or tunnel ID);
* derives the live controller identity from the bridge heartbeat, so the
  `--target` JSON never has to be copied by hand after an FL restart;
* decides between reusing the recorded operator binding (identity AND project
  fingerprint both still match, so the operator's vouching applies unchanged)
  and requiring explicit `--approve-target` consent for a new generation —
  identity rotation after an FL restart always needs that flag, because
  API 45 cannot prove which project is loaded and a human must vouch;
* launches the dedicated launcher as a child process and forwards its output;
* `flmcp stop` terminates the runtime recorded in the newest run's
  `runtime.pid` after checking it really is the official tunnel client;
  stop markers written into every live run directory first make the
  automatic recovery supervisor stand down.

The operator-mediated binding is a human gate by design: this wrapper never
vouches for a project generation the recorded binding does not already cover.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

from .tunnel_launch import COMPLETED_MARKER, STOP_MARKER, regular_path

_CONFIG = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))) \
    / "FLStudioPluginPro" / "start-config.json"
_RUNS = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))) \
    / "FLStudioPluginPro" / "tunnel-runs"
_TUNNEL_ID = "tunnel_[a-z0-9]{32}"


class StartError(RuntimeError):
    """A startup precondition failed; the message is shown to the user as-is."""


def load_config(explicit: Path | None, overrides: dict, *, launch: bool = True) -> dict:
    """Per-user config with strict validation; missing file falls back to the
    newest recorded run for tunnel_id, but `client` must come from the user.

    With ``launch=False`` only the JSON/keys/tunnel identity are validated:
    stopping a running tunnel must not require its config to still be
    launchable (a drifted profile/client would otherwise make the tunnel
    un-stoppable); the launcher-only checks below stay in ``launch=True``."""
    path = explicit or _CONFIG
    config: dict = {}
    if path.is_file():
        try:
            config = json.loads(path.read_text(encoding="utf-8"))
        except ValueError as exc:
            raise StartError(f"Config {path} is not valid JSON: {exc}") from None
        if not isinstance(config, dict):
            raise StartError(f"Config {path} must hold a JSON object")
    allowed = {"client", "tunnel_id", "profile", "tempos", "midi_port"}
    unknown = set(config) - allowed
    if unknown:
        raise StartError(f"Config {path} has unknown keys: {sorted(unknown)}")
    config.update({k: v for k, v in overrides.items() if v is not None})
    if not config.get("tunnel_id"):
        config["tunnel_id"] = discover_tunnel_id()
    if not launch:
        return config
    profile = config.get("profile", "full")
    if profile not in ("full", "read", "tempo"):
        raise StartError(f"Unsupported profile {profile!r}; expected full, read or tempo")
    tempos = config.get("tempos")
    if profile == "tempo" and not tempos:
        raise StartError("Profile 'tempo' needs two approved BPM values in the "
                         "config or --tempos (e.g. --tempos 126,127)")
    if not config.get("client"):
        # Only launching needs the client executable; `flmcp stop` works from
        # the run directory alone, so the requirement lives in launch().
        return config
    client = Path(str(config["client"]))
    try:
        regular_path(client)
    except (ValueError, OSError) as exc:
        raise StartError(f"Configured tunnel client is not usable: {exc}") from None
    if not client.is_file() or client.suffix.casefold() != ".exe":
        raise StartError(f"Configured tunnel client is not an .exe file: {client}")
    config["client_path"] = client.resolve()
    return config


def discover_tunnel_id() -> str | None:
    """Newest tunnel directory under tunnel-runs with a recorded binding.

    Returns None when nothing was ever launched, so the caller can ask for an
    explicit `--tunnel-id` instead of guessing.
    """
    import re

    best: tuple[float, str] | None = None
    if not _RUNS.is_dir():
        return None
    for tunnel_dir in _RUNS.iterdir():
        if re.fullmatch(_TUNNEL_ID, tunnel_dir.name) is None:
            continue
        newest = 0.0
        for record in tunnel_dir.glob("run-*/operator-target-binding.json"):
            try:
                newest = max(newest, record.stat().st_mtime)
            except OSError:
                continue
        if newest and (best is None or newest > best[0]):
            best = (newest, tunnel_dir.name)
    return best[1] if best else None


def newest_binding(tunnel_id: str) -> dict | None:
    """The most recent operator-target-binding.json for this tunnel, if any."""
    import re

    root = _RUNS / tunnel_id
    if re.fullmatch(_TUNNEL_ID, tunnel_id) is None or not root.is_dir():
        return None
    best: tuple[float, dict] | None = None
    for record in root.glob("run-*/operator-target-binding.json"):
        try:
            data = json.loads(record.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                continue  # a valid-JSON non-object record is corrupt, skip it
            stamp = float(data.get("timestamp") or record.stat().st_mtime)
        except (OSError, ValueError):
            continue
        if best is None or stamp > best[0]:
            best = (stamp, data)
    return best[1] if best else None


def save_config(explicit: Path | None, config: dict) -> None:
    """Persist the merged config (flags given once, reused afterwards)."""
    import tempfile

    path = explicit or _CONFIG
    stored = {k: v for k, v in config.items() if k in ("client", "tunnel_id",
                                                       "profile", "tempos", "midi_port")}
    path.parent.mkdir(parents=True, exist_ok=True)
    regular_path(path.parent)
    # Unique temp name: two concurrent `flmcp start` runs must not race on a
    # fixed .json.tmp path.
    fd, tmp_name = tempfile.mkstemp(prefix=".flmcp-config-", suffix=".tmp",
                                    dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(stored, indent=1) + "\n")
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    print("Stored per-user config:", path, flush=True)


def live_bridge_state() -> dict:
    """Fresh ping + project fingerprint from the bridge; fail closed with a
    clear message when FL or the bridge is not ready."""
    from . import __version__
    from .bridge_client import BridgeClient
    from .protocol import PROTOCOL

    try:
        ping = BridgeClient().ping()
    except Exception as exc:  # noqa: BLE001 - user-facing diagnosis
        raise StartError(
            f"FL Studio bridge is not reachable ({type(exc).__name__}: {exc}). "
            "Start FL Studio with the fLMCP Bridge controller enabled, then retry.") from None
    if ping.get("project_state") != "ready" or ping.get("protocol") != PROTOCOL \
            or ping.get("bridge_version") != __version__:
        raise StartError(
            f"Bridge is not ready for this build (project_state={ping.get('project_state')!r}, "
            f"bridge_version={ping.get('bridge_version')!r}). Install matching FL scripts "
            "(`flmcp install`) and restart FL Studio.")
    from .remote_profile import project_state as fingerprint

    try:
        metadata = BridgeClient().call("project.metadata")
    except Exception as exc:  # noqa: BLE001
        raise StartError(f"Cannot read project metadata: {exc}") from None
    return {"ping": ping, "fingerprint": fingerprint(metadata)}


def binding_is_current(binding: dict | None, live: dict) -> bool:
    """True only when the recorded vouching covers exactly this generation AND
    this project structure. Fingerprint drift (a different loaded project)
    forces the explicit `--approve-target` consent step (a human must look at
    FL); launch() alone auto re-binds after a pure identity rotation."""
    if not binding or binding.get("binding") != "operator-mediated":
        return False
    if binding.get("identity") != live["ping"].get("identity"):
        return False
    return binding.get("project_fingerprint") == live["fingerprint"]


def _client_setup_error() -> StartError:
    return StartError(
        "No tunnel-client executable recorded. Run once with:\n"
        "  flmcp start --client <path to the official tunnel-client.exe> "
        "[--tunnel-id <id>] [--profile full|read|tempo --tempos <bpm>,<bpm>]\n"
        "The path is stored per user in " + str(_CONFIG))


def launch(config: dict, live: dict, *, approve: bool) -> int:
    """Spawn the dedicated launcher as a child; it owns gating, credential and
    readiness. Reuse requires a recorded binding that still covers the live
    identity AND project. When only the identity rotated after an FL restart
    and the loaded project still matches the recorded fingerprint, plain
    `flmcp start` re-binds automatically (one printed notice); the child's
    `--operator-approve-target` capture re-records the binding for the new
    identity. A different loaded project still needs explicit
    `--approve-target` (printed fingerprint, human vouches at FL)."""
    import re

    if re.fullmatch(_TUNNEL_ID, str(config.get("tunnel_id") or "")) is None:
        raise StartError(
            f"tunnel id {config.get('tunnel_id')!r} is not a valid tunnel identity; "
            "pass --tunnel-id explicitly or fix the stored config")
    if not config.get("client"):
        raise _client_setup_error()
    client = Path(str(config["client"]))
    try:
        regular_path(client)
    except (ValueError, OSError) as exc:
        raise StartError(f"Configured tunnel client is not usable: {exc}") from None
    if not client.is_file() or client.suffix.casefold() != ".exe":
        raise StartError(f"Configured tunnel client is not an .exe file: {client}")
    config["client_path"] = client
    full = config.get("profile", "full") == "full"
    if full and approve:
        print("--approve-target has no effect under the full profile: no "
              "operator binding is recorded or required.", flush=True)
    reuse = rotated = False
    if full:
        # Full remote access is local parity by operator decision (2026-12-26):
        # whatever project is live is controllable, exactly like the local stdio
        # surface, so the operator-binding ceremony does not apply.
        pass
    else:
        binding = newest_binding(config["tunnel_id"])
        reuse = binding_is_current(binding, live)
        rotated = (not reuse and not approve
                   and binding is not None
                   and binding.get("binding") == "operator-mediated"
                   and binding.get("identity") != live["ping"].get("identity")
                   and binding.get("project_fingerprint") == live["fingerprint"])
        if rotated:
            # Operator-directed: a pure identity rotation with an unchanged project
            # re-binds without the manual approval ceremony. The child below still
            # runs the full consistent-approval capture, so it re-records the
            # binding from this same live state and refuses if the project moves.
            print("Identity rotated after an FL restart; the loaded project matches "
                  "the recorded fingerprint (title/counts/ppq) - re-binding automatically",
                  flush=True)
        elif not reuse and not approve:
            shown = binding.get("project_fingerprint") if binding else None
            raise StartError(
                "The recorded operator binding does not cover the currently loaded "
                "generation/project (FL restart or project change). Verify the project "
                "at the FL window, then run again with:\n"
                "  flmcp start --approve-target\n"
                f"Live controller identity: {json.dumps(live['ping'].get('identity'))}\n"
                f"Currently loaded project fingerprint: {json.dumps(live['fingerprint'])}\n"
                f"Recorded binding fingerprint: {json.dumps(shown)}")
    argv = [
        sys.executable, "-I", "-m", "fl_studio_mcp.tunnel_launch",
        "--client", str(config["client_path"]),
        "--tunnel-id", str(config["tunnel_id"]),
        "--profile", str(config.get("profile", "full")),
    ]
    if full:
        print("Full remote access: the tunnel serves the complete local surface "
              "for the live project (authenticated transport, fail-closed receipts).",
              flush=True)
    else:
        argv += [
            "--target", json.dumps(live["ping"]["identity"], separators=(",", ":")),
            "--operator-approve-target",
        ]
        if config.get("profile") == "tempo":
            argv += ["--tempos", str(config["tempos"])]
    if rotated:
        # The child records an honest binding: inference from the matching
        # fingerprint, not a fresh human vouch.
        argv += ["--auto-rebind"]
    if config.get("midi_port"):
        argv += ["--midi-port", str(config["midi_port"])]
    if full:
        print("Starting the dedicated tunnel runtime for", config["tunnel_id"],
              "(full profile: the complete local surface is served for the "
              "live project; no operator binding required)", flush=True)
    else:
        print("Starting the dedicated tunnel runtime for", config["tunnel_id"],
              "(reuse" if reuse else "auto re-bind" if rotated else "fresh operator approval",
              "of the recorded binding)", flush=True)
    try:
        return subprocess.run(argv, check=False).returncode
    except OSError as exc:
        raise StartError(f"Could not start the dedicated launcher: {exc}") from None


def _process_image_name(pid: int) -> str | None:
    """Image name of a live process, or None when it is not running (Windows).

    Distinguish a dead pid from one we may not open with
    :func:`_open_process_error`; a None here alone means "could not query"."""
    import ctypes

    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    kernel32 = ctypes.windll.kernel32  # noqa: SLF001 - Windows-only launch path
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return None
    name = ctypes.create_unicode_buffer(512)
    size = ctypes.c_ulong(len(name) - 1)
    ok = kernel32.QueryFullProcessImageNameW(handle, 0, name, ctypes.byref(size))
    kernel32.CloseHandle(handle)
    return name.value.rsplit("\\", 1)[-1].casefold() if ok else ""


def _open_process_error(pid: int) -> int:
    """The last error from opening ``pid`` (0 when it opens fine, Windows).

    ``use_last_error=True`` + ``ctypes.get_last_error()`` keeps the errno
    readout safe from ctypes' own internal calls clobbering GetLastError."""
    import ctypes

    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)  # noqa: SLF001 - Windows-only launch path
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if handle:
        kernel32.CloseHandle(handle)
        return 0
    return ctypes.get_last_error()


def _retire_marked_runs(root: Path) -> None:
    """Mark stop-marked run directories completed and prune old ones.

    `stop` records markers in every live run directory before touching any
    process. When no live runtime is found afterwards, those directories would
    otherwise keep the marker forever (pruning deliberately never touches
    unmarked directories), leaving doctor and the panel reporting dead
    "stop-requested" markers next to a live runtime. mark_completed only marks
    directories whose contents are entirely run files, and prune revalidates
    every identity before unlinking, so foreign content stays untouched."""
    from . import tunnel_launch

    for run in root.glob("run-*"):
        if not run.is_dir() or (run / COMPLETED_MARKER).exists():
            continue
        try:
            tunnel_launch.mark_completed(run)
        except (OSError, ValueError):
            continue  # foreign contents or a race: keep the directory untouched
    try:
        tunnel_launch.prune_completed_profiles(root)
    except (OSError, RuntimeError):
        pass  # cleanup is best-effort; the stop itself already succeeded


def stop(config: dict) -> int:
    """Terminate the newest run's runtime after verifying the PID is the
    official tunnel client (creation-time evidence, not a guessed process).
    Stop markers go into every live run directory first, so the automatic
    recovery supervisor shuts down instead of relaunching."""
    import re
    import time

    root = _RUNS / str(config.get("tunnel_id") or "")
    if re.fullmatch(_TUNNEL_ID, str(config.get("tunnel_id") or "")) is None or not root.is_dir():
        raise StartError(f"No run directory for {config.get('tunnel_id')!r}")
    # Recovery discipline: mark every live run directory BEFORE inspecting or
    # touching any process. The supervisor may hold a newer pid than any
    # locator shows or sit between generations; the marker makes it shut down
    # instead of resurrecting the runtime. A marker we cannot write refuses
    # the whole stop.
    for run in root.glob("run-*"):
        if not run.is_dir() or (run / COMPLETED_MARKER).exists():
            continue
        try:
            (run / STOP_MARKER).write_text(f"{time.time():.3f}\n", encoding="ascii")
        except OSError as exc:
            raise StartError(f"Could not mark {run} for stop: {exc}") from None
    newest: tuple[float, Path] | None = None
    for pid_file in root.glob("run-*/runtime.pid"):
        try:
            stamp = pid_file.stat().st_mtime
        except OSError:
            continue
        if newest is None or stamp > newest[0]:
            newest = (stamp, pid_file)
    if newest is None:
        _retire_marked_runs(root)
        print("No running runtime found (no runtime.pid under", root,
              "); stop marker recorded for any recovering supervisor")
        return 0
    pid_file = newest[1]
    try:
        raw = pid_file.read_text(encoding="ascii").strip()
        pid = int(raw)
    except (OSError, ValueError):
        raise StartError(f"Invalid runtime pid file {pid_file}") from None
    image = _process_image_name(pid)
    if image is None:
        # OpenProcess fails BOTH for a dead pid and for a live process we may
        # not open (elevation/ACL); never report success for the latter.
        if _open_process_error(pid) == 5:  # ERROR_ACCESS_DENIED
            raise StartError(
                f"Access denied querying runtime pid {pid} - it is likely still "
                "running under higher privileges. Re-run `flmcp stop` from a "
                "shell with matching elevation.")
        print(f"Runtime pid {pid} is not running (stale locator {pid_file}); "
              "stop marker recorded for any recovering supervisor")
        _retire_marked_runs(root)
        return 0
    if image != "tunnel-client.exe":
        raise StartError(
            f"Refusing to stop pid {pid}: it is {image or 'an unknown process'}, "
            "not the official tunnel client. Note: stop markers were already "
            "recorded, so a recovering supervisor stands down at its next "
            "boundary - re-run `flmcp start` if the tunnel should stay up.")
    def terminate(flag: str) -> None:
        argv = ["taskkill", "/PID", str(pid)]
        if flag:
            argv.append(flag)
        subprocess.run(argv, check=False,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    terminate("")  # graceful first; verify before escalating
    deadline = time.monotonic() + 5
    while _process_image_name(pid) is not None and time.monotonic() < deadline:
        time.sleep(0.25)
    if _process_image_name(pid) is not None:
        # The Go daemon has no window/message pump, so the graceful request is
        # ignored; force-terminate the SAME ownership-verified pid.
        terminate("/F")
        deadline = time.monotonic() + 5
        while _process_image_name(pid) is not None and time.monotonic() < deadline:
            time.sleep(0.25)
    if _process_image_name(pid) is not None:
        raise StartError(f"Failed to stop the tunnel runtime pid {pid}")
    print(f"Stopped the dedicated tunnel runtime (pid {pid}, {pid_file.parent.name})")
    return 0


def main(argv: list[str] | None = None) -> int:
    if os.name != "nt":
        print("flmcp start/stop is currently qualified on Windows only", file=sys.stderr)
        return 2
    parser = argparse.ArgumentParser(
        prog="flmcp start",
        description="One-command start/stop for the dedicated tunnel + remote MCP chain. "
                    "Reads the per-user config in %LOCALAPPDATA%\\FLStudioPluginPro, derives "
                    "the live identity from the bridge heartbeat and reuses the recorded "
                    "operator binding while the loaded project still matches it; a pure "
                    "identity rotation after an FL restart re-binds automatically, while a "
                    "changed project needs --approve-target after you verify the project "
                    "at the FL window.")
    parser.add_argument("--client", help="path to the official tunnel-client.exe (stored)")
    parser.add_argument("--tunnel-id", help="your provisioned tunnel ID (stored/discovered)")
    parser.add_argument("--profile", choices=("full", "read", "tempo"), help="remote profile (stored; full is the default)")
    parser.add_argument("--tempos", help="two approved BPM values for the tempo profile")
    parser.add_argument("--midi-port", help="MIDI wake port name (default fLMCP)")
    parser.add_argument("--config", type=Path, help="alternate config file")
    parser.add_argument("--approve-target", action="store_true",
                        help="vouch for the CURRENTLY loaded project when it differs from "
                             "the recorded binding (an identity-only rotation re-binds "
                             "automatically without this flag); verify the printed "
                             "fingerprint at the FL window first")
    parser.add_argument("--stop", action="store_true", help="stop the running runtime")
    args = parser.parse_args(argv)
    overrides = {"client": args.client, "tunnel_id": args.tunnel_id,
                 "profile": args.profile, "tempos": args.tempos, "midi_port": args.midi_port}
    try:
        config = load_config(args.config, overrides, launch=not args.stop)
        if args.stop:
            return stop(config)
        if any(v is not None for v in overrides.values()):
            save_config(args.config, config)
        if not config.get("client"):
            raise _client_setup_error()
        live = live_bridge_state()
        print("Bridge identity:", live["ping"].get("identity"))
        print("Loaded project:", json.dumps(live["fingerprint"]))
        return launch(config, live, approve=args.approve_target)
    except StartError as exc:
        print(f"flmcp start: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
