"""Offline tests for `fl_studio_mcp.panel_data.collect` (docs/PANEL_CONTRACT.md).

FL is treated as CLOSED throughout: the bridge is stubbed to raise like the
real RPCError path, the tunnel run directories are isolated into tmp_path and
`flmcp start` is never invoked. No test touches a live FL instance or the
real %LOCALAPPDATA% state; every provider dependency is monkeypatched on its
defining module (the tests/test_cli.py convention).
"""
from __future__ import annotations

import importlib.metadata
import importlib.util
import json
import os

import pytest

from fl_studio_mcp import __version__ as PACKAGE_VERSION
from fl_studio_mcp import bridge_client, cli, fl_render, panel_data, protocol, startup

# tunnel_[a-z0-9]{32} — matches startup._TUNNEL_ID exactly
TUNNEL_ID = "tunnel_a1b2c3d4e5f60718293a4b5c6d7e8f90"

# The design's fixed status vocabulary (Batch 11) and styles.css classes.
STATUS_WORDS = {
    "Verified", "Connected", "Configured", "Disconnected", "Unavailable",
    "Unknown", "Checking", "Qualified", "Limited", "Unsupported",
    "In progress", "Failed", "Unresolved", "Not detected",
    # activity-row result words (design filter options):
    "ok", "failed", "unknown", "abandoned",
}
STATUS_CLASSES = {"ok", "warn", "err", "muted"}

CONTRACT_KEYS = {
    "overview": {
        "header_status", "header_status_class",
        "fl_status", "fl_status_class", "fl_edition", "fl_pid", "fl_api",
        "bridge_status", "bridge_status_class", "bridge_protocol",
        "bridge_version", "bridge_compat", "bridge_compat_class",
        "tunnel_status", "tunnel_status_class",
        "tunnel_id", "tunnel_run", "tunnel_pid", "tunnel_recovery_note",
        "project_status", "project_status_class", "project_title",
        "project_channels", "project_patterns", "project_mixer",
        "operation_status", "operation_status_class", "operation_name",
        "operation_request_id", "operation_receipt_note", "refreshed_at",
    },
    "connections": {
        "header_status", "header_status_class",
        "stdio_clients", "tunnel_status", "tunnel_status_class",
        "tunnel_state_note", "tunnel_id", "tunnel_profile", "credential_state",
        "credential_state_class",
        "supervisor_note", "recovery_log_path", "can_start", "can_stop",
        "config_profile", "config_client", "config_tunnel_id", "config_tempos",
        "config_midi_port", "profile_full_disabled", "profile_read_disabled",
        "profile_tempo_disabled",
    },
    "capabilities": {"header_status", "header_status_class",
                     "capability_rows", "family_options", "q"},
    "activity": {"header_status", "header_status_class",
                 "activity_rows", "unresolved", "result_options", "q"},
    "settings": {
        "header_status", "header_status_class",
        "paths", "midi_rows", "audio_deps", "startup_prefs",
        "diagnostics_status", "version", "doctor_report_path",
        "credential_state", "credential_state_class",
        "wake_port_name", "wake_port_state", "wake_port_class",
        "config_profile", "config_client", "config_tunnel_id", "config_tempos",
        "config_midi_port", "profile_full_disabled", "profile_read_disabled",
        "profile_tempo_disabled",
    },
}

LIVE_PING = {
    "ok": True,
    "protocol": protocol.PROTOCOL,
    "bridge_version": PACKAGE_VERSION,
    "pid": 12884,
    "api_version": "45",
    "fl_version": "26.2.1 build 5875",
    "identity": {"controller": 2, "project": 5},
    "project_state": "ready",
}
LIVE_METADATA = {
    "title": "Neon Skyline (draft mix)",
    "channel_count": 14,
    "pattern_count": 9,
    "mixer_tracks": 32,
}


def make_bridge(*, ping=None, metadata=None, receipt=None, error=None,
                fail_receipt=False):
    """BridgeClient stand-in factory. `error` makes the RPCs raise the real
    RPCError (the closed-FL path). `recovery_status` stays a LOCAL read — with
    FL closed the receipt file is still readable, so it only fails when
    `fail_receipt` models a broken receipt store."""

    class _Bridge:
        def __init__(self, timeout=None, **kwargs):
            self.timeout = timeout

        def ping(self):
            if error is not None:
                raise bridge_client.RPCError("meta.ping", error)
            return dict(ping)

        def call(self, action, *args, **kwargs):
            if error is not None:
                raise bridge_client.RPCError(action, error)
            if metadata is None:
                raise bridge_client.RPCError(action, "no metadata in stub")
            return dict(metadata)

        def recovery_status(self):
            if fail_receipt:
                raise bridge_client.RPCError("meta.receipt", "receipt unreadable")
            return dict(receipt or {"status": "none"})

    return _Bridge


