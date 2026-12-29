"""Tests for the loopback control-panel server (`flmcp panel`).

Everything runs against a real ephemeral 127.0.0.1 server with monkeypatched
panel_data / startup / doctor fakes — the real FL bridge is never touched.
"""
from __future__ import annotations

import json
import sys
import threading
import types
import urllib.error
import urllib.parse
import urllib.request

import pytest

from fl_studio_mcp import cli, panel, startup

STATE_VARIANTS = ("activity-empty", "connections-disconnected", "connections-error",
                  "overview-inprogress", "overview-loading", "settings-longpath")


# ---------------------------------------------------------------------------
# Fixtures and helpers
# ---------------------------------------------------------------------------

@pytest.fixture()
def fake_panel_data(monkeypatch):
    """Inject a fake fl_studio_mcp.panel_data module; tests set its collect."""
    module = types.ModuleType("fl_studio_mcp.panel_data")
    holder: dict = {"collect": lambda page, query=None: {}}
    module.collect = lambda page, query=None: holder["collect"](page, query)
    monkeypatch.setitem(sys.modules, "fl_studio_mcp.panel_data", module)
    # panel.py resolves `from . import panel_data` through the package
    # attribute, which a real import in the same process (e.g.
    # test_panel_data running first) pins to the real module — patch BOTH.
    import fl_studio_mcp

    monkeypatch.setattr(fl_studio_mcp, "panel_data", module, raising=False)
    return holder


@pytest.fixture()
def server():
    srv = panel.make_server(None)
    assert srv.server_address[0] == "127.0.0.1"
    assert srv.server_address[1] > 0  # ephemeral port, reported via server_address
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield srv
    srv.shutdown()
    srv.server_close()
    thread.join(timeout=5)
    assert not thread.is_alive()


def base_url(srv) -> str:
    return f"http://127.0.0.1:{srv.server_address[1]}"


def http_get(url: str, path: str) -> tuple[int, dict, str]:
    request = urllib.request.Request(url + path)
    return _send(request)


def http_post(url: str, path: str, fields: dict | None = None) -> tuple[int, dict, str]:
    data = urllib.parse.urlencode(fields or {}).encode("utf-8")
    request = urllib.request.Request(url + path, data=data, method="POST")
    return _send(request)


def _send(request: urllib.request.Request) -> tuple[int, dict, str]:
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, dict(response.headers), response.read().decode("utf-8")
    except urllib.error.HTTPError as error:
        return error.code, dict(error.headers), error.read().decode("utf-8")


# ---------------------------------------------------------------------------
# Bind posture
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("host", ["0.0.0.0", "::", "localhost", "192.168.1.5", ""])
def test_make_server_refuses_non_loopback_host(host):
    with pytest.raises(ValueError):
        panel.make_server(0, host=host)


def test_make_server_ephemeral_loopback():
    srv = panel.make_server(None)
    try:
        assert srv.server_address[0] == "127.0.0.1"
        assert 0 < srv.server_address[1] <= 65535
    finally:
        srv.server_close()


def test_make_server_rejects_bad_port():
    with pytest.raises(ValueError):
        panel.make_server(-1)
    with pytest.raises(ValueError):
        panel.make_server(70000)
    with pytest.raises(ValueError):
        panel.make_server(True)  # bool is not a port


# ---------------------------------------------------------------------------
# Page routes: rendering, escaping, fallbacks
# ---------------------------------------------------------------------------

def test_page_get_escapes_injected_values(fake_panel_data, server):
    def collect(page: str, query=None) -> dict:
        assert page == "overview"
        return {
            "project_title": "<script>alert(1)</script>",
            "fl_edition": '"><img src=x onerror=alert(2)>',
            "refreshed_at": "2026-12-23 10:00:00",
            "sample_note": "Design sample values",
        }

    fake_panel_data["collect"] = collect
    for path in ("/overview.html", "/"):
        status, headers, body = http_get(base_url(server), path)
        assert status == 200
        assert headers["Content-Type"].startswith("text/html")
        assert "&lt;script&gt;alert(1)&lt;/script&gt;" in body
        assert "&quot;&gt;&lt;img src=x onerror=alert(2)&gt;" in body
        assert "<script" not in body
        assert "<img" not in body
        assert "2026-12-23 10:00:00" in body  # honest values render unchanged


def test_list_values_pass_through_as_prerendered_rows(fake_panel_data, server):
    row = '<tr><td class="mono">Client</td><td><span class="status ok">Connected</span></td></tr>'
    fake_panel_data["collect"] = lambda page, query=None: {
        "stdio_clients": [row],
        "credential_state": "<script>not-a-credential</script>",
    }
    _, _, body = http_get(base_url(server), "/connections.html")
    assert row in body  # panel_data rows are trusted pre-rendered HTML
    assert "&lt;script&gt;not-a-credential&lt;/script&gt;" in body
    assert "<script>not-a-credential" not in body


def test_gating_values_map_to_disabled_attribute(fake_panel_data, server):
    fake_panel_data["collect"] = lambda page, query=None: {"can_start": "1", "can_stop": ""}
    _, _, body = http_get(base_url(server), "/connections.html")
    assert 'type="submit" disabled>Stop' in body
    assert 'type="submit" disabled>Start' not in body


