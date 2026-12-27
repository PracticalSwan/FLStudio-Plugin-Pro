"""Stray FL tool-form dialogs must not wedge the session (b17 incident, 2026-12-27).

Live ChatGPT v3 session: the Piano Roll Tools-menu trigger's Enter landed on
"limiter / transposer" instead of ComposeWithLLM (a dropped/merged navigation
key). The tool form stayed open, FL refused every edit with "Operation unsafe
at current time", and the generic ui.openPianoRoll receipt went unresolvable —
blocking every later write, including transport stop, for a remote session
with no CLI recovery. Coverage here: workspace-form classification, trigger
stray-dialog detection/cleanup, device busy rejections before GUI state
changes, and fl_ping's reconcile hint. The client-side non-blocking "failed"
class for window-navigation actions is covered full-stack in test_protocol.py.
"""
from __future__ import annotations

from types import SimpleNamespace


from fl_studio_mcp import fl_windows

WM_CLOSE = 0x0010
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101


class FakeUser32:
    def __init__(self):
        self.posted = []

    def PostMessageW(self, hwnd, message, wparam, lparam):
        self.posted.append((hwnd, message))
        return True


def _windows_side_effect(fl_pid=33368, stray_after_activation=None, state=None):
    """Baseline windows, plus `stray_after_activation` until state['closed']."""
    baseline = [
        (1, "TFruityLoopsMainForm", "FL Studio", fl_pid),
        (2, "TEventEditForm", "Piano roll", fl_pid),
        (3, "TFLHintBarForm", "FLHintBarForm", fl_pid),
    ]

    def windows(_user32, parent=None, *, visible_only=True):
        found = list(baseline)
        if stray_after_activation is not None and not (state and state.get("closed")):
            found.append(stray_after_activation)
        return found

    return windows


def _quiet_sleep(monkeypatch):
    monkeypatch.setattr(fl_windows.time, "sleep", lambda _seconds: None)


def test_open_tool_forms_lists_only_out_of_workspace_forms(monkeypatch):
    rows = [
        (1, "TFruityLoopsMainForm", "FL20", 10),
        (2, "TEventEditForm", "Piano roll", 10),
        (3, "TPRKeyLimitForm", "Piano roll - limiter / transposer", 10),
        (4, "TMsgForm", "Confirm", 10),
        (5, "TPluginForm", "Fruity Reeverb 2", 10),
        (6, "TWelcomeWizard", "Welcome to FL Studio", 10),
        (7, "TPRKeyLimitForm", "Other process", 99),
        (8, "TApplication", "", 10),          # hidden VCL application object
        (9, "TSomeNewForm", "", 10),          # captionless frames are not dialogs
    ]
    monkeypatch.setattr(fl_windows, "_user32", lambda: object())
    monkeypatch.setattr(fl_windows, "_windows", lambda _u, parent=None, **_kw: rows)
    forms = fl_windows.open_tool_forms(object())
    assert forms == [(3, "Piano roll - limiter / transposer")]


def test_open_dialogs_names_tool_forms(monkeypatch):
    monkeypatch.setattr(fl_windows.sys, "platform", "win32")
    monkeypatch.setattr(fl_windows, "_user32", lambda: object())
    monkeypatch.setattr(fl_windows, "_fl_dialogs", lambda _u: [(9, "Recording")])
    monkeypatch.setattr(fl_windows, "open_tool_forms",
                        lambda _u=None: [(3, "Piano roll - limiter / transposer")])
    assert fl_windows.open_dialogs() == ["Recording", "Piano roll - limiter / transposer"]


def test_trigger_activation_clean_when_no_window_appears(monkeypatch):
    _quiet_sleep(monkeypatch)
    fake = FakeUser32()
    monkeypatch.setattr(fl_windows, "_user32", lambda: fake)
    monkeypatch.setattr(fl_windows, "_windows", _windows_side_effect())
    result = fl_windows._verify_trigger_activation(
        fake, {10}, {1, 2, 3}, "ComposeWithLLM", 4)
    assert result == {"ok": True, "steps": 4}
    assert fake.posted == []


def test_trigger_activation_closes_stray_dialog_and_reports_the_miss(monkeypatch):
    _quiet_sleep(monkeypatch)
    fake = FakeUser32()
    state = {"closed": False}

    def post(hwnd, message, wparam, lparam):
        fake.posted.append((hwnd, message))
        if message == WM_CLOSE and hwnd == 77:
            state["closed"] = True
        return True

    fake.PostMessageW = post
    windows = _windows_side_effect(fl_pid=10, stray_after_activation=(
        77, "TPRKeyLimitForm", "Piano roll - limiter / transposer", 10), state=state)
    monkeypatch.setattr(fl_windows, "_user32", lambda: fake)
    monkeypatch.setattr(fl_windows, "_windows", windows)
    result = fl_windows._verify_trigger_activation(
        fake, {10}, {1, 2, 3}, "ComposeWithLLM", 4)
    assert result["ok"] is False
    assert "limiter / transposer" in result["reason"] and "ComposeWithLLM" in result["reason"]
    assert (77, WM_CLOSE) in fake.posted
    assert not any(message in (WM_KEYDOWN, WM_KEYUP) for _, message in fake.posted), \
        "WM_CLOSE sufficed; Esc must not be posted"