def boom(*args, **kwargs):
    raise OSError("simulated provider failure")


@pytest.fixture
def isolated(monkeypatch, tmp_path):
    """No real user state: config, run dirs and credential live in tmp_path;
    FL is closed; journal/midi env is neutral so assertions are deterministic."""
    monkeypatch.setattr(startup, "_CONFIG", tmp_path / "start-config.json")
    monkeypatch.setattr(startup, "_RUNS", tmp_path / "tunnel-runs")
    monkeypatch.setattr(fl_render, "fl_instance_count", lambda: 0)
    monkeypatch.delenv("FLMCP_JOURNAL_PERSIST", raising=False)
    monkeypatch.delenv("FLMCP_JOURNAL_PATH", raising=False)
    monkeypatch.delenv("FLMCP_MIDI_PORT", raising=False)
    monkeypatch.delenv("FLMCP_USER_DATA_DIR", raising=False)
    monkeypatch.delenv("FLMCP_BRIDGE_DIR", raising=False)
    return tmp_path


def closed_bridge(monkeypatch):
    monkeypatch.setattr(bridge_client, "BridgeClient",
                        make_bridge(error="bridge unavailable"))


def assert_truth_states(data: dict) -> None:
    """Every scalar *_status value is a design word; every class a design class."""
    for key, value in data.items():
        if isinstance(value, str) and key.endswith("_status_class"):
            assert value in STATUS_CLASSES, (key, value)
        elif isinstance(value, str) and key.endswith("_status") and key != "doctor_report_path":
            assert value in STATUS_WORDS, (key, value)


# ---------------------------------------------------------------------------
# Overview — FL closed truth states (the task's first requirement)
# ---------------------------------------------------------------------------

def test_overview_fl_closed_truth_states_and_exact_keys(isolated, monkeypatch):
    closed_bridge(monkeypatch)
    data = panel_data.collect("overview")  # must not raise

    assert set(data) == CONTRACT_KEYS["overview"] | {"sample_note"}
    assert_truth_states(data)
    assert data["fl_status"] == "Not detected"
    assert data["fl_status_class"] == "muted"
    assert data["bridge_status"] == "Disconnected"
    assert data["bridge_status_class"] == "muted"
    assert data["project_status"] == "Disconnected"
    assert data["tunnel_status"] == "Not detected"
    assert data["fl_edition"] == "Unknown"
    assert data["fl_pid"] == "Unknown"
    assert data["operation_status"] == "Not detected"
    assert data["refreshed_at"]  # real timestamp text, never empty


def test_header_chip_reflects_fl_detection_on_every_page(isolated, monkeypatch):
    """UX-lane regression: the header status chip was hardcoded 'Not detected'
    and contradicted a live page body; every page must now carry the collected
    FL-detection truth in header_status/header_status_class."""
    closed_bridge(monkeypatch)
    for page in ("overview", "connections", "capabilities", "activity", "settings"):
        data = panel_data.collect(page)
        assert data["header_status"] == "Not detected", page
        assert data["header_status_class"] == "muted", page
    # FL detected (no live bridge): the chip says Connected on every page
    monkeypatch.setattr(fl_render, "fl_instance_count", lambda: 1)
    for page in ("overview", "connections", "capabilities", "activity", "settings"):
        data = panel_data.collect(page)
        assert data["header_status"] == "Connected", page
        assert data["header_status_class"] == "ok", page


def test_overview_tunnel_run_shows_liveness_qualifier(isolated, monkeypatch, tmp_path):
    """UX-lane regression: a recorded run/pid without a live process presented
    as if current; the overview must qualify it '(not running)'."""
    monkeypatch.setattr(startup, "load_config",
                        lambda explicit, overrides: {"tunnel_id": TUNNEL_ID,
                                                     "profile": "full"})
    run = tmp_path / "tunnel-runs" / TUNNEL_ID / "run-deadbeef"
    run.mkdir(parents=True)
    (run / "runtime.pid").write_text("999999\n", encoding="ascii")
    monkeypatch.setattr(startup, "_process_image_name", lambda pid: None)
    closed_bridge(monkeypatch)
    data = panel_data.collect("overview")
    assert "(not running)" in data["tunnel_run"]


def test_overview_fl_running_bridge_down(isolated, monkeypatch):
    closed_bridge(monkeypatch)
    monkeypatch.setattr(fl_render, "fl_instance_count", lambda: 1)
    data = panel_data.collect("overview")
    assert data["fl_status"] == "Connected"  # the process IS detected
    assert data["bridge_status"] == "Disconnected"  # but the bridge is not answering
    assert data["project_status"] == "Disconnected"


