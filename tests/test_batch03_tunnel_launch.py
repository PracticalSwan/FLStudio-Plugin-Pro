"""Local launch isolation. No live Platform credentials or network."""
import json
import os
import sys
from pathlib import Path

import pytest

from fl_studio_mcp import tunnel_launch as launch


def test_environment_isolated_and_credential_not_forwarded():
    foreign = {
        "PATH": "os-path", "SYSTEMROOT": "os-root",
        "CONTROL_PLANE_API_KEY": "synthetic", "OPENAI_API_KEY": "synthetic",
        "OPENAI_ADMIN_KEY": "synthetic", "TUNNEL_CLIENT_CONFIG": "unrelated",
        "TUNNEL_CLIENT_PROFILE": "unrelated", "MCP_COMMAND": "unrelated",
        "CLOUDFLARED_TUNNEL_TOKEN": "synthetic", "ALLOW_REMOTE_UI": "true",
        "FLMCP_REMOTE_PROFILE": "tempo", "FLMCP_TOOLSETS": "all",
        "FLMCP_BRIDGE_DIR": "unrelated", "PYTHONPATH": "unrelated",
    }
    env = launch.remote_environment(foreign, "read", None, None)
    assert env == {"PATH":"os-path","SYSTEMROOT":"os-root",
                   "FLMCP_REMOTE_PROFILE":"read","FLMCP_MIDI_PORT":"fLMCP"}
    env[launch._KEY_ENV] = "synthetic"
    assert launch.clean_environment(env,server=True) == {
        "PATH":"os-path","SYSTEMROOT":"os-root",
        "FLMCP_REMOTE_PROFILE":"read","FLMCP_MIDI_PORT":"fLMCP"}


@pytest.mark.parametrize("target,tempos", [
    (None,"126,127"), ('{"controller":"x","project":true}',"126,127"),
    ('{"controller":"x","project":0}',"126,126"),
    ('{"controller":"x","project":0}',"126,nan"),
    ('{"controller":"x","project":0}',"126,523"),
])
def test_invalid_tempo_configuration_rejected(target,tempos):
    with pytest.raises(ValueError):
        launch.remote_environment({}, "tempo", target, tempos)


def test_explicit_identity_and_pair():
    target = '{"controller":"123:test","project":0}'
    env=launch.remote_environment({}, "tempo", target, "126,127")
    assert json.loads(env["FLMCP_REMOTE_TARGET"])==json.loads(target)
    assert env["FLMCP_REMOTE_TEMPOS"]=="126.0,127.0"


def test_profile_isolated_and_argv_contains_no_key(tmp_path):
    synthetic_id="tunnel_"+"0"*32
    args=launch.profile_arguments(Path("client"),tmp_path,synthetic_id,sys.executable)
    assert "--force" not in args and "--profile-dir" in args
    assert args[args.index("--health-listen-addr")+1]=="127.0.0.1:0"
    assert args[args.index("--control-plane-api-key-ref")+1]=="env:"+launch._KEY_ENV
    assert "fl_studio_mcp.tunnel_launch --stdio" in args[args.index("--mcp-command")+1]
    for verb in ("doctor","run"):
        runtime=launch.runtime_arguments(Path("client"),tmp_path,verb)
        assert "--allow-remote-ui=false" in runtime and "--log.http-raw-unsafe=false" in runtime
        assert "--cloudflared.managed=false" in runtime
    with pytest.raises(ValueError):
        launch.profile_arguments(Path("client"),tmp_path,"not-an-id",sys.executable)


def test_stdio_scrubs_environment_before_import(monkeypatch):
    from fl_studio_mcp import remote_profile
    import unittest.mock
    with unittest.mock.patch.dict(os.environ,{"FLSP_TUNNEL_RUNTIME_KEY":"synthetic",
            "OPENAI_API_KEY":"synthetic","FLMCP_REMOTE_PROFILE":"read",
            "FLMCP_TOOLSETS":"all","FLMCP_BRIDGE_DIR":"unrelated"},clear=True):
        def observe():
            assert dict(os.environ)=={"FLMCP_REMOTE_PROFILE":"read","FLMCP_BRIDGE_DIR":"unrelated"}
        monkeypatch.setattr(remote_profile,"main",observe)
        launch.server_main()


