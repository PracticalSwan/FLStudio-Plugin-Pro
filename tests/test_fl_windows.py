"""Server-side handling of FL's modal dialogs (no FL or real windows needed)."""

from __future__ import annotations

from fl_studio_mcp import bridge_client, fl_windows
from fl_studio_mcp.tools import automation, transport


class Registrar:
    """Collects tool functions the way ToolRegistrar would, without an MCP app."""

    def __init__(self):
        self.tools = {}

    def _decorator(self, *_args, **_kwargs):
        def wrap(fn):
            self.tools[fn.__name__] = fn
            return fn
        return wrap

    read = write = _decorator


class FakeClient:
    def __init__(self, result):
        self.result = result
        self.calls = []

    def call(self, action, **params):
        self.calls.append((action, params))
        return dict(self.result)


def _fake_prompt(monkeypatch, buttons):
    """A record prompt whose TQuickFocusBtn children sit at the given tops."""
    clicked = []
    prompt = 100
    children = [(200 + i, fl_windows.BUTTON_CLASS, "", 1) for i in range(len(buttons))]
    tops = {200 + i: top for i, top in enumerate(buttons)}
    monkeypatch.setattr(fl_windows.sys, "platform", "win32")
    monkeypatch.setattr(fl_windows, "_user32", lambda: object())
    monkeypatch.setattr(fl_windows, "_fl_dialogs",
                        lambda _u: [(prompt, fl_windows.RECORD_PROMPT_TITLE)])
    monkeypatch.setattr(fl_windows, "_windows", lambda _u, parent=None: children)
    monkeypatch.setattr(fl_windows, "_top", lambda _u, hwnd: tops[hwnd])
    monkeypatch.setattr(fl_windows, "_click", lambda _u, hwnd: clicked.append(hwnd))
    return clicked


def test_answer_record_prompt_clicks_button_by_vertical_order(monkeypatch):
    # Enumeration order differs from screen order; the third from the top wins.
    clicked = _fake_prompt(monkeypatch, [300, 100, 500, 200, 400])
    assert fl_windows.answer_record_prompt(wait=0) == "Notes and automation"
    assert clicked == [200]   # tops sorted: 100, 200, 300 (hwnd 200), 400, 500


def test_answer_record_prompt_refuses_unexpected_layout(monkeypatch):
    clicked = _fake_prompt(monkeypatch, [100, 200, 300])
    assert fl_windows.answer_record_prompt(wait=0) is None
    assert clicked == []


def test_answer_record_prompt_without_prompt(monkeypatch):
    monkeypatch.setattr(fl_windows.sys, "platform", "win32")
    monkeypatch.setattr(fl_windows, "_user32", lambda: object())
    monkeypatch.setattr(fl_windows, "_fl_dialogs", lambda _u: [(1, "Confirm")])
    assert fl_windows.answer_record_prompt(wait=0) is None


def test_dialog_helpers_are_inert_off_windows(monkeypatch):
    monkeypatch.setattr(fl_windows.sys, "platform", "linux")
    assert fl_windows.macos_accessibility_trusted() is False
    assert fl_windows.open_dialogs() == []
    assert fl_windows.answer_record_prompt(wait=0) is None


def test_mac_dialog_helpers_respect_accessibility_and_dismiss_record_prompt(monkeypatch):
    from subprocess import CompletedProcess

    monkeypatch.setattr(fl_windows.sys, "platform", "darwin")
    monkeypatch.setattr(fl_windows, "macos_accessibility_trusted", lambda: False)
    called = []
    monkeypatch.setattr(fl_windows.subprocess, "run", lambda *a, **kw: called.append(a))
    assert fl_windows.open_dialogs() == []
    assert fl_windows.answer_record_prompt(wait=0) is None
    assert called == []

    monkeypatch.setattr(fl_windows, "macos_accessibility_trusted", lambda: True)
    monkeypatch.setattr(
        fl_windows.subprocess,
        "run",
        lambda args, **kw: CompletedProcess(args, 0, "Recording\nConfirm\n", ""),
    )
    assert fl_windows.open_dialogs() == ["Recording", "Confirm"]

    seen_calls = []

    def fake_answer(args, **kw):
        seen_calls.append(args)
        return CompletedProcess(args, 0, "clicked\n", "")

    monkeypatch.setattr(fl_windows.subprocess, "run", fake_answer)
    assert fl_windows.answer_record_prompt(wait=0.1) == "Notes and automation"
    assert seen_calls[0][-1] == "Notes and automation"
    assert "AXCloseButton" in seen_calls[0][2]
    assert fl_windows.answer_record_prompt(choice=99, wait=0) is None

    monkeypatch.setattr(
        fl_windows.subprocess,
        "run",
        lambda args, **kw: CompletedProcess(args, 0, "unexpected_layout\n", ""),
    )
    assert fl_windows.answer_record_prompt(wait=0.1) is None