def test_all_placeholders_replaced_even_without_panel_data(monkeypatch, server):
    # No fake panel_data at all: the module is absent, values render empty.
    monkeypatch.delitem(sys.modules, "fl_studio_mcp.panel_data", raising=False)
    status, _, body = http_get(base_url(server), "/overview.html")
    assert status == 200
    assert "{{" not in body


def test_unknown_page_404(server):
    for path in ("/missing.html", "/deep/nested", "/README.md",
                 "/variants/settings-longpath.html", "/favicon.ico"):
        status, _, _ = http_get(base_url(server), path)
        assert status == 404, path


def test_traversal_attempts_404(server):
    for path in ("/..%2f..%2fpyproject.toml", "/....//panel_templates/overview.html",
                 "/overview.html%00.png", "/%2e%2e%2f%2e%2e%2fwin.ini.html"):
        status, _, _ = http_get(base_url(server), path)
        assert status == 404, path


# ---------------------------------------------------------------------------
# GET query filters (round-5 UI audit: the toolbar controls were dead)
# ---------------------------------------------------------------------------

def test_get_query_reaches_collect(fake_panel_data, server):
    seen: dict = {}

    def collect(page: str, query=None) -> dict:
        seen["page"] = page
        seen["query"] = query
        return {"capability_rows": [], "sample_note": "Design sample values"}

    fake_panel_data["collect"] = collect
    status, _, _ = http_get(base_url(server),
                            "/capabilities.html?family=fl_mixer&q=tick%20match")
    assert status == 200
    assert seen["page"] == "capabilities"
    assert seen["query"] == {"family": "fl_mixer", "q": "tick match"}
    # a plain GET carries an empty (not None) query dict
    http_get(base_url(server), "/activity.html")
    assert seen["query"] == {}


def test_filter_values_render_into_the_toolbar(fake_panel_data, server):
    options = ['<option value="">All families</option>',
               '<option value="fl_mixer" selected>fl_mixer</option>']
    fake_panel_data["collect"] = lambda page, query=None: {
        "capability_rows": [], "family_options": options, "q": 'x"y',
        "sample_note": "Design sample values",
    }
    _, _, body = http_get(base_url(server), "/capabilities.html?family=fl_mixer&q=x%22y")
    assert '<option value="fl_mixer" selected>fl_mixer</option>' in body
    assert 'value="x&quot;y"' in body  # echoed filter value stays escaped
    assert "Apply filters" in body


def test_action_route_ignores_query_string(server):
    # a GET with a query must still hit the POST-only action fence
    status, headers, body = http_get(base_url(server), "/action/doctor?confirm=yes")
    assert status == 405
    assert headers.get("Allow") == "POST"


def test_no_dead_header_or_toolbar_buttons_in_real_templates(server):
    """Round-5 UI audit regression: every header Refresh control re-renders
    ITS OWN page (the committed contract) and Diagnostics opens capabilities;
    no data page ships a type="button" pose-as-interactive control (the
    settings Run doctor button is a real form submit)."""
    pages = ("overview", "connections", "capabilities", "activity", "settings")
    for page in pages:
        status, _, body = http_get(base_url(server), f"/{page}.html")
        assert status == 200, page
        assert '<button class="btn ghost" type="button">Refresh</button>' not in body, page
        assert '<button class="btn ghost" type="button">Diagnostics</button>' not in body, page
        assert f'href="{page}.html">Refresh</a>' in body, page
        assert 'href="capabilities.html">Diagnostics</a>' in body, page
    _, _, settings_body = http_get(base_url(server), "/settings.html")
    run_doctor = [line for line in settings_body.splitlines() if "Run doctor" in line]
    assert run_doctor and 'type="submit"' in run_doctor[0]


def test_missing_templates_fall_back_to_placeholder(fake_panel_data, server, monkeypatch,
                                                    tmp_path):
    monkeypatch.setattr(panel, "TEMPLATES_DIR", tmp_path)
    fake_panel_data["collect"] = lambda page, query=None: {"project_title": "unused"}
    status, _, body = http_get(base_url(server), "/overview.html")
    assert status == 200
    assert "overview.html" in body
    assert "panel_templates" in body


def test_collect_failure_is_contained(fake_panel_data, server):
    def broken(page: str, query=None) -> dict:
        raise RuntimeError("collector exploded")

    fake_panel_data["collect"] = broken
    status, _, body = http_get(base_url(server), "/activity.html")
    assert status == 500
    assert "collector exploded" in body
    assert "Traceback" not in body
    # The panel keeps serving afterwards.
    status, _, _ = http_get(base_url(server), "/styles.css")
    assert status == 200


def test_styles_css_served_from_templates(server):
    expected = (panel.TEMPLATES_DIR / "styles.css").read_bytes()
    status, headers, body = http_get(base_url(server), "/styles.css")
    assert status == 200
    assert headers["Content-Type"].startswith("text/css")
    assert body.encode("utf-8") == expected


def test_styles_css_falls_back_to_design_copy(monkeypatch, server, tmp_path):
    monkeypatch.setattr(panel, "TEMPLATES_DIR", tmp_path)
    status, headers, _ = http_get(base_url(server), "/styles.css")
    assert status == 200
    assert headers["Content-Type"].startswith("text/css")