def test_real_isolated_stdio_uses_only_read_profile():
    from anyio import run
    from mcp import StdioServerParameters
    from mcp.client import Client

    env=launch.remote_environment(os.environ,"read",None,None)
    env.update(FLSP_TUNNEL_RUNTIME_KEY="synthetic-not-a-real-key",
               FLMCP_TOOLSETS="all,compact,unsupported")
    params=StdioServerParameters(command=sys.executable,
        args=["-I","-m","fl_studio_mcp.tunnel_launch","--stdio"],env=env)
    async def exercise():
        async with Client(params,read_timeout_seconds=15) as client:
            assert {t.name for t in (await client.list_tools()).tools}=={
                "remote_health","remote_project_metadata","remote_transport_status"}
            assert not (await client.list_resources()).resources
            assert not (await client.list_prompts()).prompts
            for name,args in [("remote_set_tempo",{"bpm":127,"expected_bpm":126}),
                              ("fl_enable_toolsets",{"enable":["all"]}),
                              ("fl_call_raw",{"action":"transport.record"})]:
                result=await client.call_tool(name,args)
                assert result.is_error and "synthetic-not-a-real-key" not in str(result.content)
    run(exercise)


def test_masked_input_echoes_only_stars_and_supports_backspace():
    import io
    keys=iter(["a","b","\b","c","\x00","K","d","\r"])
    out=io.StringIO()
    assert launch._masked_input(lambda:next(keys),out)=="acd"
    assert out.getvalue()=="**\b \b**\n"


@pytest.mark.parametrize("key",["\x03","\x1a","\x1b"])
def test_masked_input_cancellation_never_returns_partial_key(key):
    import io
    keys=iter(["a",key])
    out=io.StringIO()
    with pytest.raises(KeyboardInterrupt):
        launch._masked_input(lambda:next(keys),out)
    assert out.getvalue()=="*\n"


def test_masked_prompt_refuses_redirected_streams(monkeypatch):
    import io
    monkeypatch.setattr(sys,"stdin",io.StringIO())
    monkeypatch.setattr(sys,"stderr",io.StringIO())
    with pytest.raises(SystemExit,match="interactive"):
        launch.read_runtime_key()


@pytest.mark.parametrize("invalid",["\t","é"," "])
def test_masked_input_rejects_invalid_characters_without_silent_truncation(invalid):
    import io
    keys=iter(["a",invalid,"b","\r"])
    out=io.StringIO()
    with pytest.raises(SystemExit,match="Invalid character"):
        launch._masked_input(lambda:next(keys),out)
    assert out.getvalue()=="*\n"


@pytest.mark.skipif(os.name != "nt", reason="Windows current-user DPAPI")
def test_dpapi_roundtrip_and_fresh_process(tmp_path):
    import subprocess
    import uuid
    synthetic = "sk-" + uuid.uuid4().hex
    path = tmp_path / "credential.dpapi"
    assert launch.load_runtime_key(path) is None
    launch.store_runtime_key(path, synthetic)
    assert synthetic.encode() not in path.read_bytes()
    assert launch.load_runtime_key(path) == synthetic
    # The child validates a digest, never emits or receives plaintext in argv.
    import hashlib
    digest = hashlib.sha256(synthetic.encode()).hexdigest()
    code = ("import hashlib,sys; from pathlib import Path; "
            "from fl_studio_mcp.tunnel_launch import load_runtime_key; "
            "assert hashlib.sha256(load_runtime_key(Path(sys.argv[1])).encode()).hexdigest()==sys.argv[2]")
    subprocess.run([sys.executable,"-I","-c",code,str(path),digest],check=True)
    original = path.read_bytes()
    with pytest.raises(FileExistsError):
        launch.store_runtime_key(path, "sk-"+uuid.uuid4().hex)
    assert path.read_bytes()==original
    replacement = "sk-"+uuid.uuid4().hex
    launch.store_runtime_key(path,replacement,replace=True)
    assert launch.load_runtime_key(path)==replacement