def test_unsafe_error_names_open_dialog(monkeypatch):
    monkeypatch.setattr(fl_windows, "open_dialogs", lambda: ["Recording"])
    message = bridge_client._explain("Operation unsafe at current time")
    assert "'Recording'" in message
    assert bridge_client._explain("bad channel") == "bad channel"


def test_unsafe_error_without_dialog_says_busy(monkeypatch):
    monkeypatch.setattr(fl_windows, "open_dialogs", lambda: [])
    assert "busy" in bridge_client._explain("Operation unsafe at current time")


def test_automation_never_answers_record_prompt_on_acknowledgement(monkeypatch):
    client = FakeClient({"ok": True, "mode": "async"})
    monkeypatch.setattr(automation, "get_client", lambda: client)
    choices = []
    monkeypatch.setattr(fl_windows, "answer_record_prompt",
                        lambda choice: choices.append(choice) or fl_windows.RECORD_PROMPT_CHOICES[choice])
    registrar = Registrar()
    automation.register(registrar)
    result = registrar.tools["automation_record_mixer_volume"](track=1, points=[])
    assert client.calls == [("automation.recordMixerVolume", {"track": 1, "points": []})]
    assert choices == []
    assert result == {"ok": True, "mode": "async"}


def test_automation_leaves_prompt_alone_on_bridge_error(monkeypatch):
    denied = {"ok": False, "error": "recording filter unavailable"}
    monkeypatch.setattr(automation, "get_client", lambda: FakeClient(denied))
    monkeypatch.setattr(fl_windows, "answer_record_prompt",
                        lambda choice: (_ for _ in ()).throw(AssertionError("must not answer")))
    registrar = Registrar()
    automation.register(registrar)
    assert registrar.tools["automation_record_tempo"](points=[]) == denied


def test_automation_without_prompt_adds_nothing(monkeypatch):
    monkeypatch.setattr(automation, "get_client", lambda: FakeClient({"ok": True}))
    monkeypatch.setattr(fl_windows, "answer_record_prompt",
                        lambda choice: (_ for _ in ()).throw(AssertionError("must not inspect the prompt")))
    registrar = Registrar()
    automation.register(registrar)
    assert registrar.tools["automation_record_tempo"](points=[]) == {"ok": True}


def test_transport_record_reports_open_prompt(monkeypatch):
    registrar = Registrar()
    transport.register(registrar)
    monkeypatch.setattr(transport, "get_client", lambda: FakeClient({"ok": True}))
    monkeypatch.setattr(transport, "_dialogs_soon", lambda wait=0.5: ["Recording"])
    result = registrar.tools["transport_record"]()
    assert result["record_prompt_open"] is True and "hint" in result

    monkeypatch.setattr(transport, "_dialogs_soon", lambda wait=0.5: [])
    assert registrar.tools["transport_record"]() == {"ok": True}


def test_script_steps_count_from_the_end_of_the_merged_sorted_list():
    names = ["Arpeggiator", "Euclidean", "Humanize", "Note repeater sprinkler",
             "Select by velocity and more", "ComposeWithLLM"]
    assert fl_windows.script_steps_from_end("ComposeWithLLM", names) == 5
    assert fl_windows.script_steps_from_end("Select by velocity and more", names) == 1
    assert fl_windows.script_steps_from_end("arpeggiator", names) == 6
    # FL lists duplicate names. Avoid choosing an ambiguous script.
    assert fl_windows.script_steps_from_end("ComposeWithLLM", names + ["ComposeWithLLM"]) is None
    assert fl_windows.script_steps_from_end("Missing", names) is None


