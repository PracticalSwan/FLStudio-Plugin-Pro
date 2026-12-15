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
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".credential-", delete=False) as output:
        temporary = Path(output.name)
        output.write(encrypted)
        output.flush()
        os.fsync(output.fileno())
    if replace:
        os.replace(temporary, path)
    else:
        os.rename(temporary, path)  # Windows refuses an existing destination.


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
    parser.add_argument("--replace-key", action="store_true", help="Prompt for and validate a replacement runtime key")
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
    run_authenticated(client, directory, env, stored_key_path(args.tunnel_id),
                      replace_key=args.replace_key)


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
        if enroll:
            store_runtime_key(credential, key, replace=replace_key)
            print("Dedicated runtime credential stored using Windows current-user protection.", flush=True)
        del key
        subprocess.run(runtime_arguments(client, directory, "run"), env=env, check=True)
    finally:
        env.pop(_KEY_ENV, None)


if __name__ == "__main__":
    main()