@pytest.mark.skipif(os.name != "nt", reason="Windows current-user DPAPI")
def test_dpapi_corruption_fails_closed(tmp_path):
    path=tmp_path/"corrupt.dpapi"
    data=b"not a protected credential"
    path.write_bytes(data)
    with pytest.raises(OSError,match="credential protection"):
        launch.load_runtime_key(path)
    assert path.read_bytes()==data


def test_independent_tunnel_credential_paths(monkeypatch,tmp_path):
    monkeypatch.setenv("LOCALAPPDATA",str(tmp_path))
    first=launch.stored_key_path("tunnel_"+"0"*32)
    second=launch.stored_key_path("tunnel_"+"1"*32)
    assert first!=second and first.parent==second.parent==tmp_path/"FLStudioPluginPro"
    with pytest.raises(ValueError):
        launch.stored_key_path("../other")


def test_invalid_credential_never_replaces_existing(monkeypatch,tmp_path):
    path=tmp_path/"existing.dpapi"
    path.write_bytes(b"opaque")
    with pytest.raises(ValueError):
        launch.store_runtime_key(path,"invalid",replace=True)
    assert path.read_bytes()==b"opaque"


@pytest.mark.skipif(os.name != "nt", reason="Windows current-user DPAPI")
def test_dpapi_record_cannot_be_reassigned_to_another_tunnel(tmp_path):
    import uuid
    first=tmp_path/("tunnel_"+"0"*32+".dpapi")
    second=tmp_path/("tunnel_"+"1"*32+".dpapi")
    launch.store_runtime_key(first,"sk-"+uuid.uuid4().hex)
    second.write_bytes(first.read_bytes())
    with pytest.raises(OSError,match="credential protection"):
        launch.load_runtime_key(second)


@pytest.mark.skipif(os.name != "nt", reason="Windows current-user DPAPI")
def test_authenticated_launch_reuses_enrollment(monkeypatch,tmp_path):
    import uuid
    key="sk-"+uuid.uuid4().hex
    credential=tmp_path/"credential.dpapi"
    calls=[]
    prompts=[]
    def prompt():
        prompts.append(True)
        return key
    def run(args,*,env,check):
        assert env[launch._KEY_ENV]==key and check
        assert key not in args
        calls.append(args[1])
    monkeypatch.setattr(launch,"read_runtime_key",prompt)
    monkeypatch.setattr(launch.subprocess,"run",run)
    monkeypatch.setattr(launch.subprocess,"Popen",lambda args,env: FakeRuntime(calls,args,env,key))
    monkeypatch.setattr(launch,"await_runtime_ready",lambda *a: calls.append("ready"))
    env={}
    launch.run_authenticated("client",tmp_path,env,credential)
    launch.run_authenticated("client",tmp_path,env,credential)
    assert prompts==[True]
    assert calls==["doctor","run","ready","doctor","run","ready"]
    assert launch._KEY_ENV not in env
    assert key.encode() not in credential.read_bytes()


@pytest.mark.skipif(os.name != "nt", reason="Windows current-user DPAPI")
def test_failed_doctor_preserves_original_credential(monkeypatch,tmp_path):
    import subprocess
    import uuid
    path=tmp_path/"credential.dpapi"
    launch.store_runtime_key(path,"sk-"+uuid.uuid4().hex)
    original=path.read_bytes()
    monkeypatch.setattr(launch,"read_runtime_key",lambda:"sk-"+uuid.uuid4().hex)
    def run(args,**kwargs):
        assert args[1]=="doctor"
        raise subprocess.CalledProcessError(1,args)
    monkeypatch.setattr(launch.subprocess,"run",run)
    env={}
    with pytest.raises(subprocess.CalledProcessError):
        launch.run_authenticated("client",tmp_path,env,path,replace_key=True)
    assert path.read_bytes()==original
    assert launch._KEY_ENV not in env


@pytest.mark.parametrize("pair", ["126.0004,127", "126,127.0004", "126.0000000000000001,127", "126,inf", "9.999,127", "126,523"])
def test_pair_rejects_unsupported_precision(pair):
    with pytest.raises(ValueError):
        launch.remote_environment({}, "tempo", '{"controller":"123:test","project":0}', pair)