def test_overview_bridge_connected_verified(isolated, monkeypatch):
    monkeypatch.setattr(bridge_client, "BridgeClient", make_bridge(
        ping=LIVE_PING, metadata=LIVE_METADATA))
    monkeypatch.setattr(fl_render, "fl_instance_count", lambda: 1)
    data = panel_data.collect("overview")
    assert data["fl_status"] == "Connected"
    assert data["fl_pid"] == "12884"
    assert data["fl_edition"] == "FL v26.2.1 build 5875"
    assert data["fl_api"] == "45"
    assert data["bridge_status"] == "Connected"
    assert data["bridge_protocol"] == str(protocol.PROTOCOL)
    assert data["bridge_version"] == PACKAGE_VERSION
    assert data["bridge_compat"] == "Verified"  # protocol + bridge_version match this panel
    assert data["project_title"] == "Neon Skyline (draft mix)"
    assert data["project_channels"] == 14
    assert data["project_patterns"] == 9
    assert data["project_mixer"] == 32
    # No operator binding recorded -> the design's awaiting-confirmation state.
    assert data["project_status"] == "Unknown"
    assert data["project_status_class"] == "warn"
    assert data["operation_status"] == "Not detected"


def test_overview_metadata_failure_is_unknown(isolated, monkeypatch):
    # ping answers but project.metadata fails: values collapse to Unknown, no raise.
    class _Partial:
        def __init__(self, timeout=None, **kwargs):
            pass

        def ping(self):
            return dict(LIVE_PING)

        def call(self, action, *args, **kwargs):
            raise bridge_client.RPCError(action, "metadata read failed")

        def recovery_status(self):
            return {"status": "none"}

    monkeypatch.setattr(bridge_client, "BridgeClient", _Partial)
    monkeypatch.setattr(fl_render, "fl_instance_count", lambda: 1)
    data = panel_data.collect("overview")
    assert data["bridge_status"] == "Connected"
    assert data["project_status"] == "Unknown"
    assert data["project_status_class"] == "warn"
    assert data["project_title"] == "Unknown"


# ---------------------------------------------------------------------------
# Connections — run-dir absence (flmcp start never called) + credential safety
# ---------------------------------------------------------------------------

def test_connections_run_dir_absent(isolated, monkeypatch):
    closed_bridge(monkeypatch)
    data = panel_data.collect("connections")  # must not raise
    assert set(data) == CONTRACT_KEYS["connections"] | {"sample_note"}
    assert_truth_states(data)
    assert data["tunnel_status"] == "Not detected"
    assert data["tunnel_status_class"] == "muted"
    assert "flmcp start" in data["tunnel_state_note"]
    assert data["can_stop"] == ""
    assert data["can_start"] == ("1" if os.name == "nt" else "")
    assert data["credential_state"] == "Not detected"
    assert data["tunnel_profile"] == "read"
    # stdio client rows are pre-rendered design-class HTML, one per known client
    assert isinstance(data["stdio_clients"], list) and data["stdio_clients"]
    assert data["stdio_clients"][0].startswith("<tr><td>ZCode</td>")
    for row in data["stdio_clients"]:
        assert '<span class="status muted"' in row


def test_connections_never_leaks_a_credential_value(isolated, monkeypatch, tmp_path):
    # A stored credential exists; the panel may only show the fixed string.
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(startup, "load_config",
                        lambda explicit, overrides: {"tunnel_id": TUNNEL_ID,
                                                     "profile": "tempo"})
    secret_file = tmp_path / "FLStudioPluginPro" / (TUNNEL_ID + ".dpapi")
    secret_file.parent.mkdir(parents=True)
    secret_file.write_bytes(b"sk-real-secret-value-never-displayed")
    closed_bridge(monkeypatch)

    data = panel_data.collect("connections")
    assert data["credential_state"] == panel_data.CREDENTIAL_TEXT
    assert data["tunnel_profile"] == "tempo"
    encoded = json.dumps(data, default=str)
    assert "sk-real-secret-value" not in encoded
    assert "Protected credential stored" in encoded


