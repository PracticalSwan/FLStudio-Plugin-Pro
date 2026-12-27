"""Automatic tunnel recovery: supervise_runtime restart, backoff, cap and
tenure-reset behavior plus the `flmcp stop` marker handshake with it.

supervise_runtime is exercised by direct parameter injection only: no real
subprocess, no network, no DPAPI (the one enrollment test monkeypatches
tunnel_launch._dpapi like test_batch03 does)."""
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from fl_studio_mcp import startup, tunnel_launch as launch
from fl_studio_mcp.startup import StartError

KEY = "sk-synthetic-recovery"
TUNNEL_ID = "tunnel_" + "a" * 32
STOP = "stop\n"


class _Clock:
    def __init__(self):
        self.now = 0.0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class FakeProcess:
    """Runtime double: per-attempt exit code and tenure on the fake clock;
    `live` refuses a plain wait() so only terminate/stop paths can finish it."""

    def __init__(self, clock, spec, pid):
        self._clock = clock
        self._exit = spec.get("exit", 0)
        self._tenure = spec.get("tenure", 0.0)
        self._live = spec.get("live", False)
        self._on_wait = spec.get("on_wait")
        self.pid = pid
        self.returncode = None
        self.terminated = False

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def poll(self):
        return self.returncode

    def terminate(self):
        self.terminated = True
        self.returncode = 1

    def wait(self, timeout=None):
        if self.terminated:
            return self.returncode
        hook, self._on_wait = self._on_wait, None
        if hook is not None:
            hook()
        assert not self._live, "live runtime reached a plain wait() without termination"
        self._clock.now += self._tenure
        self.returncode = self._exit
        return self.returncode


def run_supervisor(directory, specs, *, ready=None, enroll=False, key=KEY, env=None,
                   loader=None, calls=None, sleeps=None):
    """Drive supervise_runtime with direct injection. `calls`/`sleeps` are the
    caller's lists when given, mutated in place, so assertions survive an
    expected exception."""
    directory = Path(directory)
    clock = _Clock()
    calls = [] if calls is None else calls
    sleeps = [] if sleeps is None else sleeps
    env = {} if env is None else env
    processes = []
    pending = iter(specs)

    def spawn():
        try:
            spec = next(pending)
        except StopIteration:
            pytest.fail("supervisor spawned more attempts than scripted")
        calls.append("spawn")
        process = FakeProcess(clock, spec, pid=200 + len(calls))
        processes.append(process)
        return process

    def readiness(client, run_directory, process, runtime_env):
        calls.append("ready")
        if ready is not None:
            ready(directory, process)

    def do_sleep(seconds):
        sleeps.append(seconds)
        clock.sleep(seconds)

    launch.supervise_runtime("client", directory, env, key, directory / "credential.dpapi",
                             enroll=enroll, ready=readiness, popen=spawn, sleep=do_sleep,
                             mono=clock.monotonic, loader=loader or (lambda credential: key))
    return SimpleNamespace(calls=calls, sleeps=sleeps, env=env, processes=processes)


def test_clean_exit_returns_without_recovery(tmp_path):
    run = run_supervisor(tmp_path, [{"exit": 0}])
    assert run.calls == ["spawn", "ready"]
    assert run.sleeps == [] and launch._KEY_ENV not in run.env
    assert not (tmp_path / "recovery.jsonl").exists()