def test_explicit_custom_configuration(tmp_path):
    user_data = tmp_path / "FL user data é"
    bridge = tmp_path / "bridge é"
    user_data.mkdir()
    bridge.mkdir()
    env = launch.remote_environment({"FLMCP_BRIDGE_DIR":"ignored"}, "read", None, None,
                                    user_data_dir=user_data, bridge_dir=bridge, midi_port="Custom MIDI")
    assert env["FLMCP_USER_DATA_DIR"] == str(user_data)
    assert env["FLMCP_BRIDGE_DIR"] == str(bridge)
    assert env["FLMCP_MIDI_PORT"] == "Custom MIDI"
    assert launch.clean_environment(env, server=True) == env
    with pytest.raises(ValueError):
        launch.remote_environment({}, "read", None, None, bridge_dir=tmp_path / "missing")
    with pytest.raises(ValueError):
        launch.remote_environment({}, "read", None, None, midi_port=" ")


def test_failed_publication_removes_only_owned_temporary(monkeypatch, tmp_path):
    import errno
    path = tmp_path / "credential.dpapi"
    path.write_bytes(b"old-encrypted")
    unrelated = tmp_path / ".credential-other"
    unrelated.write_bytes(b"unrelated")
    monkeypatch.setattr(launch, "_dpapi", lambda *a, **kw: b"new-encrypted")
    def reject(*args):
        raise OSError(errno.EACCES, "synthetic publish failure")
    monkeypatch.setattr(launch.os, "replace", reject)
    with pytest.raises(OSError):
        launch.store_runtime_key(path, "sk-synthetic", replace=True)
    assert path.read_bytes() == b"old-encrypted"
    assert unrelated.read_bytes() == b"unrelated"
    assert set(tmp_path.iterdir()) == {path, unrelated}

class FakeRuntime:
    def __init__(self, calls, args, env, key):
        assert env[launch._KEY_ENV] == key and key not in args
        calls.append(args[1])
        self.returncode = None
        self.pid = 123
    def __enter__(self):
        return self
    def __exit__(self, *args):
        pass
    def wait(self, timeout=None):
        self.returncode = 0
        return 0
    def poll(self):
        return self.returncode
    def terminate(self):
        self.returncode = 1


@pytest.mark.parametrize("existing", [False, True])
@pytest.mark.parametrize("fault", ["spawn", "readiness", "cancel", None])
def test_credential_publish_only_after_authenticated_readiness(monkeypatch, tmp_path, existing, fault):
    path = tmp_path / "credential.dpapi"
    old = b"previous-protected"
    if existing:
        path.write_bytes(old)
    key = "sk-synthetic-replacement"
    calls = []
    monkeypatch.setattr(launch, "read_runtime_key", lambda: key)
    monkeypatch.setattr(launch, "load_runtime_key", lambda p: None)
    monkeypatch.setattr(launch, "_dpapi", lambda *a, **kw: b"replacement-protected")
    monkeypatch.setattr(launch.subprocess, "run", lambda *a, **kw: calls.append("doctor"))
    def spawn(args, env):
        if fault == "spawn":
            raise OSError("synthetic startup error")
        return FakeRuntime(calls, args, env, key)
    def readiness(*args):
        assert path.read_bytes() == old if existing else not path.exists()
        calls.append("ready")
        if fault == "readiness":
            raise TimeoutError("not authenticated")
        if fault == "cancel":
            raise KeyboardInterrupt
    monkeypatch.setattr(launch.subprocess, "Popen", spawn)
    monkeypatch.setattr(launch, "await_runtime_ready", readiness)
    env = {}
    if fault:
        with pytest.raises((OSError, TimeoutError, KeyboardInterrupt)):
            launch.run_authenticated("client", tmp_path, env, path, replace_key=existing)
        assert path.read_bytes() == old if existing else not path.exists()
    else:
        launch.run_authenticated("client", tmp_path, env, path, replace_key=existing)
        assert path.read_bytes() == b"replacement-protected"
    assert launch._KEY_ENV not in env