def test_connections_live_tunnel_note_never_advises_standing_down(isolated, monkeypatch,
                                                                  tmp_path):
    """Honesty regression: with a LIVE runtime the stop-marker note must not
    tell the operator to run `flmcp start` for a fresh run — that advice only
    makes sense while disconnected."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(startup, "load_config",
                        lambda explicit, overrides: {"tunnel_id": TUNNEL_ID,
                                                     "profile": "full"})
    run = tmp_path / "tunnel-runs" / TUNNEL_ID / "run-alive"
    run.mkdir(parents=True)
    (run / "runtime.pid").write_text("424242\n", encoding="ascii")
    (tmp_path / "tunnel-runs" / TUNNEL_ID / "run-old").mkdir(parents=True)
    (tmp_path / "tunnel-runs" / TUNNEL_ID / "run-old" / "stop-requested").write_text(
        "", encoding="ascii")
    monkeypatch.setattr(startup, "_process_image_name", lambda pid: "tunnel-client.exe")
    closed_bridge(monkeypatch)
    data = panel_data.collect("connections")
    assert data["tunnel_status"] == "Connected"
    assert "older run directories" in data["tunnel_state_note"]
    assert "stands down" not in data["tunnel_state_note"]


def test_settings_credential_state_is_collected_not_invented(isolated, monkeypatch, tmp_path):
    """Round-5 UI audit regression: the settings page hardcoded 'Protected
    credential stored' — it must render the same collected DPAPI-store truth
    as the connections page."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(startup, "load_config",
                        lambda explicit, overrides: {"tunnel_id": TUNNEL_ID,
                                                     "profile": "full"})
    closed_bridge(monkeypatch)
    none_stored = panel_data.collect("settings")
    assert none_stored["credential_state"] == "Not detected"
    assert none_stored["credential_state_class"] == "muted"

    secret_file = tmp_path / "FLStudioPluginPro" / (TUNNEL_ID + ".dpapi")
    secret_file.parent.mkdir(parents=True)
    secret_file.write_bytes(b"sk-real-secret-value-never-displayed")
    stored = panel_data.collect("settings")
    assert stored["credential_state"] == panel_data.CREDENTIAL_TEXT
    assert stored["credential_state_class"] == "ok"
    assert "sk-real-secret-value" not in json.dumps(stored, default=str)


def test_connections_live_runtime_and_recovery_tail(isolated, monkeypatch, tmp_path):
    monkeypatch.setattr(startup, "load_config",
                        lambda explicit, overrides: {"tunnel_id": TUNNEL_ID,
                                                     "profile": "read"})
    run = tmp_path / "tunnel-runs" / TUNNEL_ID / "run-abc12345"
    run.mkdir(parents=True)
    (run / "runtime.pid").write_text("4242\n", encoding="ascii")
    (run / "recovery.jsonl").write_text('{"event": "restart 1"}\n{"event": "restart 2"}\n',
                                        encoding="utf-8")
    monkeypatch.setattr(startup, "_process_image_name", lambda pid: "tunnel-client.exe")
    closed_bridge(monkeypatch)

    data = panel_data.collect("connections")
    assert data["tunnel_status"] == "Connected"
    assert data["tunnel_status_class"] == "ok"
    assert data["can_stop"] == "1"
    assert data["can_start"] == ""
    assert "run-abc12345" in data["supervisor_note"]
    assert data["recovery_log_path"] == str(run / "recovery.jsonl")

    overview = panel_data.collect("overview")
    assert overview["tunnel_status"] == "Connected"
    assert overview["tunnel_run"] == "run-abc12345"
    assert overview["tunnel_pid"] == "4242"
    assert overview["tunnel_recovery_note"] == str(run / "recovery.jsonl")


def test_connections_dead_runtime_pid(isolated, monkeypatch, tmp_path):
    monkeypatch.setattr(startup, "load_config",
                        lambda explicit, overrides: {"tunnel_id": TUNNEL_ID,
                                                     "profile": "read"})
    run = tmp_path / "tunnel-runs" / TUNNEL_ID / "run-deadbeef"
    run.mkdir(parents=True)
    (run / "runtime.pid").write_text("999999\n", encoding="ascii")
    # default _process_image_name: the pid is not a live process -> None
    monkeypatch.setattr(startup, "_process_image_name", lambda pid: None)
    closed_bridge(monkeypatch)
    data = panel_data.collect("connections")
    assert data["tunnel_status"] == "Disconnected"
    assert "not running" in data["tunnel_state_note"]


# ---------------------------------------------------------------------------
# Capabilities — the 13 recorded rows
# ---------------------------------------------------------------------------

def test_capabilities_thirteen_recorded_rows(isolated):
    data = panel_data.collect("capabilities")
    assert set(data) == CONTRACT_KEYS["capabilities"] | {"sample_note"}
    rows = data["capability_rows"]
    assert len(rows) == 13
    families = []
    qualifications = []
    for row in rows:
        assert row.startswith('<tr><td class="mono">')
        families.append(row.split("</td>", 1)[0].rsplit(">", 1)[-1])
        if "Qualified" in row:
            assert '<span class="status ok"' in row
            qualifications.append("Qualified")
        elif "Limited" in row:
            assert '<span class="status warn"' in row
            qualifications.append("Limited")
        elif "Unsupported" in row:
            assert '<span class="status err"' in row
            qualifications.append("Unsupported")
        else:
            pytest.fail(f"row without a recorded qualification: {row[:80]}")
    assert families == ["fl_patterns", "fl_patterns", "fl_mixer", "fl_piano_roll",
                        "fl_samples", "fl_audio", "fl_project", "fl_project",
                        "fl_plugins", "fl_channels", "fl_transport", "fl_playlist",
                        "fl_compose"]
    assert qualifications.count("Qualified") == 7
    assert qualifications.count("Limited") == 3
    assert qualifications.count("Unsupported") == 3


