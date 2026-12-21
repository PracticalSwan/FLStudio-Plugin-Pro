"""Offline tests for `flmcp start`/`flmcp stop` (src/fl_studio_mcp/startup.py).

The live launch path (the real tunnel-client, DPAPI credential, readiness
probe) is qualified on Windows only and is proven end to end against the real
bridge before operator use; these tests pin the pure decision logic: config
validation, binding discovery, the reuse-vs-explicit-consent decision, and the
stop path's ownership refusals.
"""
from __future__ import annotations

import json
import os

import pytest

from fl_studio_mcp import startup
from fl_studio_mcp.startup import StartError

IDENTITY = {"controller": "33324:1797825741656951000:637645031000000", "project": 0}
FINGERPRINT = {"title": "fixture", "channel_count": 1, "pattern_count": 2,
               "mixer_tracks": 18, "ppq": 96}


def make_binding(identity=IDENTITY, fingerprint=FINGERPRINT, kind="operator-mediated"):
    return {"binding": kind, "identity": identity, "pid": 33324,
            "project_state": "ready", "project_fingerprint": fingerprint,
            "timestamp": 1.0}


def live_state(identity=IDENTITY, fingerprint=FINGERPRINT):
    return {"ping": {"identity": identity}, "fingerprint": fingerprint}


class TestBindingIsCurrent:
    def test_reuse_only_when_identity_and_fingerprint_match(self):
        assert startup.binding_is_current(make_binding(), live_state()) is True

    def test_identity_rotation_forces_consent(self):
        new = {"controller": "999:1:2", "project": 0}
        assert startup.binding_is_current(make_binding(), live_state(identity=new)) is False

    def test_fingerprint_drift_forces_consent(self):
        drifted = dict(FINGERPRINT, pattern_count=3)
        assert startup.binding_is_current(make_binding(), live_state(fingerprint=drifted)) is False

    def test_no_binding_or_wrong_kind_forces_consent(self):
        assert startup.binding_is_current(None, live_state()) is False
        assert startup.binding_is_current(make_binding(kind="native"), live_state()) is False


class TestLoadConfig:
    def test_unknown_keys_are_refused(self, tmp_path):
        cfg = tmp_path / "start-config.json"
        cfg.write_text(json.dumps({"client": "x", "wat": 1}), encoding="utf-8")
        with pytest.raises(StartError, match="unknown keys"):
            startup.load_config(cfg, {})

    def test_missing_client_is_tolerated_for_stop(self, tmp_path, monkeypatch):
        # Only launch() needs the client executable; stop works from the run dir.
        monkeypatch.setattr(startup, "discover_tunnel_id", lambda: "tunnel_" + "a" * 32)
        config = startup.load_config(tmp_path / "absent.json", {})
        assert "client_path" not in config
        assert config["tunnel_id"] == "tunnel_" + "a" * 32

    def test_tempo_profile_requires_tempos(self, tmp_path):
        cfg = tmp_path / "start-config.json"
        cfg.write_text(json.dumps({"client": str(tmp_path / "tunnel-client.exe"),
                                   "profile": "tempo"}), encoding="utf-8")
        with pytest.raises(StartError, match="tempos"):
            startup.load_config(cfg, {})

    def test_overrides_fill_and_validate(self, tmp_path):
        exe = tmp_path / "tunnel-client.exe"
        exe.write_bytes(b"MZ")  # existence and suffix are what startup checks
        cfg = tmp_path / "start-config.json"
        config = startup.load_config(cfg, {"client": str(exe), "tunnel_id": "tunnel_" + "a" * 32,
                                           "profile": "tempo", "tempos": "126,127"})
        assert config["client_path"] == exe and config["tempos"] == "126,127"

    def test_bad_profile_refused(self, tmp_path):
        cfg = tmp_path / "start-config.json"
        cfg.write_text(json.dumps({"client": str(tmp_path / "tunnel-client.exe"),
                                   "profile": "turbo"}), encoding="utf-8")
        with pytest.raises(StartError, match="read or tempo"):
            startup.load_config(cfg, {})