def test_readiness_probe_requires_poll_and_omits_key(monkeypatch, tmp_path):
    from types import SimpleNamespace
    key = "sk-synthetic"
    health = tmp_path / "health.url"
    health.write_text("http://127.0.0.1:1234")
    (tmp_path / "runtime.pid").write_text("123")
    process = FakeRuntime([], ["client","run"], {launch._KEY_ENV:key}, key)
    calls = []
    def probe(args, **kwargs):
        assert launch._KEY_ENV not in kwargs["env"]
        assert "--require-control-plane-poll" in args
        assert args[args.index("--pid")+1] == str(process.pid)
        calls.append(args)
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(launch.subprocess, "run", probe)
    launch.await_runtime_ready("client", tmp_path, process, {launch._KEY_ENV:key})
    assert len(calls) == 1

@pytest.mark.skipif(os.name != "nt", reason="Windows Job Object lifecycle")
def test_windows_lifecycle_duplicate_and_abrupt_owner_exit(tmp_path):
    import subprocess
    import time
    import uuid

    identity = "tunnel_" + uuid.uuid4().hex
    source = str(Path(launch.__file__).resolve().parents[1])
    child_lock = tmp_path / "child.lock"
    marker = tmp_path / "ready"
    base = sys._base_executable
    prefix = "import sys; sys.path.insert(0, sys.argv[1]); "
    claim = prefix + (
        "from fl_studio_mcp.tunnel_launch import claim_lifecycle; "
        "claim_lifecycle(sys.argv[2]); "
    )
    child = prefix + (
        "import time, msvcrt; from pathlib import Path; "
        "lock = open(sys.argv[2], 'a+b'); lock.seek(0); "
        "msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1); "
        "Path(sys.argv[3]).write_text('ready'); time.sleep(60)"
    )
    owner_code = claim + (
        "import subprocess; subprocess.run([sys.executable,'-c',sys.argv[3],"
        "sys.argv[1],sys.argv[4],sys.argv[5]],check=True)"
    )
    contender = [base, "-c", claim, source, identity]
    owner = subprocess.Popen([base, "-c", owner_code, source, identity, child,
                              str(child_lock), str(marker)])
    try:
        deadline = time.monotonic() + 20
        while not marker.exists() and owner.poll() is None and time.monotonic() < deadline:
            time.sleep(.05)
        assert marker.exists() and owner.poll() is None
        duplicate = subprocess.run(contender, capture_output=True, timeout=10)
        assert duplicate.returncode != 0 and b"already owned" in duplicate.stderr
        owner.terminate()  # Exact Popen handle for this disposable owner only.
        owner.wait(timeout=10)
        from fl_studio_mcp.bridge_client import _process_lock
        with _process_lock(child_lock, time.monotonic()+10):
            pass  # Descendant has released its lock without a PID-based kill.
        # A new owner must be possible after the kernel disposes of the job.
        subprocess.run(contender, check=True, timeout=10)
    finally:
        if owner.poll() is None:
            owner.terminate()
            owner.wait(timeout=10)

@pytest.mark.parametrize("url", ["http://192.0.2.1:1234", "https://127.0.0.1:1234", "http://127.0.0.1:65536"])
def test_readiness_refuses_unapproved_endpoint(monkeypatch, tmp_path, url):
    (tmp_path / "health.url").write_text(url)
    (tmp_path / "runtime.pid").write_text("123")
    process = FakeRuntime([], ["client", "run"], {launch._KEY_ENV:"sk-synthetic"}, "sk-synthetic")
    def unexpected_probe(*args, **kwargs):
        pytest.fail("unapproved readiness URL")
    monkeypatch.setattr(launch.subprocess, "run", unexpected_probe)
    with pytest.raises(RuntimeError, match="loopback"):
        launch.await_runtime_ready("client", tmp_path, process, {}, timeout=1)


def test_completed_retention_preserves_unknown_and_changed_profiles(tmp_path):
    completed = []
    for n in range(7):
        directory = tmp_path / f"run-clean{n}"
        directory.mkdir()
        (directory / "fl-studio-plugin-pro.yaml").write_text("nonsecret profile")
        launch.mark_completed(directory)
        marker = directory / launch.COMPLETED_MARKER
        os.utime(marker, (1000+n, 1000+n))
        completed.append(directory)
    active = tmp_path / "run-active"
    active.mkdir()
    (active / "runtime.pid").write_text("not a live pid")
    modified = tmp_path / "run-modified"
    modified.mkdir()
    config = modified / "fl-studio-plugin-pro.yaml"
    config.write_text("original")
    launch.mark_completed(modified)
    config.write_text("changed after completion")
    unrelated = tmp_path / "unrelated"
    unrelated.mkdir()
    launch.prune_completed_profiles(tmp_path)
    assert not completed[0].exists() and not completed[1].exists()
    assert all(p.exists() for p in completed[2:])
    assert active.exists() and modified.exists() and unrelated.exists()
    assert config.read_text() == "changed after completion"