def test_capabilities_family_filter_narrows_rows(isolated):
    data = panel_data.collect("capabilities", {"family": "fl_mixer"})
    rows = data["capability_rows"]
    assert len(rows) == 1
    assert '<td class="mono">fl_mixer</td>' in rows[0]
    # the select marks the active family; every family appears once
    assert '<option value="fl_mixer" selected>fl_mixer</option>' in "".join(data["family_options"])
    assert '<option value="">All families</option>' in "".join(data["family_options"])
    assert data["q"] == ""


def test_capabilities_substring_filter(isolated):
    data = panel_data.collect("capabilities", {"q": "EQ read/write"})
    assert len(data["capability_rows"]) == 1
    assert "3-band EQ" in data["capability_rows"][0]
    # case-insensitive
    data2 = panel_data.collect("capabilities", {"q": "eq READ"})
    assert len(data2["capability_rows"]) == 1
    # combined filters compose
    none = panel_data.collect("capabilities", {"family": "fl_mixer", "q": "slayer"})
    assert len(none["capability_rows"]) == 1
    assert "No capabilities rows match" in none["capability_rows"][0]


def test_capabilities_unknown_family_shows_no_match_row(isolated):
    data = panel_data.collect("capabilities", {"family": "fl_nonexistent"})
    assert len(data["capability_rows"]) == 1
    assert 'colspan="6"' in data["capability_rows"][0]
    assert "No capabilities rows match" in data["capability_rows"][0]
    # an unknown family marks nothing selected — not even "All families"
    assert "selected" not in "".join(data["family_options"])


# ---------------------------------------------------------------------------
# Activity — receipt-based rows, unresolved receipts, persisted journal
# ---------------------------------------------------------------------------

PENDING_RECEIPT = {
    "status": "pending",
    "request_id": "4182",
    "action": "transport.setTempo",
    "batch_count": 1,
    "protocol": protocol.PROTOCOL,
    "identity": {"controller": 2, "project": 5},
}


def test_activity_receipt_rows_only_when_journal_in_memory(isolated, monkeypatch):
    monkeypatch.setattr(bridge_client, "BridgeClient",
                        make_bridge(error="bridge unavailable", receipt=PENDING_RECEIPT))
    data = panel_data.collect("activity")  # must not raise
    assert CONTRACT_KEYS["activity"] | {"sample_note", "note"} == set(data)
    assert "note" in data  # receipt-based rows only: the contract's note key
    rows_html = "".join(data["activity_rows"])
    assert "transport.setTempo" in rows_html
    assert "4182" in rows_html
    unresolved_html = "".join(data["unresolved"])
    assert "4182" in unresolved_html
    assert "flmcp recover --acknowledge-inspected 4182" in unresolved_html
    for row in data["unresolved"]:
        assert 'colspan="5"' in row


def test_activity_no_receipt(isolated, monkeypatch):
    closed_bridge(monkeypatch)
    data = panel_data.collect("activity")
    assert data["unresolved"] == []
    assert "note" in data  # journal is in memory -> note explains that
    assert "FLMCP_JOURNAL_PERSIST" in data["note"]


def test_activity_persisted_journal_rows(isolated, monkeypatch, tmp_path):
    from fl_studio_mcp.action_journal import ActionJournal

    journal_path = tmp_path / "journal.json"
    journal = ActionJournal(persist_path=str(journal_path))
    journal.record("fl_patterns_step", {"pattern": 2}, result={"ok": True})
    journal.record("mix_session", {}, ok=False, error="checkpoint restore failed")

    monkeypatch.setenv("FLMCP_JOURNAL_PERSIST", "1")
    monkeypatch.setenv("FLMCP_JOURNAL_PATH", str(journal_path))
    closed_bridge(monkeypatch)

    data = panel_data.collect("activity")
    assert CONTRACT_KEYS["activity"] | {"sample_note"} == set(data)  # readable: no note key
    rows_html = "".join(data["activity_rows"])
    assert "fl_patterns_step" in rows_html and "mix_session" in rows_html
    assert '<span class="status ok"' in rows_html
    assert '<span class="status err"' in rows_html
    # newest first, exactly like ActionJournal.history()
    assert rows_html.index("mix_session") < rows_html.index("fl_patterns_step")
    assert data["unresolved"] == []