def test_single_crash_recovers_once_with_notice(tmp_path, capsys):
    run = run_supervisor(tmp_path, [{"exit": 1}, {"exit": 0}])
    assert run.calls.count("spawn") == 2
    assert run.sleeps == [launch._BACKOFF_START_SECONDS]
    assert launch._KEY_ENV not in run.env
    lines = (tmp_path / "recovery.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    record = json.loads(lines[0])
    assert record["exit_code"] == 1 and record["restart"] == 1
    assert "recovering" in capsys.readouterr().out


def test_crash_loop_gives_up_after_cap(tmp_path):
    env = {}
    calls = []
    with pytest.raises(SystemExit, match="giving up"):
        run_supervisor(tmp_path, [{"exit": 1}] * (launch._RESTART_CAP + 2), env=env, calls=calls)
    assert calls.count("spawn") == launch._RESTART_CAP + 1
    assert launch._KEY_ENV not in env


def test_long_tenure_resets_crash_budget(tmp_path):
    # 2 fast failures + 1 full-tenure failure (clears the budget) leaves only 1
    # counted exit, so the cap now needs _RESTART_CAP + 3 spawns, not cap + 1.
    tenured = {"exit": 1, "tenure": launch._TENURE_RESET_SECONDS}
    reset_calls, fast_calls = [], []
    with pytest.raises(SystemExit, match="giving up"):
        run_supervisor(tmp_path, [{"exit": 1}, {"exit": 1}, tenured]
                       + [{"exit": 1}] * (launch._RESTART_CAP + 2), calls=reset_calls)
    with pytest.raises(SystemExit, match="giving up"):
        run_supervisor(tmp_path, [{"exit": 1}] * (launch._RESTART_CAP + 2), calls=fast_calls)
    assert reset_calls.count("spawn") == launch._RESTART_CAP + 3
    assert fast_calls.count("spawn") == launch._RESTART_CAP + 1


def test_stop_marker_before_failed_attempt_stands_down(tmp_path):
    # Round-3 seams: the pre-spawn marker check now stands down before the
    # first spawn, so a marker present at loop entry means no attempt at all.
    (tmp_path / launch.STOP_MARKER).write_text(STOP, encoding="ascii")
    run = run_supervisor(tmp_path, [{"exit": 1}])
    assert run.calls == [] and run.sleeps == [] and not run.processes
    assert not (tmp_path / "recovery.jsonl").exists()


def test_stop_marker_during_run_terminates_live_runtime(tmp_path):
    def appear(directory, process):
        (Path(directory) / launch.STOP_MARKER).write_text(STOP, encoding="ascii")

    run = run_supervisor(tmp_path, [{"live": True}], ready=appear)
    assert run.calls == ["spawn", "ready"]
    assert run.processes[0].terminated
    assert run.sleeps == []
    assert not (tmp_path / "recovery.jsonl").exists()


def test_first_attempt_readiness_failure_propagates(tmp_path):
    def boom(directory, process):
        raise TimeoutError("not authenticated")

    with pytest.raises(TimeoutError):
        run_supervisor(tmp_path, [{}], ready=boom)
    assert not (tmp_path / "recovery.jsonl").exists()


def test_later_readiness_failure_recovers_with_marker_code(tmp_path):
    readiness_attempts = {"n": 0}

    def boom_on_second(directory, process):
        readiness_attempts["n"] += 1
        if readiness_attempts["n"] == 2:
            raise TimeoutError("not authenticated")

    run = run_supervisor(tmp_path, [{"exit": 1}, {"exit": 1}, {"exit": 0}],
                         ready=boom_on_second)
    assert run.calls.count("spawn") == 3
    assert run.sleeps == [launch._BACKOFF_START_SECONDS, launch._BACKOFF_START_SECONDS * 2]
    assert launch._KEY_ENV not in run.env
    lines = (tmp_path / "recovery.jsonl").read_text(encoding="utf-8").splitlines()
    assert [json.loads(line)["exit_code"] for line in lines] == [1, -1]


def test_loader_failure_on_restart_propagates(tmp_path):
    loads = {"n": 0}

    def flaky(credential):
        loads["n"] += 1
        if loads["n"] > 1:
            raise ValueError("stored credential unreadable")
        return KEY

    calls = []
    with pytest.raises(ValueError, match="unreadable"):
        run_supervisor(tmp_path, [{"exit": 1}, {}], loader=flaky, calls=calls)
    assert calls == ["spawn", "ready"]  # the reload happens before the second spawn
    assert loads["n"] == 2
    lines = (tmp_path / "recovery.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1  # the first failure was recorded, the loader death was not


def test_backoff_doubles_then_caps(tmp_path):
    # Three plain failures only reach 2/4/8s; the 60s cap needs a tenured
    # attempt to reset the budget without touching the growing delay.
    calls, sleeps = [], []
    specs = [{"exit": 1}] * 3 + [{"exit": 1, "tenure": launch._TENURE_RESET_SECONDS}] \
        + [{"exit": 1}] * 5
    with pytest.raises(SystemExit, match="giving up"):
        run_supervisor(tmp_path, specs, calls=calls, sleeps=sleeps)
    expected = [min(launch._BACKOFF_START_SECONDS * 2 ** i, launch._BACKOFF_MAX_SECONDS)
                for i in range(len(sleeps))]
    assert sleeps == expected
    assert sleeps[0] == launch._BACKOFF_START_SECONDS
    assert sleeps[-1] == launch._BACKOFF_MAX_SECONDS  # the cap was actually reached


@pytest.mark.skipif(os.name != "nt", reason="Windows current-user DPAPI")
def test_enrollment_stores_credential_once_then_recovers(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(launch, "_dpapi", lambda *a, **kw: b"protected-bytes")
    loads = []

    def loader(credential):
        loads.append(credential)
        return KEY

    env = {}
    run = run_supervisor(tmp_path, [{"exit": 1}, {"exit": 0}], enroll=True, env=env,
                         loader=loader)
    credential = tmp_path / "credential.dpapi"
    assert run.calls.count("spawn") == 2
    assert loads == [credential]  # enrollment used the key directly; the restart reloaded
    assert credential.read_bytes() == b"protected-bytes"
    assert launch._KEY_ENV not in env
    assert "credential stored" in capsys.readouterr().out


def _stop_setup(monkeypatch, tmp_path):
    """`flmcp stop` harness: fake Windows process queries, a taskkill recorder
    and one ordered calls list covering marker writes, queries and kills."""
    root = tmp_path / TUNNEL_ID
    root.mkdir()
    monkeypatch.setattr(startup, "_RUNS", tmp_path)
    calls = []
    state = {"killed": False}

    def image_name(pid):
        calls.append(("image", pid))
        return None if state["killed"] else "tunnel-client.exe"

    def open_error(pid):
        calls.append(("open_error", pid))
        return 0

    def fake_run(argv, check=False, **kwargs):
        assert argv[0] == "taskkill"
        state["killed"] = True
        calls.append(("taskkill", argv[2], argv[3] if len(argv) > 3 else ""))

    monkeypatch.setattr(startup, "_process_image_name", image_name)
    monkeypatch.setattr(startup, "_open_process_error", open_error)
    monkeypatch.setattr(startup.subprocess, "run", fake_run)
    return root, calls


def test_stop_marks_unmarked_run_dirs_before_first_taskkill(tmp_path, monkeypatch):
    root, calls = _stop_setup(monkeypatch, tmp_path)
    live = root / "run-live"
    live.mkdir()
    (live / "runtime.pid").write_text("4116", encoding="ascii")
    done = root / "run-done"
    done.mkdir()
    (done / "runtime.pid").write_text("4117", encoding="ascii")
    (done / launch.COMPLETED_MARKER).write_text("{}", encoding="utf-8")
    (root / "run-bare").mkdir()
    (root / "run-notdir").write_text("a file, not a run directory", encoding="ascii")
    os.utime(live / "runtime.pid", (200, 200))  # run-live holds the newest locator
    os.utime(done / "runtime.pid", (100, 100))
    real_write = Path.write_text

    def noting_write(self, data, *args, **kwargs):
        calls.append(("mark", self.parent.name))
        return real_write(self, data, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", noting_write)
    assert startup.stop({"tunnel_id": TUNNEL_ID}) == 0
    marks = [entry[1] for entry in calls if entry[0] == "mark"]
    assert set(marks) == {"run-live", "run-bare"}  # completed and non-directory entries skipped
    first_kill = next(i for i, entry in enumerate(calls) if entry[0] == "taskkill")
    assert all(i < first_kill for i, entry in enumerate(calls) if entry[0] == "mark")
    assert (live / startup.STOP_MARKER).is_file()
    assert not (done / startup.STOP_MARKER).exists()
    assert not (root / "run-notdir" / startup.STOP_MARKER).exists()
    assert [entry for entry in calls if entry[0] == "taskkill"] == [("taskkill", "4116", "")]


def test_stop_marker_write_failure_refuses_without_taskkill(tmp_path, monkeypatch):
    root, calls = _stop_setup(monkeypatch, tmp_path)
    run = root / "run-x"
    run.mkdir()
    (run / "runtime.pid").write_text("4116", encoding="ascii")

    def refusing_write(self, data, *args, **kwargs):
        raise OSError("synthetic unwritable stop marker")

    monkeypatch.setattr(Path, "write_text", refusing_write)
    with pytest.raises(StartError, match="Could not mark"):
        startup.stop({"tunnel_id": TUNNEL_ID})
    assert not any(entry[0] == "taskkill" for entry in calls)
    assert not (run / startup.STOP_MARKER).exists()


def test_stop_stale_locator_reports_marker_without_killing(tmp_path, monkeypatch, capsys):
    root, calls = _stop_setup(monkeypatch, tmp_path)
    run = root / "run-x"
    run.mkdir()
    (run / "runtime.pid").write_text("4000000", encoding="ascii")

    def dead_image(pid):
        calls.append(("image", pid))
        return None

    monkeypatch.setattr(startup, "_process_image_name", dead_image)
    assert startup.stop({"tunnel_id": TUNNEL_ID}) == 0
    assert "stop marker" in capsys.readouterr().out
    assert (run / startup.STOP_MARKER).is_file()
    assert not any(entry[0] == "taskkill" for entry in calls)


def test_stop_requested_is_false_for_missing_paths(tmp_path):
    assert launch.stop_requested(tmp_path / "absent-run") is False
    assert launch.stop_requested(tmp_path) is False


def test_pre_present_marker_prevents_first_spawn(tmp_path):
    # Round-3 seams: a stop that landed during the backoff sleep used to spawn
    # one extra runtime generation before the post-readiness marker check saw
    # the marker. The supervisor now checks before every spawn.
    marker = tmp_path / "stop-requested"
    marker.write_text("0\n", encoding="ascii")
    calls = []
    run_supervisor(tmp_path, specs=[], calls=calls)
    assert calls == []


@pytest.mark.skipif(os.name != "nt", reason="the dedicated launcher is Windows-only")
def test_claim_conflict_reports_running_tunnel(monkeypatch, tmp_path):
    exe = tmp_path / "tunnel-client.exe"
    exe.write_bytes(b"")
    monkeypatch.setattr(launch, "claim_lifecycle",
                        lambda tid: (_ for _ in ()).throw(RuntimeError("Dedicated tunnel lifecycle is already owned")))
    argv = ["flmcp-tunnel-launch", "--client", str(exe), "--tunnel-id", "tunnel_" + "a" * 32]
    monkeypatch.setattr("sys.argv", argv)
    with pytest.raises(SystemExit, match="already running"):
        launch.main()


def test_mark_completed_covers_binding_record(tmp_path):
    # Round-3 seams: target-bound runs wrote operator-target-binding.json,
    # which mark_completed refused - so clean-run retention never applied on
    # the primary `flmcp start` path. The binding record is now a run file.
    directory = tmp_path / "run-x"
    directory.mkdir()
    (directory / (launch._PROFILE + ".yaml")).write_text("p", encoding="utf-8")
    (directory / "health.url").write_text("http://127.0.0.1:1", encoding="ascii")
    (directory / "runtime.pid").write_text("1", encoding="ascii")
    (directory / "operator-target-binding.json").write_text("{}", encoding="utf-8")
    launch.mark_completed(directory)
    assert (directory / launch.COMPLETED_MARKER).is_file()
    assert launch.completed_profile(directory) is not None


def test_stop_no_runtime_retires_marked_runs(tmp_path, monkeypatch, capsys):
    """b18 audit: stop markers in run dirs that will never be completed used to
    accumulate forever, leaving doctor/panel reporting dead markers next to a
    live runtime. The no-runtime and stale-locator branches now mark the
    stop-marked runs completed (pruning then bounds them)."""
    root, calls = _stop_setup(monkeypatch, tmp_path)
    markable = root / "run-markable"
    markable.mkdir()  # only run files inside once the marker is written
    foreign = root / "run-foreign"
    foreign.mkdir()
    (foreign / "operator-notes.txt").write_text("user data", encoding="utf-8")
    assert startup.stop({"tunnel_id": TUNNEL_ID}) == 0
    assert "No running runtime found" in capsys.readouterr().out
    assert (markable / launch.COMPLETED_MARKER).is_file()
    # Foreign content is never marked: pruning deliberately skips it.
    assert not (foreign / launch.COMPLETED_MARKER).exists()
    assert (foreign / startup.STOP_MARKER).is_file()
    assert not any(entry[0] == "taskkill" for entry in calls)


def test_stop_stale_locator_also_retires_marked_runs(tmp_path, monkeypatch, capsys):
    root, _calls = _stop_setup(monkeypatch, tmp_path)
    run = root / "run-x"
    run.mkdir()
    (run / "runtime.pid").write_text("4000000", encoding="ascii")
    monkeypatch.setattr(startup, "_process_image_name", lambda _pid: None)
    assert startup.stop({"tunnel_id": TUNNEL_ID}) == 0
    assert "stop marker" in capsys.readouterr().out
    assert (run / launch.COMPLETED_MARKER).is_file()