@pytest.mark.parametrize("pair,expected", [("10,522","10.0,522.0"),("126.125,127.0000","126.125,127.0")])
def test_pair_accepts_exact_native_values(pair, expected):
    target = '{"controller":"123:test","project":0}'
    assert launch.remote_environment({}, "tempo", target, pair)["FLMCP_REMOTE_TEMPOS"] == expected


def test_remote_environment_never_carries_operator_binding():
    """Only record_operator_approval installs a binding; inherited markers are dropped."""
    foreign = {"FLMCP_REMOTE_OPERATOR_BOUND": "1",
               "FLMCP_REMOTE_OPERATOR_FINGERPRINT": '{"title":"forged"}'}
    env = launch.remote_environment(
        foreign, "tempo", '{"controller":"74056:1797673721623622900:485626984000000","project":0}', "126,127")
    assert "FLMCP_REMOTE_OPERATOR_BOUND" not in env
    assert "FLMCP_REMOTE_OPERATOR_FINGERPRINT" not in env
    assert "FLMCP_REMOTE_TARGET" in env


_METADATA = {"title": "t", "channel_count": 2, "pattern_count": 2, "mixer_tracks": 18,
             "ppq": 96, "tempo": 126.0, "selected_pattern": 1, "has_unsaved_changes": True}


def test_record_operator_approval_binds_flag_with_fingerprint():
    from fl_studio_mcp.remote_profile import project_state

    env = {}
    state = launch.record_operator_approval(env, _METADATA)
    assert env["FLMCP_REMOTE_OPERATOR_BOUND"] == "1"
    assert json.loads(env["FLMCP_REMOTE_OPERATOR_FINGERPRINT"]) == state
    # The fingerprint names and structures the project only.
    assert state == {"title": "t", "channel_count": 2, "pattern_count": 2,
                     "mixer_tracks": 18, "ppq": 96} == project_state(_METADATA)
    assert state == project_state({**_METADATA, "tempo": 127.0, "selected_pattern": 2,
                                   "has_unsaved_changes": False})


@pytest.mark.parametrize("metadata", [
    {},                                                    # unreadable
    {**_METADATA, "ppq": None},                            # incomplete
    {**_METADATA, "channel_count": -1},
    {**_METADATA, "title": None},
    "not-a-dict",
])
def test_record_operator_approval_refuses_incomplete_fingerprint(metadata):
    env = {}
    with pytest.raises(ValueError):
        launch.record_operator_approval(env, metadata)
    assert env == {}, "a refused approval must bind nothing"


def test_approve_operator_target_writes_attestation(tmp_path):
    ping = {"identity": {"controller": "74056:x:1", "project": 0}, "pid": 74056,
            "project_state": "ready"}
    state = {"title": "t", "channel_count": 2, "pattern_count": 2, "mixer_tracks": 18, "ppq": 96}
    launch.approve_operator_target(ping, tmp_path, state)
    record = json.loads((tmp_path / "operator-target-binding.json").read_text(encoding="utf-8"))
    assert record["binding"] == "operator-mediated" and record["identity"] == ping["identity"]
    assert record["pid"] == 74056 and "API 45" in record["limitation"]
    assert record["project_fingerprint"] == state
    assert "fingerprint" in record["limitation"]