def test_piano_roll_scripts_lists_pyscripts_of_existing_folders(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "One.pyscript").write_text("")
    (tmp_path / "a" / "notes.txt").write_text("")
    (tmp_path / "b").mkdir()
    (tmp_path / "b" / "Two.pyscript").write_text("")
    found = fl_windows.piano_roll_scripts(tmp_path / "a", tmp_path / "b", tmp_path / "missing")
    assert sorted(found) == ["One", "Two"]


def test_run_piano_roll_script_is_a_no_op_on_linux(monkeypatch):
    monkeypatch.setattr(fl_windows.sys, "platform", "linux")
    monkeypatch.setattr(fl_windows, "_user32", lambda: None)
    assert fl_windows.run_piano_roll_script("ComposeWithLLM", ".") == {
        "ok": False, "reason": "automatic triggering unavailable on this platform"}


def test_menu_promotes_only_single_direct_script_and_counts_duplicate_labels(tmp_path):
    def add(name):
        p = tmp_path/(name+".pyscript")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.touch()
    for name in ("ComposeWithLLM", "Zed", "Singleton/Zed", "Tools/A", "Tools/B", "Outer/Inner/Q"):
        add(name)
    names = fl_windows.piano_roll_scripts(tmp_path)
    assert sorted(names) == ["ComposeWithLLM", "Zed", "Zed"]
    assert fl_windows.script_steps_from_end("ComposeWithLLM", names) == 3
    assert fl_windows.script_steps_from_end("Zed", names) is None

def test_mac_piano_roll_trigger(monkeypatch):
    from subprocess import CompletedProcess, TimeoutExpired
    monkeypatch.setattr(fl_windows.sys, "platform", "darwin")
    def run(args, **kw):
        assert args[:2] == ["/usr/bin/osascript", "-e"] and kw["timeout"] == 2
        assert "frontmost" in args[2] and "command down, option down" in args[2]
        assert 'application processes whose bundle identifier is "com.image-line.flstudio"' in args[2]
        assert args[2].index("(count of matches) is 0") < args[2].index("item 1 of matches")
        return CompletedProcess(args, 0, "", "")
    monkeypatch.setattr(fl_windows.subprocess, "run", run)
    assert fl_windows.run_piano_roll_script("ComposeWithLLM", ".") == {"ok": True, "trigger": "hotkey"}
    for raw, actionable in (
        ("execution error: foo is not allowed assistive access. (-1719)", "Allow Accessibility"),
        ("System Events got an error: Invalid index. (-1719)", "Open FL Studio"),
        ("System Events got an error: Can't get process \"FL Studio\". (-1719)", "Open FL Studio"),
        ("FL Studio is not running", "Open FL Studio"),
        ("System Events got an error. (-1719)", "Open FL Studio"),
        ("System Events ne peut pas obtenir le processus. (-1719)", "Open FL Studio"),
        ("System Events got an error. (-25211)", "Allow Accessibility"),
        ("System Events got an error: not allowed to send keystrokes.", "Allow Accessibility"),
        ("System Events got an error. (1002)", "Allow Accessibility"),
        ("FL Studio is not frontmost", "Bring FL Studio to the front"),
        ("Not authorized to send Apple events to System Events. (-1743)", "Privacy & Security > Automation"),
        ("osascript: unknown error", "Run ComposeWithLLM"),
    ):
        monkeypatch.setattr(fl_windows.subprocess, "run", lambda *a, **kw: CompletedProcess(a, 1, "", raw))
        result = fl_windows.run_piano_roll_script("ComposeWithLLM", ".")
        assert not result["ok"] and actionable in result["reason"] and raw not in result["reason"]
    def timeout(*a, **kw):
        raise TimeoutExpired("osascript", 2)
    monkeypatch.setattr(fl_windows.subprocess, "run", timeout)
    assert "permission prompt" in fl_windows.run_piano_roll_script("ComposeWithLLM", ".")["reason"]
    def failed(*a, **kw):
        raise OSError("raw osascript failure")
    monkeypatch.setattr(fl_windows.subprocess, "run", failed)
    assert "Could not start macOS shortcut automation" in fl_windows.run_piano_roll_script("ComposeWithLLM", ".")["reason"]