def test_activity_result_and_substring_filters(isolated, monkeypatch, tmp_path):
    from fl_studio_mcp.action_journal import ActionJournal

    journal_path = tmp_path / "journal.json"
    journal = ActionJournal(persist_path=str(journal_path))
    journal.record("fl_patterns_step", {"pattern": 2}, result={"ok": True})
    journal.record("mix_session", {}, ok=False, error="checkpoint restore failed")
    journal.record("samples_search", {}, result={"ok": True})
    monkeypatch.setenv("FLMCP_JOURNAL_PERSIST", "1")
    monkeypatch.setenv("FLMCP_JOURNAL_PATH", str(journal_path))
    closed_bridge(monkeypatch)

    ok_only = panel_data.collect("activity", {"result": "ok"})
    rows_html = "".join(ok_only["activity_rows"])
    assert "fl_patterns_step" in rows_html and "samples_search" in rows_html
    assert "mix_session" not in rows_html
    # the select marks the active result; options come from the real word set
    joined = "".join(ok_only["result_options"])
    assert '<option value="ok" selected>ok</option>' in joined
    assert '<option value="">All results</option>' in joined
    assert 'value="failed"' in joined and 'value="abandoned"' in joined

    by_name = panel_data.collect("activity", {"q": "mix_session"})
    assert len(by_name["activity_rows"]) == 1
    assert "mix_session" in by_name["activity_rows"][0]

    no_match = panel_data.collect("activity", {"result": "ok", "q": "mix_session"})
    assert len(no_match["activity_rows"]) == 1
    assert 'colspan="5"' in no_match["activity_rows"][0]
    assert "No activity rows match" in no_match["activity_rows"][0]


def test_activity_unfiltered_empty_state_unchanged(isolated, monkeypatch):
    closed_bridge(monkeypatch)
    data = panel_data.collect("activity", {})
    assert len(data["activity_rows"]) == 1
    assert "no recorded operations" in data["activity_rows"][0]
    assert "No activity rows match" not in data["activity_rows"][0]


def test_activity_unresolved_filter_matches_display_word(isolated, monkeypatch):
    """Filter lane regression: the "Unresolved" option value is display-cased
    while the filter was compared one-sidedly casefolded — selecting it showed
    'No activity rows match' exactly when an operator-blocking receipt existed."""
    monkeypatch.setattr(bridge_client, "BridgeClient",
                        make_bridge(error="bridge unavailable", receipt=PENDING_RECEIPT))
    data = panel_data.collect("activity", {"result": "Unresolved"})
    rows_html = "".join(data["activity_rows"])
    assert "transport.setTempo" in rows_html  # the pending receipt row matches
    assert "No activity rows match" not in rows_html
    # lowercase URL form selects the same rows and marks the option selected
    data2 = panel_data.collect("activity", {"result": "unresolved"})
    assert "transport.setTempo" in "".join(data2["activity_rows"])
    assert '<option value="Unresolved" selected>Unresolved</option>' in "".join(data2["result_options"])


def test_fallback_supplies_filter_keys_when_providers_raise(isolated, monkeypatch):
    """Adversarial lane regression: the capabilities/activity _fallback dicts
    must satisfy the filter template keys too, or a provider crash renders an
    empty <select> and a wiped search box."""
    def _boom(query=None):
        raise RuntimeError("boom")

    monkeypatch.setattr(panel_data, "_capabilities", _boom)
    monkeypatch.setattr(panel_data, "_activity", _boom)
    caps = panel_data.collect("capabilities")
    assert caps["family_options"] and any("All families" in o for o in caps["family_options"])
    assert caps["q"] == ""
    act = panel_data.collect("activity")
    assert act["result_options"] and any("All results" in o for o in act["result_options"])
    assert act["q"] == ""