def test_approved_http_environment_binds_like_the_launcher(monkeypatch):
    """`flmcp approve-remote-target` applies the launcher's checks and the same
    explicit operator decision, and emits only non-secret FLMCP_REMOTE_* values."""
    from fl_studio_mcp import __version__, bridge_client
    from fl_studio_mcp.protocol import PROTOCOL

    def install(verified=False, **overrides):
        ping = {"identity": {"controller": "74056:x:1", "project": 0}, "project_state": "ready",
                "protocol": PROTOCOL, "bridge_version": __version__,
                "project_binding_verified": verified, **overrides}
        monkeypatch.setattr(bridge_client.BridgeClient, "ping", lambda self: ping)
        monkeypatch.setattr(bridge_client.BridgeClient, "call", lambda self, action, **params: dict(_METADATA))

    install()
    with pytest.raises(SystemExit, match="operator-approve-target"):
        launch.approved_http_environment("read", None, operator_approve=False)
    env = launch.approved_http_environment("tempo", "126,127", operator_approve=True)
    assert env["FLMCP_REMOTE_PROFILE"] == "tempo" and env["FLMCP_REMOTE_TEMPOS"] == "126.0,127.0"
    assert json.loads(env["FLMCP_REMOTE_TARGET"]) == {"controller": "74056:x:1", "project": 0}
    assert env["FLMCP_REMOTE_OPERATOR_BOUND"] == "1"
    assert json.loads(env["FLMCP_REMOTE_OPERATOR_FINGERPRINT"]) == {
        "title": "t", "channel_count": 2, "pattern_count": 2, "mixer_tracks": 18, "ppq": 96}
    assert set(env) <= launch._REMOTE_ENV, "the printed environment must hold remote settings only"

    install(verified=True)  # a controller that proves the project needs no operator vouching
    env = launch.approved_http_environment("read", None, operator_approve=False)
    assert "FLMCP_REMOTE_OPERATOR_BOUND" not in env and "FLMCP_REMOTE_OPERATOR_FINGERPRINT" not in env

    for broken in ({"project_state": "busy"}, {"bridge_version": "0.0.0-other"}, {"protocol": 99},
                   {"identity": None}):
        install(**broken)
        with pytest.raises(SystemExit, match="not ready"):
            launch.approved_http_environment("read", None, operator_approve=True)


class _StubCaptureClient:
    """Bridge-client double for capture_consistent_approval: scripted pings and
    metadata reads."""

    def __init__(self, ping, metadata):
        self._ping, self._metadata = ping, metadata
        self.pings, self.calls = 0, 0

    def ping(self):
        self.pings += 1
        return self._ping[self.pings - 1] if self.pings <= len(self._ping) else self._ping[-1]

    def call(self, action, **params):
        self.calls += 1
        assert action == "project.metadata"
        return self._metadata[self.calls - 1] if self.calls <= len(self._metadata) else self._metadata[-1]


_PING = {"identity": {"controller": "74056:x:1", "project": 0}, "project_state": "ready"}


def test_capture_consistent_approval_refuses_project_drift():
    """A same-process project transition during capture pairs one generation's
    identity with another project's fingerprint (audit A08); the approval must
    refuse instead of recording the wrong project."""
    client = _StubCaptureClient([_PING], [dict(_METADATA), {**_METADATA, "title": "other"}])
    with pytest.raises(ValueError, match="changed during approval capture"):
        launch.capture_consistent_approval(client, _PING, {})
    assert client.calls == 2 and client.pings == 1


def test_capture_consistent_approval_refuses_identity_drift():
    """The capture's recheck ping must still report the approved identity; a
    bridge restart with a new generation in between refuses the approval."""
    recheck = {**_PING, "identity": {"controller": "different:x", "project": 0}}
    client = _StubCaptureClient([recheck], [dict(_METADATA), dict(_METADATA)])
    with pytest.raises(ValueError, match="identity changed during approval capture"):
        launch.capture_consistent_approval(client, _PING, {})


def test_capture_consistent_approval_binds_stable_state():
    env = {}
    state = launch.capture_consistent_approval(
        _StubCaptureClient([_PING], [dict(_METADATA), dict(_METADATA)]), _PING, env)
    assert env["FLMCP_REMOTE_OPERATOR_BOUND"] == "1"
    assert json.loads(env["FLMCP_REMOTE_OPERATOR_FINGERPRINT"]) == state
    assert state == {"title": "t", "channel_count": 2, "pattern_count": 2,
                     "mixer_tracks": 18, "ppq": 96}