def test_audition_duration_sends_note_off_on_server(monkeypatch):
    import time
    from fl_studio_mcp.tools import channels

    registrar = Registrar()
    channels.register(registrar)
    client = FakeClient({"triggered": True})
    sleeps = []
    monkeypatch.setattr(channels, "get_client", lambda: client)
    monkeypatch.setattr(time, "sleep", sleeps.append)
    play = registrar.tools["channel_trigger_note"]
    assert play(3, 42, duration_ms=8000)["duration_ms"] == 5000
    assert play(3, 42, duration_ms=20)["note_off_sent"]
    play(3, 42, duration_ms=0)
    play(3, 42, velocity=0, duration_ms=5000)
    assert sleeps == [5, .02]
    assert [p["velocity"] for a, p in client.calls] == [100, 0, 100, 0, 100, 0]
    assert all(a == "channels.triggerNote" and (p["index"], p["note"]) == (3, 42)
               for a, p in client.calls)


def _fake_script_menu(monkeypatch, tmp_path, *, vanish=False, existing=False):
    """Capture publication order without sending any desktop input."""
    from fl_studio_mcp import paths

    w = fl_windows
    monkeypatch.setattr(paths, "user_data_dir", lambda: tmp_path)
    events = []
    menus = {90} if existing else set()
    main = (10, w.MAIN_FORM_CLASS, "FL", 7)
    form = (20, w.PIANO_ROLL_FORM_CLASS, "Piano roll - Test", 7)
    caption = (30, w.CAPTION_CLASS, "", 7)

    class User32:
        def GetParent(self, hwnd):
            assert hwnd == 30
            return 20

        def PostMessageW(self, hwnd, msg, wp, lp):
            events.append(("message", hwnd, msg))
            if msg == w.WM_LBUTTONUP:
                menus.add(40)
            return True

    monkeypatch.setattr(w.sys, "platform", "win32")
    monkeypatch.setattr(w, "_user32", User32)
    monkeypatch.setattr(w, "_windows", lambda u, parent=None: (
        [main] if parent is None else [form] if parent == 10 else [caption]))
    monkeypatch.setattr(w, "_find_piano_roll", lambda *_: 20)
    monkeypatch.setattr(w, "_rect", lambda *_: (0, 0, 200, 23))
    monkeypatch.setattr(w, "_popup_menus", lambda *_: set(menus))
    monkeypatch.setattr(w, "_fl_dialogs", lambda *_: [])
    monkeypatch.setattr(w, "_process_dir", lambda *_: tmp_path)
    monkeypatch.setattr(w, "piano_roll_scripts", lambda *_: ["ComposeWithLLM", "Zed"])
    (tmp_path / "System" / "Config" / "Piano roll scripts").mkdir(parents=True)

    def post(u, hwnd, keys):
        events.append(("keys", hwnd, tuple(keys)))
        if vanish and tuple(keys) == (w.VK_UP, w.VK_UP):
            menus.clear()

    monkeypatch.setattr(w, "_post_keys", post)
    monkeypatch.setattr(w.time, "sleep", lambda delay: events.append(("settle", delay)))
    # Bound the pre-existing-menu wait without spending real time.
    clock = iter(range(100))
    if existing:
        monkeypatch.setattr(w.time, "monotonic", lambda: next(clock))
    return events


def test_script_navigation_settles_before_publication_and_enter(monkeypatch, tmp_path):
    events = _fake_script_menu(monkeypatch, tmp_path)
    w = fl_windows
    result = w.run_piano_roll_script("ComposeWithLLM", tmp_path, expected_pid=7,
                                     publish=lambda: events.append(("publish",)))
    assert result["ok"]
    nav = events.index(("keys", 40, (w.VK_UP, w.VK_UP)))
    publication = events.index(("publish",))
    enter = events.index(("keys", 40, (w.VK_RETURN,)))
    assert nav < publication < enter
    assert any(e[0] == "settle" and e[1] > 0 for e in events[nav+1:publication])


def test_disappearing_script_menu_never_publishes_or_enters(monkeypatch, tmp_path):
    events = _fake_script_menu(monkeypatch, tmp_path, vanish=True)
    result = fl_windows.run_piano_roll_script("ComposeWithLLM", tmp_path, expected_pid=7,
                                              publish=lambda: events.append(("publish",)))
    assert not result["ok"]
    assert ("publish",) not in events
    assert not any(e[0] == "keys" and fl_windows.VK_RETURN in e[2] for e in events)


