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
    "FLMCP_MIDI_PORT",
})
_KEY_ENV = "FLSP_TUNNEL_RUNTIME_KEY"
_PROFILE = "fl-studio-plugin-pro"


def clean_environment(source, *, server=False):
    allowed = _OS_ENV | (_REMOTE_ENV if server else frozenset())
    return {key: value for key, value in source.items() if key.upper() in allowed}


def remote_environment(source, profile, target, tempos):
    from .bridge_client import _tempo_milli
    from .protocol import decode_object, valid_identity

    env = clean_environment(source)
    if profile not in ("read", "tempo"):
        raise ValueError("Unsupported remote profile")
    env.update(FLMCP_REMOTE_PROFILE=profile, FLMCP_MIDI_PORT="fLMCP")
    if target:
        identity = decode_object(target.encode("utf-8"))
        if not valid_identity(identity):
            raise ValueError("Invalid explicit controller/project generation")
        env["FLMCP_REMOTE_TARGET"] = json.dumps(identity, separators=(",", ":"))
    if profile == "tempo":
        if not target or not tempos:
            raise ValueError("Tempo profile requires an explicit target and approved pair")
        values = [_tempo_milli(float(v)) for v in tempos.split(",")]
        if len(values) != 2 or None in values or values[0] == values[1]:
            raise ValueError("Expected two distinct BPM values")
        env["FLMCP_REMOTE_TEMPOS"] = ",".join(str(v / 1000) for v in values)
    elif tempos:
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


def main():
    if sys.argv[1:] == ["--stdio"]:
        server_main()
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--client", required=True, type=Path, help="Verified separate official binary")
    parser.add_argument("--tunnel-id", required=True, help="New FL Studio tunnel ID, not CodexPro")
    parser.add_argument("--profile", choices=("read", "tempo"), default="read")
    parser.add_argument("--target", help="Explicit locally approved controller/project identity JSON")
    parser.add_argument("--tempos", help="Two approved BPM values, required only for tempo profile")
    parser.add_argument("--prepare-only", action="store_true", help="Create a nonsecret local profile; no network or key")
    args = parser.parse_args()
    if os.name != "nt":
        parser.error("The dedicated launcher is currently qualified on Windows only")
    client = args.client.absolute()
    regular_path(client)
    if not client.is_file():
        parser.error("Official tunnel-client executable missing")
    env = remote_environment(os.environ, args.profile, args.target, args.tempos)
    if re.fullmatch(r"tunnel_[a-z0-9]{32}", args.tunnel_id) is None:
        parser.error("Expected a newly provisioned official tunnel ID")
    if not args.prepare_only and not sys.stdin.isatty():
        raise SystemExit("Use a local interactive terminal for the protected key prompt")
    # Match the native preflight to the child environment, not inherited overrides.
    os.environ.clear()
    os.environ.update(env)
    root = Path(os.environ["LOCALAPPDATA"]) / "FLStudioPluginPro" / "tunnel-runs"
    regular_path(root.parent.parent)
    root.parent.mkdir(exist_ok=True)
    regular_path(root.parent)
    root.mkdir(exist_ok=True)
    regular_path(root)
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
        from .protocol import PROTOCOL
        ping = BridgeClient().ping()
        if (ping.get("identity") != json.loads(env["FLMCP_REMOTE_TARGET"])
                or ping.get("project_state") != "ready" or ping.get("protocol") != PROTOCOL):
            raise SystemExit("Selected project generation is not ready; refusing to start")
    key = read_runtime_key()
    if not key.startswith("sk-") or re.fullmatch(r"[A-Za-z0-9_-]+", key) is None:
        raise SystemExit("Invalid runtime API key format")
    env[_KEY_ENV] = key
    del key
    try:
        subprocess.run(runtime_arguments(client, directory, "doctor"), env=env, check=True)
        subprocess.run(runtime_arguments(client, directory, "run"), env=env, check=True)
    finally:
        env.pop(_KEY_ENV, None)


if __name__ == "__main__":
    main()