def test_approved_http_environment_refuses_drifted_capture(monkeypatch):
    """End to end through `flmcp approve-remote-target`: capture-time drift is a
    refusal, not a silently recorded wrong fingerprint."""
    from fl_studio_mcp import __version__, bridge_client
    from fl_studio_mcp.protocol import PROTOCOL

    ping = {"identity": {"controller": "74056:x:1", "project": 0}, "project_state": "ready",
            "protocol": PROTOCOL, "bridge_version": __version__,
            "project_binding_verified": False}
    reads = {"n": 0}

    def fake_call(self, action, **params):
        reads["n"] += 1
        if reads["n"] >= 2:  # the second metadata read sees a different project
            return {**_METADATA, "title": "other", "channel_count": 3}
        return dict(_METADATA)

    monkeypatch.setattr(bridge_client.BridgeClient, "ping", lambda self: dict(ping))
    monkeypatch.setattr(bridge_client.BridgeClient, "call", fake_call)
    with pytest.raises(SystemExit, match="changed during approval capture"):
        launch.approved_http_environment("read", None, operator_approve=True)


@pytest.mark.skipif(os.name != "nt", reason="the launcher is Windows-qualified; main() parser.errors elsewhere")
def test_operator_approval_branch_keeps_tunnel_client_executable(monkeypatch, tmp_path):
    """Regression (audit): the approval branch must not rebind the launcher's
    verified tunnel-client path; run_authenticated still receives the .exe."""
    exe = tmp_path / "official-client.exe"
    exe.write_bytes(b"")
    root_appdata = tmp_path / "appdata"
    root_appdata.mkdir()  # main() expects an existing LOCALAPPDATA
    env_copy = dict(os.environ)
    env_copy["LOCALAPPDATA"] = str(root_appdata)
    target = '{"controller":"74056:1797673721623622900:485626984000000","project":0}'
    env_copy["FLMCP_REMOTE_TARGET"] = target
    from fl_studio_mcp import __version__, bridge_client
    from fl_studio_mcp.protocol import PROTOCOL

    ping = {"identity": json.loads(target), "project_state": "ready",
            "protocol": PROTOCOL, "bridge_version": __version__,
            "project_binding_verified": False}
    forwarded = {}
    monkeypatch.setattr(launch, "remote_environment", lambda *args, **kwargs: env_copy)
    monkeypatch.setattr(launch, "claim_lifecycle", lambda tunnel_id: None)
    monkeypatch.setattr(launch, "prune_completed_profiles", lambda *args, **kwargs: None)
    monkeypatch.setattr(launch.subprocess, "run", lambda *args, **kwargs: None)
    monkeypatch.setattr(bridge_client.BridgeClient, "ping", lambda self: dict(ping))
    monkeypatch.setattr(bridge_client.BridgeClient, "call",
                        lambda self, action, **params: dict(_METADATA))
    monkeypatch.setattr("fl_studio_mcp.midi_wake.wake_port_name", lambda names: "fLMCP")
    monkeypatch.setattr("fl_studio_mcp.midi_wake.midi_output_names", lambda: ["fLMCP"])
    monkeypatch.setattr(launch, "run_authenticated",
                        lambda client, *args, **kwargs: forwarded.update(client=client))
    monkeypatch.setattr(launch, "mark_completed", lambda directory: None)
    monkeypatch.setattr("sys.argv", ["tunnel_launch", "--client", str(exe),
                                     "--tunnel-id", "tunnel_" + "a" * 32,
                                     "--target", target, "--operator-approve-target"])
    launch.main()
    assert str(forwarded["client"]).casefold().endswith("official-client.exe"), forwarded


def test_cli_approve_remote_target_prints_environment(monkeypatch, capsys):
    from fl_studio_mcp import cli, tunnel_launch as launch_module

    seen = []
    monkeypatch.setattr(launch_module, "approved_http_environment",
                        lambda profile, tempos, *, operator_approve: seen.append((profile, tempos, operator_approve))
                        or {"FLMCP_REMOTE_PROFILE": profile})
    assert cli.main(["approve-remote-target", "--profile", "tempo", "--tempos", "126,127",
                     "--operator-approve-target"]) == 0
    assert seen == [("tempo", "126,127", True)]
    assert json.loads(capsys.readouterr().out.split("\n", 1)[1]) == {"FLMCP_REMOTE_PROFILE": "tempo"}