def test_connections_credential_chip_class_follows_store(isolated, monkeypatch, tmp_path):
    """Filter lane regression: the connections credential chip was hardcoded
    ok-green; "Not detected" must render muted, stored renders ok."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(startup, "load_config",
                        lambda explicit, overrides: {"tunnel_id": TUNNEL_ID,
                                                     "profile": "full"})
    closed_bridge(monkeypatch)
    absent = panel_data.collect("connections")
    assert absent["credential_state"] == "Not detected"
    assert absent["credential_state_class"] == "muted"
    secret_file = tmp_path / "FLStudioPluginPro" / (TUNNEL_ID + ".dpapi")
    secret_file.parent.mkdir(parents=True)
    secret_file.write_bytes(b"sk-not-displayed")
    stored = panel_data.collect("connections")
    assert stored["credential_state"] == panel_data.CREDENTIAL_TEXT
    assert stored["credential_state_class"] == "ok"


# ---------------------------------------------------------------------------
# Settings — paths, five audio deps with importlib truth, version
# ---------------------------------------------------------------------------

AUDIO_MODULES = ("numpy", "scipy", "soundfile", "sounddevice", "librosa")


def test_settings_lists_five_audio_deps(isolated):
    data = panel_data.collect("settings")
    assert set(data) == CONTRACT_KEYS["settings"] | {"sample_note"}
    rows = data["audio_deps"]
    assert len(rows) == 5
    for name in AUDIO_MODULES:
        row = next(r for r in rows if f">{name}<" in r)
        assert f'<span class="mono">{name}</span>' in row
        # each dep carries exactly one of the two truthful importlib states
        assert ("Verified" in row) != ("Unavailable" in row)
        if "Unavailable" in row:
            assert f"pip install {name}" in row
        else:
            assert "Installed ✓" in row
    assert data["version"] == PACKAGE_VERSION
    assert data["doctor_report_path"].endswith("doctor-report.json")
    assert isinstance(data["paths"], list) and len(data["paths"]) == 5
    labels = " ".join(data["paths"])
    for expected in ("FL Studio installation", "User data", "Bridge directory",
                     "Plugin database", "fLMCP managed dirs"):
        assert expected in labels


def test_settings_audio_deps_all_missing(isolated, monkeypatch):
    monkeypatch.setattr(importlib.util, "find_spec", lambda name: None)
    data = panel_data.collect("settings")
    html_rows = "".join(data["audio_deps"])
    assert html_rows.count("Unavailable") == 5
    assert "Verified" not in html_rows
    assert '<span class="status err"' in html_rows


def test_settings_audio_deps_all_installed(isolated, monkeypatch):
    monkeypatch.setattr(importlib.util, "find_spec", lambda name: object())
    monkeypatch.setattr(importlib.metadata, "version", lambda name: "1.2.3")
    data = panel_data.collect("settings")
    html_rows = "".join(data["audio_deps"])
    assert html_rows.count("Verified") == 5
    assert "Installed ✓ 1.2.3" in html_rows
    assert "Unavailable" not in html_rows
    assert '<span class="status ok"' in html_rows


def test_settings_paths_reflect_env_overrides(isolated, monkeypatch, tmp_path):
    bridge_dir = tmp_path / "bridge"
    bridge_dir.mkdir()
    monkeypatch.setenv("FLMCP_BRIDGE_DIR", str(bridge_dir))
    monkeypatch.setattr(fl_render, "fl_instance_count", lambda: 1)
    monkeypatch.setattr(cli, "fl_midi_inputs", lambda: [
        {"Port": "fLMCP", "ScriptFolder": "fLMCP Bridge", "Enabled": "1", "Type": "90"},
    ])
    import fl_studio_mcp.midi_wake as midi_wake
    monkeypatch.setattr(midi_wake, "midi_output_names", lambda: ["fLMCP"])
    data = panel_data.collect("settings")
    paths_html = " ".join(data["paths"])
    assert str(bridge_dir) in paths_html
    assert "Configured" in paths_html  # the existing bridge dir is Configured
    # doctor-equivalent diagnostics with FL running and the input enabled
    diagnostics_html = " ".join(data["diagnostics_status"])
    assert "Scripts installed" in diagnostics_html
    assert "Wake port" in diagnostics_html
    assert "FL input enabled" in diagnostics_html
    assert "Verified" in diagnostics_html  # enabled bridge input detected
    midi_html = " ".join(data["midi_rows"])
    assert "fLMCP" in midi_html and "Configured" in midi_html


# ---------------------------------------------------------------------------
# Contract edges — unknown page, never-raise guarantee, credential vocabulary
# ---------------------------------------------------------------------------

def test_unknown_page_raises_valueerror():
    with pytest.raises(ValueError, match="unknown page"):
        panel_data.collect("nope")
    with pytest.raises(ValueError, match="unknown page"):
        panel_data.collect("")


def test_collect_never_raises_with_every_provider_broken(isolated, monkeypatch):
    monkeypatch.setattr(bridge_client, "BridgeClient",
                        make_bridge(error="simulated down", fail_receipt=True))
    monkeypatch.setattr(fl_render, "fl_instance_count", boom)
    monkeypatch.setattr(startup, "load_config", boom)
    monkeypatch.setattr(startup, "_process_image_name", boom)
    monkeypatch.setattr(cli, "known_clients", boom)
    monkeypatch.setattr(cli, "fl_midi_inputs", boom)
    import fl_studio_mcp.midi_wake as midi_wake
    monkeypatch.setattr(midi_wake, "midi_output_names", boom)

    for page in ("overview", "connections", "capabilities", "activity", "settings"):
        data = panel_data.collect(page)  # none of these may raise
        assert isinstance(data, dict)
        assert_truth_states(data)
        assert data.get("sample_note")


def test_status_vocabulary_is_the_designs_fixed_words(isolated, monkeypatch):
    closed_bridge(monkeypatch)
    for page in ("overview", "connections"):
        data = panel_data.collect(page)
        assert_truth_states(data)
    # The only credential rendering allowed anywhere is the fixed string.
    everything = json.dumps({p: panel_data.collect(p) for p in
                             ("overview", "connections", "capabilities", "activity",
                              "settings")}, default=str)
    assert "Protected credential stored" in everything or "Not detected" in everything


def test_collect_supplies_every_template_key(isolated, monkeypatch):
    """Every {{key}} the runtime templates use must come from collect() —
    checked against the real panel_templates files (the panel.py renderer
    contract: missing keys would silently render as the empty string)."""
    from fl_studio_mcp import panel

    closed_bridge(monkeypatch)
    for page in ("overview", "connections", "capabilities", "activity", "settings"):
        template = (panel.TEMPLATES_DIR / f"{page}.html").read_text(encoding="utf-8")
        keys = set(panel._PLACEHOLDER.findall(template))
        data = panel_data.collect(page)
        missing = keys - set(data)
        assert not missing, (page, sorted(missing))


def test_not_applied_receipt_chip_is_resolved_muted():
    from fl_studio_mcp import panel_data

    label, tone = panel_data._receipt_chip({"status": "not_applied"})
    assert label == "Not applied" and tone == panel_data._MUTED


def test_not_applied_receipt_activity_row_is_resolved_and_muted():
    # The activity table rows (not just the overview chip) must present a
    # not_applied receipt as resolved evidence in the muted tone, with the
    # operation and request id still attributable.
    from fl_studio_mcp import panel_data

    entries = panel_data._receipt_entries({
        "status": "not_applied", "action": "pianoroll.callback", "request_id": "4182",
    })
    assert len(entries) == 1
    searchable, result, row = entries[0]
    assert result == "not applied"
    assert "not applied" in row
    assert '<span class="status muted"' in row
    assert "pianoroll.callback" in row and "4182" in row
    assert "pianoroll.callback" in searchable  # the filter's searchable text


# ---------------------------------------------------------------------------
# Audit round 2026-12-27: fallback coverage, OS seam, template count pin
# ---------------------------------------------------------------------------

def test_collect_under_broken_providers_still_supplies_every_template_key(isolated, monkeypatch):
    """Fail-to-pass for the _fallback dicts: with every provider broken, the
    offline page must still carry every template key (missing keys silently
    render blank, hiding truth the design promises)."""
    from fl_studio_mcp import panel

    monkeypatch.setattr(bridge_client, "BridgeClient",
                        make_bridge(error="simulated down", fail_receipt=True))
    monkeypatch.setattr(fl_render, "fl_instance_count", boom)
    monkeypatch.setattr(startup, "load_config", boom)
    monkeypatch.setattr(startup, "_process_image_name", boom)
    monkeypatch.setattr(cli, "known_clients", boom)
    monkeypatch.setattr(cli, "fl_midi_inputs", boom)
    import fl_studio_mcp.midi_wake as midi_wake
    monkeypatch.setattr(midi_wake, "midi_output_names", boom)
    closed_bridge(monkeypatch)

    for page in ("overview", "connections", "capabilities", "activity", "settings"):
        template = (panel.TEMPLATES_DIR / f"{page}.html").read_text(encoding="utf-8")
        keys = set(panel._PLACEHOLDER.findall(template))
        missing = keys - set(panel_data.collect(page))
        assert not missing, (page, sorted(missing))


def test_can_start_keys_on_the_os_not_the_test_host(isolated, monkeypatch):
    """The Start button's enabled state is decided by os.name at collect time;
    pin it on any host by patching the flag both ways."""
    closed_bridge(monkeypatch)
    monkeypatch.setattr(os, "name", "nt")
    assert panel_data.collect("connections")["can_start"] == "1"
    monkeypatch.setattr(os, "name", "posix")
    assert panel_data.collect("connections")["can_start"] == ""


def test_capabilities_template_states_the_live_flat_count(isolated, monkeypatch):
    """Fail-to-pass for the free-floating '26N flat actions' prose in the
    capabilities template: it must match the live registry (266 shipped stale
    once already)."""
    from anyio import run

    from fl_studio_mcp import panel
    from fl_studio_mcp.server import build_app

    monkeypatch.setenv("FLMCP_TOOLSETS", "all")
    total = len(run(build_app().list_tools))
    template = (panel.TEMPLATES_DIR / "capabilities.html").read_text(encoding="utf-8")
    import re as _re

    stated = {int(n) for n in _re.findall(r"(\d+) flat actions", template)}
    assert stated == {total}, (stated, total)