class TestDiscovery:
    def test_newest_binding_wins(self, tmp_path, monkeypatch):
        root = tmp_path / "tunnel-runs"
        tid = "tunnel_" + "a" * 32
        old = root / tid / "run-old"
        new = root / tid / "run-new"
        other = root / ("tunnel_" + "b" * 32) / "run-x"
        for run, stamp in ((old, 100.0), (new, 200.0)):
            run.mkdir(parents=True)
            record = run / "operator-target-binding.json"
            record.write_text(json.dumps({"binding": "operator-mediated", "timestamp": stamp}),
                              encoding="utf-8")
            os.utime(record, (stamp, stamp))
        other.mkdir(parents=True)
        (other / "operator-target-binding.json").write_text(
            json.dumps({"binding": "operator-mediated", "timestamp": 50.0}), encoding="utf-8")
        os.utime(other / "operator-target-binding.json", (50.0, 50.0))
        monkeypatch.setattr(startup, "_RUNS", root)
        assert startup.discover_tunnel_id() == tid  # newest binding across tunnels wins
        assert startup.newest_binding(tid)["timestamp"] == 200.0
        assert startup.newest_binding("tunnel_" + "b" * 32)["timestamp"] == 50.0

    def test_garbage_and_missing_are_ignored(self, tmp_path, monkeypatch):
        root = tmp_path / "tunnel-runs"
        (root / "not-a-tunnel" / "run-x").mkdir(parents=True)
        monkeypatch.setattr(startup, "_RUNS", root)
        assert startup.discover_tunnel_id() is None
        assert startup.newest_binding("tunnel_" + "a" * 32) is None


class TestStop:
    def test_no_runtime_pid_is_a_clean_noop(self, tmp_path, monkeypatch):
        root = tmp_path / ("tunnel_" + "a" * 32)
        root.mkdir(parents=True)
        monkeypatch.setattr(startup, "_RUNS", root.parent)
        config = {"tunnel_id": root.name}
        assert startup.stop(config) == 0

    def test_invalid_pid_content_refuses(self, tmp_path, monkeypatch):
        run = tmp_path / ("tunnel_" + "a" * 32) / "run-x"
        run.mkdir(parents=True)
        (run / "runtime.pid").write_text("not-a-pid", encoding="ascii")
        monkeypatch.setattr(startup, "_RUNS", tmp_path)
        with pytest.raises(StartError, match="Invalid runtime pid"):
            startup.stop({"tunnel_id": "tunnel_" + "a" * 32})

    @pytest.mark.skipif(os.name != "nt", reason="Windows process query")
    def test_refuses_to_stop_a_non_tunnel_client_process(self, tmp_path, monkeypatch):
        run = tmp_path / ("tunnel_" + "a" * 32) / "run-x"
        run.mkdir(parents=True)
        (run / "runtime.pid").write_text(str(os.getpid()), encoding="ascii")
        monkeypatch.setattr(startup, "_RUNS", tmp_path)
        # This very pytest process is not tunnel-client.exe: the ownership check
        # must refuse before any termination is attempted.
        with pytest.raises(StartError, match="not the official tunnel client"):
            startup.stop({"tunnel_id": "tunnel_" + "a" * 32})

    @pytest.mark.skipif(os.name != "nt",
                        reason="stale-pid reporting queries the Windows process table")
    def test_stale_pid_reports_cleanly(self, tmp_path, monkeypatch):
        run = tmp_path / ("tunnel_" + "a" * 32) / "run-x"
        run.mkdir(parents=True)
        (run / "runtime.pid").write_text("4000000", encoding="ascii")
        monkeypatch.setattr(startup, "_RUNS", tmp_path)
        assert startup.stop({"tunnel_id": "tunnel_" + "a" * 32}) == 0


class TestMain:
    # main() gates on os.name == "nt" before any logic, so these two tests
    # exercise the Windows-only entry (LESSON: local Windows runs cannot see
    # what ubuntu CI sees — skipif instead of guarding the assertions).
    @pytest.mark.skipif(os.name != "nt", reason="flmcp start is Windows-only")
    def test_start_without_tunnel_refuses_with_exit_2(self, tmp_path, monkeypatch, capsys):
        monkeypatch.setattr(startup, "_RUNS", tmp_path / "absent")
        monkeypatch.setattr(startup, "_CONFIG", tmp_path / "absent.json")
        assert startup.main([]) == 2
        assert "tunnel-client" in capsys.readouterr().err

    @pytest.mark.skipif(os.name != "nt", reason="flmcp start is Windows-only")
    def test_drifted_binding_names_the_consent_command(self, tmp_path, monkeypatch, capsys):
        monkeypatch.setattr(startup, "_CONFIG", tmp_path / "absent.json")
        monkeypatch.setattr(startup, "discover_tunnel_id", lambda: "tunnel_" + "a" * 32)
        monkeypatch.setattr(startup, "newest_binding", lambda tid: make_binding())
        monkeypatch.setattr(startup, "live_bridge_state",
                            lambda: live_state(identity={"controller": "999:1:2", "project": 0}))
        exe = tmp_path / "tunnel-client.exe"
        exe.write_bytes(b"MZ")
        assert startup.main(["--client", str(exe), "--tunnel-id", "tunnel_" + "a" * 32]) == 2
        err = capsys.readouterr().err
        assert "--approve-target" in err and "999:1:2" in err