def test_trigger_activation_escalates_to_esc_when_close_is_ignored(monkeypatch):
    _quiet_sleep(monkeypatch)
    fake = FakeUser32()
    windows = _windows_side_effect(fl_pid=10, stray_after_activation=(
        77, "TPRKeyLimitForm", "Piano roll - limiter / transposer", 10))
    monkeypatch.setattr(fl_windows, "_user32", lambda: fake)
    monkeypatch.setattr(fl_windows, "_windows", windows)
    result = fl_windows._verify_trigger_activation(
        fake, {10}, {1, 2, 3}, "ComposeWithLLM", 4)
    assert result["ok"] is False
    assert (77, WM_CLOSE) in fake.posted
    assert any(hwnd == 77 and message == WM_KEYDOWN for hwnd, message in fake.posted)
    assert "may still be open" in result["reason"]


def test_trigger_activation_never_closes_a_workspace_window(monkeypatch):
    """A plugin editor the user opens during the verification window stays put."""
    _quiet_sleep(monkeypatch)
    fake = FakeUser32()
    windows = _windows_side_effect(fl_pid=10, stray_after_activation=(
        88, "TPluginForm", "Fruity Reeverb 2", 10))
    monkeypatch.setattr(fl_windows, "_user32", lambda: fake)
    monkeypatch.setattr(fl_windows, "_windows", windows)
    result = fl_windows._verify_trigger_activation(
        fake, {10}, {1, 2, 3}, "ComposeWithLLM", 4)
    assert result == {"ok": True, "steps": 4}
    assert fake.posted == []


def test_trigger_activation_msg_form_only_miss_is_ambiguous(monkeypatch):
    """A generic message dialog (possible script error) is closed but the
    report must not claim the script did not run."""
    _quiet_sleep(monkeypatch)
    fake = FakeUser32()
    windows = _windows_side_effect(fl_pid=10, stray_after_activation=(
        77, "TMsgForm", "Script error", 10))
    monkeypatch.setattr(fl_windows, "_user32", lambda: fake)
    monkeypatch.setattr(fl_windows, "_windows", windows)
    result = fl_windows._verify_trigger_activation(
        fake, {10}, {1, 2, 3}, "ComposeWithLLM", 4)
    assert result["ok"] is False
    assert result["stray_kind"] == "dialog"
    assert "callback receipt decides" in result["reason"]
    assert "no script ran" not in result["reason"]
    assert (77, WM_CLOSE) in fake.posted


def test_fl_ping_surfaces_invalid_receipt_hint(monkeypatch):
    """An unreadable receipt blocks every write but has no id to acknowledge:
    the hint must name the corrupt file, not the acknowledge paths."""
    from fl_studio_mcp.tools import meta

    receipt = {"status": "invalid", "error": "Unreadable or incompatible mutation receipt"}

    class Client:
        def ping(self):
            return {"online": True, "bridge_version": "1.0.0+test",
                    "protocol": 3, "identity": {"controller": "1:1", "project": 0}}

        def recovery_status(self):
            return dict(receipt)

    monkeypatch.setattr(meta, "get_client", Client)
    registrar = SimpleNamespace(tools={})

    def _decorator(*_args, **_kwargs):
        def wrap(fn):
            registrar.tools[fn.__name__] = fn
            return fn
        return wrap

    registrar.read = registrar.write = _decorator
    meta.register(registrar, lambda: {})
    status = registrar.tools["fl_ping"]()
    hint = status["midi_bridge"]["mutation_receipt"]["reconcile_hint"]
    assert "mcp_operation.json" in hint
    assert "acknowledge_request_id" not in hint


def test_fl_ping_surfaces_reconcile_hint_for_blocking_receipt(monkeypatch):
    from fl_studio_mcp.tools import meta

    receipt = {"status": "unknown", "request_id": "1798329593056726200",
               "action": "ui.openPianoRoll", "protocol": 3, "batch_count": -1,
               "identity": {"controller": "1:1", "project": 0}}

    class Client:
        def ping(self):
            return {"online": True, "bridge_version": "1.0.0+test",
                    "protocol": 3, "identity": receipt["identity"]}

        def recovery_status(self):
            return dict(receipt)

    monkeypatch.setattr(meta, "get_client", Client)
    registrar = SimpleNamespace(tools={})

    def _decorator(*_args, **_kwargs):
        def wrap(fn):
            registrar.tools[fn.__name__] = fn
            return fn
        return wrap

    registrar.read = registrar.write = _decorator
    meta.register(registrar, lambda: {})
    status = registrar.tools["fl_ping"]()
    hint = status["midi_bridge"]["mutation_receipt"]["reconcile_hint"]
    assert "fl_reconnect" in hint and receipt["request_id"] in hint
    assert "flmcp recover" in hint


