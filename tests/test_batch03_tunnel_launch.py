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
            assert dict(os.environ)=={"FLMCP_REMOTE_PROFILE":"read"}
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
    env={}
    launch.run_authenticated("client",tmp_path,env,credential)
    launch.run_authenticated("client",tmp_path,env,credential)
    assert prompts==[True]
    assert calls==["doctor","run","doctor","run"]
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