# ---------------------------------------------------------------------------
# State-variant pages: verbatim
# ---------------------------------------------------------------------------

def test_variant_pages_served_verbatim(server):
    present = [name for name in STATE_VARIANTS
               if (panel.VARIANTS_DIR / f"{name}.html").is_file()]
    # The old `continue` made this test pass vacuously if variants vanished.
    assert len(present) == len(STATE_VARIANTS), (
        f"variant files missing: {sorted(set(STATE_VARIANTS) - set(present))}")
    for name in present:
        path = panel.VARIANTS_DIR / f"{name}.html"
        expected = path.read_bytes()
        status, _, body = http_get(base_url(server), f"/{name}.html")
        assert status == 200, name
        assert body.encode("utf-8") == expected, name


def test_variant_served_verbatim_from_any_file(monkeypatch, server, tmp_path):
    monkeypatch.setattr(panel, "VARIANTS_DIR", tmp_path)
    (tmp_path / "overview-loading.html").write_bytes(b"VERBATIM-SENTINEL <b>design</b>")
    status, _, body = http_get(base_url(server), "/overview-loading.html")
    assert status == 200
    assert body == "VERBATIM-SENTINEL <b>design</b>"  # no escaping, no substitution


def test_missing_variant_404(monkeypatch, server, tmp_path):
    monkeypatch.setattr(panel, "VARIANTS_DIR", tmp_path)
    status, _, _ = http_get(base_url(server), "/overview-loading.html")
    assert status == 404


# ---------------------------------------------------------------------------
# Actions
# ---------------------------------------------------------------------------

def test_action_get_is_405(server):
    for action in ("tunnel-start", "tunnel-stop", "doctor"):
        status, headers, _ = http_get(base_url(server), f"/action/{action}")
        assert status == 405, action
        assert "POST" in headers.get("Allow", ""), action


def test_action_post_without_confirm_is_409(server):
    for action in ("tunnel-start", "tunnel-stop", "doctor"):
        for fields in (None, {"confirm": "no"}, {"confirm": "YES"}):
            status, headers, body = http_post(base_url(server), f"/action/{action}", fields)
            assert status == 409, (action, fields)
            assert headers.get("X-Panel-Reason")
            assert "confirm=yes" in body


def test_unknown_action_404(server):
    status, _, _ = http_post(base_url(server), "/action/format-c", {"confirm": "yes"})
    assert status == 404


def test_post_to_page_is_405(server):
    status, headers, _ = http_post(base_url(server), "/overview.html", {"confirm": "yes"})
    assert status == 405
    assert "GET" in headers.get("Allow", "")


@pytest.fixture()
def windows(monkeypatch):
    monkeypatch.setattr(panel, "_windows", lambda: True)


def test_tunnel_stop_success_rerenders_page(windows, monkeypatch, server):
    calls: dict = {}

    def fake_stop(config):
        calls["config"] = config
        return 0

    monkeypatch.setattr(startup, "load_config",
                        lambda explicit, overrides, **kwargs: {"tunnel_id": "x"})
    monkeypatch.setattr(startup, "stop", fake_stop)
    status, headers, body = http_post(base_url(server), "/action/tunnel-stop",
                                      {"confirm": "yes"})
    assert status == 200
    assert calls["config"] == {"tunnel_id": "x"}
    assert "Tunnel stop completed" in headers.get("X-Panel-Reason", "")
    assert "state-note" in body  # truthful outcome rendered with design classes


def test_tunnel_stop_starterror_is_409(windows, monkeypatch, server):
    monkeypatch.setattr(startup, "load_config",
                        lambda explicit, overrides, **kwargs: {})
    monkeypatch.setattr(startup, "stop",
                        lambda config: (_ for _ in ()).throw(startup.StartError("no run dir")))
    status, headers, body = http_post(base_url(server), "/action/tunnel-stop",
                                      {"confirm": "yes"})
    assert status == 409
    assert "no run dir" in headers.get("X-Panel-Reason", "")
    assert "state-note" in body


@pytest.mark.parametrize("config,expected_reason", [
    ({}, "tunnel-client executable"),
    ({"client": "tunnel-client.exe"}, "tunnel identity"),
])
def test_tunnel_start_409_with_specific_reason(windows, monkeypatch, server,
                                               config, expected_reason):
    monkeypatch.setattr(startup, "load_config", lambda explicit, overrides: dict(config))
    status, headers, body = http_post(base_url(server), "/action/tunnel-start",
                                      {"confirm": "yes"})
    assert status == 409
    reason = headers.get("X-Panel-Reason", "")
    assert expected_reason in reason
    assert "flmcp start" in reason or "terminal" in reason
    assert "state-note" in body  # the page's truthful state accompanies the refusal