def test_existing_popup_is_not_dismissed_by_read(monkeypatch, tmp_path):
    events = _fake_script_menu(monkeypatch, tmp_path, existing=True)
    result = fl_windows.run_piano_roll_script("ComposeWithLLM", tmp_path)
    assert not result["ok"]
    assert not any(e[0] in ("keys", "message") for e in events)


def test_post_keys_paces_every_key_with_a_settle_gap(monkeypatch):
    # The real key poster: each VK posts WM_KEYDOWN then WM_KEYUP in order and
    # gets its own 0.06 s settle gap. FL's custom menu merges back-to-back key
    # events, so unpaced presses land fewer rows than posted (the P1 drift bug).
    events = []

    class User32:
        def PostMessageW(self, hwnd, msg, wp, _lp):
            events.append(("message", hwnd, msg, wp))
            return True

    monkeypatch.setattr(fl_windows.time, "sleep", lambda delay: events.append(("sleep", delay)))
    fl_windows._post_keys(User32(), 40, [fl_windows.VK_UP, fl_windows.VK_UP, fl_windows.VK_RETURN])
    assert events == [
        ("message", 40, fl_windows.WM_KEYDOWN, fl_windows.VK_UP),
        ("message", 40, fl_windows.WM_KEYUP, fl_windows.VK_UP),
        ("sleep", 0.06),
        ("message", 40, fl_windows.WM_KEYDOWN, fl_windows.VK_UP),
        ("message", 40, fl_windows.WM_KEYUP, fl_windows.VK_UP),
        ("sleep", 0.06),
        ("message", 40, fl_windows.WM_KEYDOWN, fl_windows.VK_RETURN),
        ("message", 40, fl_windows.WM_KEYUP, fl_windows.VK_RETURN),
        ("sleep", 0.06),
    ]


def test_wait_menus_closed_is_true_without_popups(monkeypatch):
    monkeypatch.setattr(fl_windows.sys, "platform", "win32")
    monkeypatch.setattr(fl_windows, "_user32", lambda: object())
    monkeypatch.setattr(fl_windows, "_windows",
                        lambda *_: [(10, fl_windows.MAIN_FORM_CLASS, "FL", 7)])
    polls = []
    monkeypatch.setattr(fl_windows, "_popup_menus", lambda *_: polls.append(1) or set())
    sleeps = []
    monkeypatch.setattr(fl_windows.time, "sleep", lambda delay: sleeps.append(delay))
    assert fl_windows.wait_menus_closed() is True
    assert len(polls) == 1 and sleeps == []  # answered immediately, no settle waits


def test_wait_menus_closed_gives_up_within_the_timeout(monkeypatch):
    # A menu that never closes must not wait forever: polls stay bounded by
    # the caller's timeout (fake clock advances 0.5 s per read, no real time).
    monkeypatch.setattr(fl_windows.sys, "platform", "win32")
    monkeypatch.setattr(fl_windows, "_user32", lambda: object())
    monkeypatch.setattr(fl_windows, "_windows",
                        lambda *_: [(10, fl_windows.MAIN_FORM_CLASS, "FL", 7)])
    monkeypatch.setattr(fl_windows.time, "sleep", lambda _delay: None)
    clock = {"t": 0.0}

    def monotonic():
        clock["t"] += 0.5
        return clock["t"]

    polls = []
    monkeypatch.setattr(fl_windows.time, "monotonic", monotonic)
    monkeypatch.setattr(fl_windows, "_popup_menus", lambda *_: polls.append(clock["t"]) or {40})
    assert fl_windows.wait_menus_closed(timeout=2.0) is False
    assert polls and max(polls) - min(polls) <= 2.0
    assert len(polls) <= 5


def test_wait_menus_closed_returns_true_when_menus_close_mid_wait(monkeypatch):
    monkeypatch.setattr(fl_windows.sys, "platform", "win32")
    monkeypatch.setattr(fl_windows, "_user32", lambda: object())
    monkeypatch.setattr(fl_windows, "_windows",
                        lambda *_: [(10, fl_windows.MAIN_FORM_CLASS, "FL", 7)])
    monkeypatch.setattr(fl_windows.time, "sleep", lambda _delay: None)
    states = [{40}, set()]  # open on the first poll, gone on the second
    monkeypatch.setattr(fl_windows, "_popup_menus", lambda *_: states.pop(0))
    assert fl_windows.wait_menus_closed() is True
    assert states == []