def _flow_windows(state):
    """Parent-aware window table for the real trigger flow (no real windows).

    The stray tool form appears only after the Return was posted, so the
    pre-Return baseline can never contain it."""
    def windows(_user32, parent=None, *, visible_only=True):
        if parent == 2:   # children of the Piano Roll form: its caption bar
            return [(20, "TNewCaption", "", 10)]
        if parent is not None:   # children of the main form: the PR form
            return [(2, "TEventEditForm", "Piano roll", 10)]
        rows = [
            (1, "TFruityLoopsMainForm", "FL Studio", 10),
            (3, "TFLHintBarForm", "FLHintBarForm", 10),
        ]
        if state["returned"]:
            rows.append((55, "TPRKeyLimitForm", "Piano roll - limiter / transposer", 10))
        return rows

    return windows


def _patch_script_folders(monkeypatch, tmp_path):
    sys_scripts = tmp_path / "System" / "Config" / "Piano roll scripts"
    sys_scripts.mkdir(parents=True)
    (sys_scripts / "ComposeWithLLM.pyscript").write_text("", encoding="utf-8")
    monkeypatch.setattr(fl_windows, "_process_dir", lambda _pid: None)
    from fl_studio_mcp import paths
    monkeypatch.setattr(paths, "fl_install_dir", lambda: tmp_path)
    monkeypatch.setattr(paths, "user_data_dir", lambda: tmp_path / "userdata")


def test_trigger_precheck_refuses_when_tool_form_is_open(monkeypatch, tmp_path):
    """The real trigger must refuse before any click while a tool form is visible."""
    _patch_script_folders(monkeypatch, tmp_path)
    _quiet_sleep(monkeypatch)
    fake = FakeUser32()
    fake.GetParent = lambda hwnd: 2 if hwnd == 20 else 0
    monkeypatch.setattr(fl_windows, "_user32", lambda: fake)
    monkeypatch.setattr(fl_windows, "_windows", _flow_windows({"returned": True}))
    monkeypatch.setattr(fl_windows, "_find_piano_roll", lambda _u, _m: 2)
    monkeypatch.setattr(fl_windows, "_popup_menus", lambda _u, _pids: set())
    monkeypatch.setattr(fl_windows, "_fl_dialogs", lambda _u: [])
    monkeypatch.setattr(fl_windows, "_rect", lambda _u, _h: (0, 0, 200, 23))
    posted = []
    monkeypatch.setattr(fl_windows, "_post_keys",
                        lambda _u, _h, _k: posted.append(list(_k)))
    result = fl_windows.run_piano_roll_script("ComposeWithLLM", tmp_path / "user",
                                              steps_override=3)
    assert result["ok"] is False
    assert "limiter / transposer" in result["reason"]
    assert posted == [], "no keys may be posted while a tool form is open"


def test_trigger_full_flow_reports_stray_activation(monkeypatch, tmp_path):
    """The Tools menu activates a wrong row: the stray form is closed, the miss reported."""
    _patch_script_folders(monkeypatch, tmp_path)
    _quiet_sleep(monkeypatch)
    state = {"returned": False}
    fake = FakeUser32()
    fake.GetParent = lambda hwnd: 2 if hwnd == 20 else 0
    original_post = fake.PostMessageW

    def post(hwnd, message, wparam, lparam):
        if message == fl_windows.WM_LBUTTONDOWN:
            state["menu_open"] = True
        return original_post(hwnd, message, wparam, lparam)

    fake.PostMessageW = post
    monkeypatch.setattr(fl_windows, "_user32", lambda: fake)
    monkeypatch.setattr(fl_windows, "_windows", _flow_windows(state))
    monkeypatch.setattr(fl_windows, "_find_piano_roll", lambda _u, _m: 2)

    def popup_menus(_user32, _pids):
        return {4242} if state.get("menu_open") else set()

    monkeypatch.setattr(fl_windows, "_popup_menus", popup_menus)
    monkeypatch.setattr(fl_windows, "_fl_dialogs", lambda _u: [])
    monkeypatch.setattr(fl_windows, "_rect", lambda _u, _h: (0, 0, 200, 23))
    posted = []
    monkeypatch.setattr(fl_windows, "_post_keys",
                        lambda _u, _h, keys: (posted.append(list(keys)),
                                              state.__setitem__(
                                                  "returned",
                                                  state["returned"] or fl_windows.VK_RETURN in keys)))
    result = fl_windows.run_piano_roll_script("ComposeWithLLM", tmp_path / "user",
                                              steps_override=3)
    assert result["ok"] is False
    assert "stray dialog was closed" in result["reason"]
    assert any(fl_windows.VK_RETURN in keys for keys in posted), \
        "activation (Enter) must have been posted before the miss"
    assert (55, WM_CLOSE) in fake.posted