def test_tunnel_start_409_when_credential_missing(windows, monkeypatch, server, tmp_path):
    monkeypatch.setattr(startup, "load_config",
                        lambda explicit, overrides: {"client": "tunnel-client.exe",
                                                     "tunnel_id": "tunnel_" + "a" * 32})
    monkeypatch.setattr("fl_studio_mcp.tunnel_launch.stored_key_path",
                        lambda tunnel_id: tmp_path / "missing.dpapi")
    status, headers, _ = http_post(base_url(server), "/action/tunnel-start",
                                   {"confirm": "yes"})
    assert status == 409
    assert "credential" in headers.get("X-Panel-Reason", "")


def test_tunnel_start_spawns_detached_never_the_interactive_launch(windows, monkeypatch,
                                                                   server, tmp_path):
    """Operator decision 2026-12-27: with every precondition satisfied the
    panel spawns the supervisor DETACHED (its own process group, logged
    output) — never startup.launch, never an interactive child."""
    import subprocess

    if not hasattr(subprocess, "DETACHED_PROCESS"):
        # The windows fixture fakes os.name; the detached-spawn flags only
        # exist on Windows, which is the only qualified start/stop platform.
        pytest.skip("detached-spawn flags are Windows-only")

    config_path = tmp_path / "start-config.json"
    monkeypatch.setattr(startup, "_CONFIG", config_path)
    monkeypatch.setattr(startup, "load_config",
                        lambda explicit, overrides: {"client": "tunnel-client.exe",
                                                     "tunnel_id": "tunnel_" + "a" * 32,
                                                     "profile": "full"})
    credential = tmp_path / "stored.dpapi"
    credential.write_bytes(b"stub")
    monkeypatch.setattr("fl_studio_mcp.tunnel_launch.stored_key_path",
                        lambda tunnel_id: credential)

    def forbidden_launch(*args, **kwargs):
        raise AssertionError("panel must never spawn the interactive launch flow")

    def forbidden_live_bridge_state():
        raise AssertionError("panel must never drive the launch flow's bridge calls")

    captured = []
    real_popen = subprocess.Popen

    def fake_popen(command, **kwargs):
        # Capture EVERY Popen: the action's re-render legitimately probes the
        # OS afterwards (liveness counters shell out to tasklist on a
        # bridgeless host), so the spawn is pinned as the FIRST call instead
        # of the last — the exact-argv strictness is unchanged.
        captured.append((list(command), dict(kwargs)))
        return real_popen(["cmd", "/c", "exit", "0"],
                          creationflags=kwargs.get("creationflags"),
                          stdin=subprocess.DEVNULL,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    monkeypatch.setattr(subprocess, "Popen", fake_popen)
    monkeypatch.setattr(startup, "launch", forbidden_launch)
    monkeypatch.setattr(startup, "live_bridge_state", forbidden_live_bridge_state)
    status, _, _ = http_post(base_url(server), "/action/tunnel-start",
                             {"confirm": "yes"})
    assert status == 200
    import sys as _sys

    spawn_argv, spawn_kwargs = captured[0]
    assert spawn_argv == [_sys.executable, "-m", "fl_studio_mcp.cli",
                          "start", "--profile", "full"]
    assert spawn_kwargs["creationflags"] & subprocess.DETACHED_PROCESS
    assert spawn_kwargs["creationflags"] & subprocess.CREATE_NEW_PROCESS_GROUP
    assert "panel-start.log" in str(spawn_kwargs["stdout"])


def test_doctor_uses_the_cli_code_path(monkeypatch, server):
    seen: dict = {}

    def fake_doctor(namespace):
        seen["fix"] = namespace.fix
        seen["install_loopmidi"] = namespace.install_loopmidi
        return 0

    monkeypatch.setattr(cli, "cmd_doctor", fake_doctor)
    status, headers, body = http_post(base_url(server), "/action/doctor",
                                      {"confirm": "yes"})
    assert status == 200
    assert seen == {"fix": False, "install_loopmidi": False}  # read-only, never --fix
    assert "no problems found" in headers.get("X-Panel-Reason", "")
    assert "state-note" in body


def test_doctor_nonzero_exit_still_reports(monkeypatch, server):
    monkeypatch.setattr(cli, "cmd_doctor", lambda namespace: 1)
    status, headers, _ = http_post(base_url(server), "/action/doctor", {"confirm": "yes"})
    assert status == 200  # diagnostics ran; problems are reported, not a failed action
    assert "exit code 1" in headers.get("X-Panel-Reason", "")


def test_action_localized_reason_preserves_http_response(monkeypatch, server, fake_panel_data):
    from html import escape

    reason = "Café: ไม่พร้อม 中文 <details>\r\n" + "x" * 430
    calls = []

    def fake_action(form=None):
        calls.append(True)
        return False, reason

    monkeypatch.setitem(panel._ACTIONS, "doctor", fake_action)
    status, headers, body = http_post(base_url(server), "/action/doctor", {"confirm": "yes"})
    assert status == 409
    header = headers["X-Panel-Reason"]
    assert header.startswith("Café:")
    assert len(header) == 400
    assert "\r" not in header and "\n" not in header
    assert header.encode("latin-1")
    assert escape(reason, quote=True) in body
    assert calls == [True]
    status_again, _, _ = http_post(base_url(server), "/action/doctor", {"confirm": "no"})
    assert status_again == 409
    assert calls == [True]


def test_action_rerenders_referer_page(monkeypatch, server):
    monkeypatch.setattr(cli, "cmd_doctor", lambda namespace: 0)
    status, _, body = http_post(base_url(server), "/action/doctor", {"confirm": "yes"})
    status_again, _, _ = http_get(base_url(server), "/settings.html")
    assert status == 200 and status_again == 200
    assert "<!DOCTYPE html>" in body


# ---------------------------------------------------------------------------
# Loopback fence (Host / Origin)
# ---------------------------------------------------------------------------

def test_panel_refuses_foreign_host(server):
    request = urllib.request.Request(base_url(server) + "/overview.html",
                                     headers={"Host": "rebound.example"})
    status, _, body = _send(request)
    assert status == 421
    assert "loopback" in body


def test_panel_refuses_cross_site_post(server, fake_panel_data):
    url = base_url(server)
    data = urllib.parse.urlencode({"confirm": "yes"}).encode("utf-8")
    request = urllib.request.Request(url + "/action/doctor", data=data, method="POST",
                                     headers={"Origin": "http://rebound.example"})
    status, _, body = _send(request)
    assert status == 403
    assert "Cross-site" in body


def test_panel_accepts_matching_origin(monkeypatch, server):
    monkeypatch.setattr(cli, "cmd_doctor", lambda namespace: 0)
    port = server.server_address[1]
    data = urllib.parse.urlencode({"confirm": "yes"}).encode("utf-8")
    request = urllib.request.Request(f"http://127.0.0.1:{port}/action/doctor",
                                     data=data, method="POST",
                                     headers={"Origin": f"http://127.0.0.1:{port}"})
    status, _, body = _send(request)
    assert status == 200
    assert "<!DOCTYPE html>" in body


# ---------------------------------------------------------------------------
# CLI wiring
# ---------------------------------------------------------------------------

@pytest.fixture()
def panel_main_spy(monkeypatch):
    calls: dict = {}

    def fake_main(*, port=None, open_browser=True):
        calls["port"] = port
        calls["open_browser"] = open_browser
        return 0

    monkeypatch.setattr("fl_studio_mcp.panel.main", fake_main)
    return calls


def test_cli_panel_subcommand_parses(panel_main_spy):
    assert cli.main(["panel", "--port", "8123", "--no-browser"]) == 0
    assert panel_main_spy == {"port": 8123, "open_browser": False}
    assert cli.main(["panel"]) == 0
    assert panel_main_spy == {"port": None, "open_browser": True}
    assert cli.main(["panel", "--no-browser"]) == 0
    assert panel_main_spy == {"port": None, "open_browser": False}


def test_cli_panel_rejects_out_of_range_port(panel_main_spy):
    with pytest.raises(SystemExit) as excinfo:
        cli.main(["panel", "--port", "-5"])
    assert excinfo.value.code == 2
    with pytest.raises(SystemExit) as excinfo:
        cli.main(["panel", "--port", "70000"])
    assert excinfo.value.code == 2
    assert panel_main_spy == {}  # never reached the panel module


def test_cli_panel_port_zero_is_ephemeral_choice(panel_main_spy):
    assert cli.main(["panel", "--port", "0"]) == 0
    assert panel_main_spy == {"port": 0, "open_browser": True}


# ---------------------------------------------------------------------------
# Settings/profile/tunnel-start management (operator decision 2026-12-27)
# ---------------------------------------------------------------------------

def _stored_config(monkeypatch, tmp_path):
    """Point the per-user startup config at a scratch file; returns its path."""
    config_path = tmp_path / "start-config.json"
    monkeypatch.setattr(startup, "_CONFIG", config_path)
    return config_path


def test_settings_action_persists_validated_config(monkeypatch, tmp_path, server):
    """Fail-to-pass for the GUI settings editor: before this action existed the
    route 404'd; now valid fields are validated with launcher rules and stored."""
    config_path = _stored_config(monkeypatch, tmp_path)
    client_exe = tmp_path / "tunnel-client.exe"
    client_exe.write_bytes(b"MZ")
    status, _, _ = http_post(base_url(server), "/action/settings", {
        "confirm": "yes", "profile": "full",
        "client": str(client_exe),
        "tunnel_id": "tunnel_" + "a" * 32,
        "tempos": "126,127", "midi_port": "fLMCP"})
    assert status == 200
    stored = json.loads(config_path.read_text(encoding="utf-8"))
    assert stored["profile"] == "full" and stored["tempos"] == "126,127"
    assert stored["midi_port"] == "fLMCP"
    assert stored["tunnel_id"] == "tunnel_" + "a" * 32


def test_settings_action_refuses_invalid_values(monkeypatch, tmp_path, server, fake_panel_data):
    _stored_config(monkeypatch, tmp_path)
    (tmp_path / "not-an-exe.txt").write_bytes(b"x")
    for fields, reason in (
            ({"profile": "everything"}, "full, read, tempo"),
            ({"tunnel_id": "not-a-tunnel-id"}, "tunnel_"),
            ({"tempos": "126"}, "tempo pair"),
            ({"midi_port": "x" * 300}, "printable"),
            ({"client": str(tmp_path)}, "must be an existing .exe file"),
            ({"client": str(tmp_path / "absent-client.exe")}, "Tunnel-client path refused"),
            ({"client": str(tmp_path / "not-an-exe.txt")}, "must be an existing .exe file")):
        status, _, body = http_post(base_url(server), "/action/settings",
                                    {"confirm": "yes", **fields})
        assert status == 409, fields
        assert reason in body or reason in str(body)


def test_settings_action_requires_confirmation(monkeypatch, tmp_path, server):
    _stored_config(monkeypatch, tmp_path)
    status, _, _ = http_post(base_url(server), "/action/settings",
                             {"profile": "full"})
    assert status == 409


def test_profile_action_stores_and_refuses_unknown(monkeypatch, tmp_path, server):
    config_path = _stored_config(monkeypatch, tmp_path)
    status, _, _ = http_post(base_url(server), "/action/profile",
                             {"confirm": "yes", "value": "read"})
    assert status == 200
    assert json.loads(config_path.read_text(encoding="utf-8"))["profile"] == "read"
    status_again, _, body = http_post(base_url(server), "/action/profile",
                                      {"confirm": "yes", "value": "everything"})
    assert status_again == 409 and "full, read, tempo" in body


def test_tunnel_start_prevalidates_then_spawns_detached(monkeypatch, tmp_path, server):
    """Pre-validation names the missing piece; with everything recorded the
    supervisor spawns detached (creationflags, log file, --profile full)."""
    import subprocess

    if not hasattr(subprocess, "DETACHED_PROCESS"):
        pytest.skip("detached-spawn flags are Windows-only")
    from fl_studio_mcp import tunnel_launch

    _stored_config(monkeypatch, tmp_path)
    # Missing client: the 409 names the exact missing step.
    status, _, body = http_post(base_url(server), "/action/tunnel-start",
                                {"confirm": "yes"})
    assert status == 409 and "tunnel-client executable" in body

    client_exe = tmp_path / "tunnel-client.exe"
    client_exe.write_bytes(b"MZ")
    credential = tmp_path / "tunnel_cred.dpapi"
    credential.write_bytes(b"blob")
    monkeypatch.setattr(tunnel_launch, "stored_key_path",
                        lambda tunnel_id: credential)
    # The Settings action stores the configuration the launch pre-validates.
    status, _, _ = http_post(base_url(server), "/action/settings", {
        "confirm": "yes", "profile": "full", "client": str(client_exe),
        "tunnel_id": "tunnel_" + "a" * 32})
    assert status == 200
    captured = []
    real_popen = subprocess.Popen

    def fake_popen(command, **kwargs):
        # Every Popen captured; the spawn is pinned as the FIRST call (the
        # re-render may probe the OS afterwards — see the detached test).
        captured.append((list(command), dict(kwargs)))
        return real_popen(["cmd", "/c", "exit", "0"],
                          creationflags=kwargs.get("creationflags"),
                          stdin=subprocess.DEVNULL,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    monkeypatch.setattr(subprocess, "Popen", fake_popen)
    status, _, _ = http_post(base_url(server), "/action/tunnel-start",
                             {"confirm": "yes"})
    assert status == 200
    # Exact argv pin: a stray extra flag (e.g. an accidental --approve-target
    # under the full profile) must fail here, not pass as a membership check.
    import sys as _sys

    spawn_argv, spawn_kwargs = captured[0]
    assert spawn_argv == [_sys.executable, "-m", "fl_studio_mcp.cli",
                          "start", "--profile", "full"]
    kw = spawn_kwargs
    assert kw["creationflags"] & subprocess.DETACHED_PROCESS
    assert kw["creationflags"] & subprocess.CREATE_NEW_PROCESS_GROUP
    assert kw["stdin"] is subprocess.DEVNULL
    assert kw["stderr"] is subprocess.STDOUT
    assert kw["close_fds"] is True
    assert "panel-start.log" in str(kw["stdout"])


# ---------------------------------------------------------------------------
# Audit round 2026-12-27: GUI repair, stop tolerance, pre-validation, plumbing
# ---------------------------------------------------------------------------

def test_tunnel_stop_works_when_config_is_not_launchable(windows, monkeypatch, server):
    """Fail-to-pass: stopping must not require the config to still be
    launchable. With profile=tempo-but-no-tempos (panel-creatable via the
    profile switcher) or a moved client .exe, load_config used to raise and a
    live tunnel became un-stoppable from the GUI and the CLI alike."""
    calls = {}

    def tolerant_load(explicit, overrides, *, launch=True):
        if launch:
            raise startup.StartError("Profile 'tempo' needs two approved BPM values")
        return {"tunnel_id": "x"}

    def fake_stop(config):
        calls["config"] = config
        return 0

    monkeypatch.setattr(startup, "load_config", tolerant_load)
    monkeypatch.setattr(startup, "stop", fake_stop)
    status, headers, _ = http_post(base_url(server), "/action/tunnel-stop",
                                   {"confirm": "yes"})
    assert status == 200
    assert calls["config"] == {"tunnel_id": "x"}
    assert "Tunnel stop completed" in headers.get("X-Panel-Reason", "")


def test_tunnel_start_refuses_tempo_profile_without_tempos(windows, monkeypatch,
                                                           server, tmp_path):
    """Fail-to-pass: pre-validation must name the missing tempo pair instead of
    answering 200 and letting the detached child die in panel-start.log."""
    from fl_studio_mcp import tunnel_launch

    _stored_config(monkeypatch, tmp_path)
    exe = tmp_path / "tunnel-client.exe"
    exe.write_bytes(b"MZ")
    credential = tmp_path / "stored.dpapi"
    credential.write_bytes(b"blob")
    monkeypatch.setattr(startup, "load_config",
                        lambda explicit, overrides, **kwargs: {
                            "client": str(exe), "tunnel_id": "tunnel_" + "a" * 32,
                            "profile": "tempo"})
    monkeypatch.setattr(tunnel_launch, "stored_key_path", lambda tunnel_id: credential)
    status, headers, _ = http_post(base_url(server), "/action/tunnel-start",
                                   {"confirm": "yes"})
    assert status == 409
    assert "BPM" in headers.get("X-Panel-Reason", "")


def test_tunnel_start_spawn_failure_is_reported(windows, monkeypatch, server, tmp_path):
    """The only tunnel-start outcome with no coverage: a refused Popen must be
    a 409 naming the failure, and the log file must already exist."""
    import subprocess

    if not hasattr(subprocess, "DETACHED_PROCESS"):
        pytest.skip("detached-spawn flags are Windows-only")
    from fl_studio_mcp import tunnel_launch

    _stored_config(monkeypatch, tmp_path)
    exe = tmp_path / "tunnel-client.exe"
    exe.write_bytes(b"MZ")
    credential = tmp_path / "stored.dpapi"
    credential.write_bytes(b"blob")
    monkeypatch.setattr(startup, "load_config",
                        lambda explicit, overrides, **kwargs: {
                            "client": str(exe), "tunnel_id": "tunnel_" + "a" * 32,
                            "profile": "full"})
    monkeypatch.setattr(tunnel_launch, "stored_key_path", lambda tunnel_id: credential)

    def refusing_popen(*args, **kwargs):
        raise OSError(13, "denied")

    monkeypatch.setattr(subprocess, "Popen", refusing_popen)
    status, headers, _ = http_post(base_url(server), "/action/tunnel-start",
                                   {"confirm": "yes"})
    assert status == 409
    assert "failed to spawn" in headers.get("X-Panel-Reason", "")
    assert (startup._CONFIG.parent / "panel-start.log").exists()


def test_settings_editor_repairs_a_launcher_refused_config(monkeypatch, tmp_path, server):
    """Fail-to-pass (audit HIGH): the GUI must be able to repair a config the
    launcher refuses. Storing tempo-without-tempos via the profile switcher
    used to dead-end the Settings editor, which called load_config first and
    inherited the refusal."""
    import json as _json

    config_path = _stored_config(monkeypatch, tmp_path)
    config_path.write_text(_json.dumps({"profile": "tempo"}), encoding="utf-8")
    status, _, body = http_post(base_url(server), "/action/settings",
                                {"confirm": "yes", "tempos": "126,127"})
    assert status == 200, body
    stored = _json.loads(config_path.read_text(encoding="utf-8"))
    assert stored == {"profile": "tempo", "tempos": "126,127"}


def test_settings_refuses_merged_tempo_without_tempos(monkeypatch, tmp_path, server):
    """Blank-means-keep must not let the editor save an unloadable combo: the
    merged result is validated with the launcher's rules before saving."""
    import json as _json

    config_path = _stored_config(monkeypatch, tmp_path)
    config_path.write_text(_json.dumps({"client": "kept.exe"}), encoding="utf-8")
    status, headers, _ = http_post(base_url(server), "/action/settings",
                                   {"confirm": "yes", "profile": "tempo"})
    assert status == 409
    assert "BPM" in headers.get("X-Panel-Reason", "")
    stored = _json.loads(config_path.read_text(encoding="utf-8"))
    assert stored == {"client": "kept.exe"}  # the refused combo was not stored


def test_settings_action_blank_fields_keep_stored_values(monkeypatch, tmp_path, server):
    import json as _json

    config_path = _stored_config(monkeypatch, tmp_path)
    exe = tmp_path / "tunnel-client.exe"
    exe.write_bytes(b"MZ")
    status, _, _ = http_post(base_url(server), "/action/settings",
                             {"confirm": "yes", "client": str(exe),
                              "tempos": "126,127"})
    assert status == 200
    status, _, _ = http_post(base_url(server), "/action/settings",
                             {"confirm": "yes", "midi_port": "fLMCP MIDI Out"})
    assert status == 200
    stored = _json.loads(config_path.read_text(encoding="utf-8"))
    assert stored["client"] == str(exe.resolve())
    assert stored["tempos"] == "126,127"
    assert stored["midi_port"] == "fLMCP MIDI Out"
    assert "profile" not in stored  # blank fields never invent values


def test_settings_action_with_no_fields_is_refused_and_stores_nothing(monkeypatch,
                                                                      tmp_path, server):
    config_path = _stored_config(monkeypatch, tmp_path)
    config_path.write_text("{}", encoding="utf-8")
    before = config_path.read_bytes()
    status, headers, _ = http_post(base_url(server), "/action/settings",
                                   {"confirm": "yes"})
    assert status == 409
    assert "No changes submitted" in headers.get("X-Panel-Reason", "")
    assert config_path.read_bytes() == before


@pytest.mark.parametrize("fields", [
    {"tunnel_id": "TUNNEL_" + "A" * 32},      # uppercase refused (case-sensitivity)
    {"midi_port": "f\x00LMCP"},               # control characters refused
    {"tempos": "126"},                        # not a pair
    {"client": "missing-dir/tunnel-client.exe"},  # non-usable path
])
def test_settings_refusals_are_atomic(monkeypatch, tmp_path, server, fields):
    """Every refusal must leave the stored config byte-identical: a
    save-before-validate regression would otherwise store garbage invisibly."""
    import json as _json

    config_path = _stored_config(monkeypatch, tmp_path)
    config_path.write_text(_json.dumps({"tunnel_id": "tunnel_" + "a" * 32}),
                           encoding="utf-8")
    before = config_path.read_bytes()
    status, _, _ = http_post(base_url(server), "/action/settings",
                             {"confirm": "yes", **fields})
    assert status == 409
    assert config_path.read_bytes() == before


def test_oversized_post_gets_413_and_keeps_the_connection_usable(server):
    """Fail-to-pass: the too-large path used to respond without reading the
    body, so an HTTP/1.1 close sent RST and the client never saw the 413.
    Bodies slightly over the cap are now drained, the 413 is delivered, and
    the connection stays usable."""
    import http.client

    port = server.server_address[1]
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    body = b"a=" + b"x" * 70000
    conn.request("POST", "/action/doctor", body=body,
                 headers={"Content-Type": "application/x-www-form-urlencoded",
                          "Host": f"127.0.0.1:{port}",
                          "Content-Length": str(len(body))})
    response = conn.getresponse()
    assert response.status == 413
    assert response.getheader("Connection") is None  # drained: keep-alive preserved
    response.read()
    conn.request("GET", "/overview.html", headers={"Host": f"127.0.0.1:{port}"})
    followup = conn.getresponse()
    assert followup.status == 200  # same connection, fully drained framing
    followup.read()
    conn.close()


def test_action_exception_is_contained(monkeypatch, server):
    """A handler bug becomes a bounded 409 and the panel keeps serving."""
    def boom(form):
        raise RuntimeError("simulated handler bug")

    monkeypatch.setitem(panel._ACTIONS, "doctor", boom)
    status, headers, _ = http_post(base_url(server), "/action/doctor",
                                   {"confirm": "yes"})
    assert status == 409
    assert "Action failed" in headers.get("X-Panel-Reason", "")
    followup, _, _ = http_get(base_url(server), "/overview.html")
    assert followup == 200


def test_template_form_fields_match_action_handlers():
    """Fail-to-pass for form-name drift: the tests hand-craft POST bodies, so
    renaming an input in a template used to break the real GUI silently."""
    import re as _re

    def input_names(page):
        html = (panel.TEMPLATES_DIR / page).read_text(encoding="utf-8")
        return set(_re.findall(r'<(?:input|select|textarea)[^>]*?name="([a-z_]+)"', html))

    assert input_names("settings.html") - {"confirm"} == {
        "profile", "client", "tunnel_id", "tempos", "midi_port"}
    assert input_names("connections.html") - {"confirm"} == {"value"}


def test_tunnel_start_rotates_an_oversized_start_log(windows, monkeypatch, server,
                                                     tmp_path):
    """b18 audit: panel-start.log was appended without any cap. Above 2 MiB the
    previous log moves to one `.log.1` generation before the spawn appends."""
    import subprocess

    if not hasattr(subprocess, "DETACHED_PROCESS"):
        pytest.skip("detached-spawn flags are Windows-only")

    config_path = tmp_path / "start-config.json"
    monkeypatch.setattr(startup, "_CONFIG", config_path)
    monkeypatch.setattr(startup, "load_config",
                        lambda explicit, overrides: {"client": "tunnel-client.exe",
                                                     "tunnel_id": "tunnel_" + "a" * 32,
                                                     "profile": "full"})
    credential = tmp_path / "stored.dpapi"
    credential.write_bytes(b"stub")
    monkeypatch.setattr("fl_studio_mcp.tunnel_launch.stored_key_path",
                        lambda tunnel_id: credential)
    log_path = tmp_path / "panel-start.log"
    log_path.write_bytes(b"x" * (2 * 1024 * 1024 + 4096))

    real_popen = subprocess.Popen

    def fake_popen(command, **kwargs):
        return real_popen(["cmd", "/c", "exit", "0"],
                          creationflags=kwargs.get("creationflags"),
                          stdin=subprocess.DEVNULL,
                          stdout=kwargs.get("stdout"), stderr=subprocess.STDOUT)

    monkeypatch.setattr(subprocess, "Popen", fake_popen)
    status, _, _ = http_post(base_url(server), "/action/tunnel-start",
                             {"confirm": "yes"})
    assert status == 200
    rotated = tmp_path / "panel-start.log.1"
    assert rotated.is_file() and rotated.stat().st_size > 2 * 1024 * 1024
    assert log_path.stat().st_size < 1024
