"""fl_command_line_projects: the launch-argument witness for project_save.

FL never publishes a command-line-opened project in its recent-files list, so
save resolution reads the FL process command line (observed live 2026-12-27:
HKCU kept only a stale prior-session entry while the b14 project was launched
via argv). The pure parser is pinned cross-platform; the OS reader is pinned
through a faked subprocess and never touches a live process."""

from __future__ import annotations

import sys

import pytest

from fl_studio_mcp import fl_windows


# --- pure parser -------------------------------------------------------------


def test_parser_quoted_exe_and_forward_slash_path_is_cross_platform():
    # Double-quoted program path (real Windows launches look like this) plus an
    # unquoted argument; forward slashes keep shlex's POSIX fallback identical.
    argv = fl_windows.flp_args_from_commandline(
        '"D:/Softwares/FL Studio 2026/FL64.exe"  C:/Temp/fresh_project.flp')
    assert argv == ["D:/Softwares/FL Studio 2026/FL64.exe", "C:/Temp/fresh_project.flp"]


def test_parser_windows_backslash_quoting_rules():
    if sys.platform != "win32":
        pytest.skip("CommandLineToArgvW quoting rules are Windows-only")
    argv = fl_windows.flp_args_from_commandline(
        '"D:\\Softwares\\FL Studio 2026\\FL64.exe"  C:\\Temp\\fresh_project.flp')
    assert argv == ["D:\\Softwares\\FL Studio 2026\\FL64.exe", "C:\\Temp\\fresh_project.flp"]


def test_parser_empty_and_blank_lines():
    assert fl_windows.flp_args_from_commandline("") == []
    assert fl_windows.flp_args_from_commandline("   ") == []
    assert fl_windows.flp_args_from_commandline(None) == []  # type: ignore[arg-type]


# --- process reader ----------------------------------------------------------


@pytest.mark.parametrize("bad_pid", [0, -1, "42", None, 1.5])
def test_reader_refuses_non_positive_or_non_integer_pids(bad_pid):
    assert fl_windows.fl_command_line_projects(bad_pid) == []  # type: ignore[arg-type]


def _fake_run(stdout: str, returncode: int = 0):
    class _Result:
        pass

    res = _Result()
    res.returncode = returncode
    res.stdout = stdout
    return lambda *args, **kwargs: res


def test_reader_windows_parses_quoted_command_line(monkeypatch, tmp_path):
    if sys.platform != "win32":
        pytest.skip("exercises the PowerShell + CommandLineToArgvW branch")
    proj = tmp_path / "fresh_project.flp"
    proj.write_bytes(b"flp")
    seen = {}

    def fake_run(cmd, **kwargs):
        seen["cmd"] = cmd
        return _fake_run(f'"D:\\Softwares\\FL Studio 2026\\FL64.exe"  {proj}')()

    monkeypatch.setattr(fl_windows.subprocess, "run", fake_run)
    assert fl_windows.fl_command_line_projects(4242) == [proj.resolve()]
    assert seen["cmd"][0] == "powershell"
    assert "ProcessId=4242" in seen["cmd"][-1]


def test_reader_filters_flags_non_flp_and_missing_files(monkeypatch, tmp_path):
    if sys.platform != "win32":
        pytest.skip("exercises the PowerShell + CommandLineToArgvW branch")
    proj = tmp_path / "fresh_project.flp"
    proj.write_bytes(b"flp")
    ghost = tmp_path / "ghost.flp"  # named but never created
    monkeypatch.setattr(fl_windows.subprocess, "run",
                        _fake_run(f"FL64.exe /nokbd -help {proj} {ghost} notes.txt"))
    assert fl_windows.fl_command_line_projects(1) == [proj.resolve()]


def test_reader_darwin_branch(monkeypatch, tmp_path):
    if sys.platform == "win32":
        pytest.skip("exercises the non-Windows reader branch")
    proj = tmp_path / "fresh_project.flp"
    proj.write_bytes(b"flp")
    monkeypatch.setattr(sys.modules["fl_studio_mcp.fl_windows"].sys, "platform", "darwin")
    monkeypatch.setattr(fl_windows.subprocess, "run",
                        _fake_run(f"/Applications/FL64 {proj}"))
    assert fl_windows.fl_command_line_projects(99) == [proj.resolve()]


def test_reader_subprocess_failures_return_empty(monkeypatch):
    def boom(*args, **kwargs):
        raise OSError("reader unavailable")

    if sys.platform == "win32":
        monkeypatch.setattr(fl_windows.subprocess, "run", boom)
    else:
        monkeypatch.setattr(sys.modules["fl_studio_mcp.fl_windows"].sys, "platform", "darwin")
        monkeypatch.setattr(fl_windows.subprocess, "run", boom)
    assert fl_windows.fl_command_line_projects(1) == []


def test_reader_nonzero_exit_and_empty_output_return_empty(monkeypatch):
    if sys.platform != "win32":
        pytest.skip("exercises the PowerShell branch's exit-code handling")
    monkeypatch.setattr(fl_windows.subprocess, "run", _fake_run("", returncode=1))
    assert fl_windows.fl_command_line_projects(1) == []
    monkeypatch.setattr(fl_windows.subprocess, "run", _fake_run(""))
    assert fl_windows.fl_command_line_projects(1) == []


def test_reader_dedupes_case_variant_duplicates(monkeypatch, tmp_path):
    if sys.platform != "win32":
        pytest.skip("exercises the PowerShell + CommandLineToArgvW branch")
    proj = tmp_path / "Fresh_Project.flp"
    proj.write_bytes(b"flp")
    monkeypatch.setattr(
        fl_windows.subprocess, "run",
        _fake_run(f"FL64.exe {proj} {str(proj).upper()} {str(proj).lower()}"))
    assert fl_windows.fl_command_line_projects(1) == [proj.resolve()]


def test_reader_accepts_only_rooted_flp_arguments(monkeypatch, tmp_path):
    """b18 audit: FL's argv launches carry absolute paths. A relative token
    would resolve against THIS process's working directory (wrong same-named
    file risk) and a flag-shaped token like -x.flp is never rooted."""
    if sys.platform != "win32":
        pytest.skip("exercises the PowerShell + CommandLineToArgvW branch")
    proj = tmp_path / "fresh_project.flp"
    proj.write_bytes(b"flp")
    (tmp_path / "relative.flp").write_bytes(b"flp")
    (tmp_path / "-x.flp").write_bytes(b"flp")
    monkeypatch.chdir(tmp_path)  # the relative tokens WOULD resolve here
    monkeypatch.setattr(fl_windows.subprocess, "run", _fake_run(
        f'FL64.exe "{proj}" -x.flp relative.flp'))
    assert fl_windows.fl_command_line_projects(1) == [proj.resolve()]
