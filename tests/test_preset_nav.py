"""Pure preset navigation planning: step plans, name lookup, fingerprints."""
from __future__ import annotations

import pytest

from fl_studio_mcp import preset_nav


def test_plan_navigation_takes_the_shortest_way_around_the_wrap():
    # Live-proven (Delay 3, count 10, 2026-12-21): preset stepping WRAPS, so the
    # anchor (the init preset the plugin sits on) is required and the plan is
    # modular arithmetic, taking whichever direction is shorter.
    assert preset_nav.plan_navigation(10, 0, 2) == [("prev", 2)]   # Delay 3: Default -> Bandpass
    assert preset_nav.plan_navigation(10, 4, 2) == [("next", 2)]
    assert preset_nav.plan_navigation(12, 3, 0) == [("next", 3)]
    assert preset_nav.plan_navigation(12, 11, 0) == [("prev", 1)]  # one step back beats 11 forward
    assert preset_nav.plan_navigation(12, 6, 0) == [("next", 6)]   # tie goes forward
    assert preset_nav.plan_navigation(10, 2, 2) == []              # already on the anchor


def test_plan_navigation_rejects_invalid_counts_and_targets():
    for count, target, current in ((0, 0, 0), (-3, 0, 0), (12, -1, 0), (12, 12, 0), (5, 6, 0),
                                   (12, 0, -1), (12, 0, 12)):
        with pytest.raises(ValueError):
            preset_nav.plan_navigation(count, target, current)


def test_find_preset_index_exact_and_casefold_matches():
    names = ["Init", "Saw Lead", "Pulse"]
    assert preset_nav.find_preset_index(names, "Saw Lead") == 1
    assert preset_nav.find_preset_index(names, "saw lead") == 1
    assert preset_nav.find_preset_index(names, "SAW LEAD") == 1
    assert preset_nav.find_preset_index(names, "Saw Lead", casefold=False) == 1
    with pytest.raises(ValueError):
        preset_nav.find_preset_index(names, "SAW LEAD", casefold=False)


def test_find_preset_index_exact_case_wins_over_later_casefold_match():
    names = ["Saw lead", "Saw Lead"]
    assert preset_nav.find_preset_index(names, "Saw Lead") == 1
    assert preset_nav.find_preset_index(names, "saw lead") == 0


def test_find_preset_index_error_names_wanted_and_lists_at_most_five():
    many = [f"Preset {i}" for i in range(8)]
    with pytest.raises(ValueError) as exc:
        preset_nav.find_preset_index(many, "Nope")
    message = str(exc.value)
    assert "'Nope'" in message
    assert "'Preset 0'" in message and "'Preset 4'" in message
    assert "'Preset 5'" not in message and "'Preset 7'" not in message
    assert "first 5 of 8" in message
    with pytest.raises(ValueError) as exc:
        preset_nav.find_preset_index(["A", "B"], "Z")
    assert "'Z'" in str(exc.value) and "first 5 of" not in str(exc.value)
    with pytest.raises(ValueError):
        preset_nav.find_preset_index([], "Saw Lead")


def test_fingerprint_rounds_sorts_and_stays_stable():
    noisy = [(2, 0.30000000000000004), (0, 1.23456789), (1, -0.00001)]
    fp = preset_nav.fingerprint(noisy)
    assert fp == [(0, 1.2346), (1, 0.0), (2, 0.3)]
    assert repr(fp[1][1]) == "0.0"  # negative zero normalized, not -0.0
    assert preset_nav.fingerprint(list(reversed(noisy))) == fp
    assert noisy == [(2, 0.30000000000000004), (0, 1.23456789), (1, -0.00001)]


def test_preset_changed_delta_edges():
    before = [(0, 0.5), (1, 0.25)]
    assert not preset_nav.preset_changed(before, list(before))
    assert not preset_nav.preset_changed(before, [(1, 0.25), (0, 0.5)])
    assert not preset_nav.preset_changed(before, [(0, 0.505), (1, 0.25)])  # sub-threshold
    assert preset_nav.preset_changed(before, [(0, 0.51), (1, 0.25)])  # exactly min_delta
    assert preset_nav.preset_changed(before, [(0, 0.9), (1, 0.25)])
    assert preset_nav.preset_changed(before, [(0, 0.5), (1, 0.25), (2, 0.0)])  # new param


def test_describe_plan_renders_steps_and_optional_name():
    names = ["Init Saw", "Basic Pulse", "Warm Pad", "Saw Lead", "Extra"]
    assert preset_nav.describe_plan(5, 3, 0, names) == (
        "load preset 3/5 'Saw Lead' from anchor 0/5 'Init Saw': prev x2")  # shorter backwards
    assert preset_nav.describe_plan(5, 0, 2, ["A", "B", "C", "D", "E"]) == (
        "load preset 0/5 'A' from anchor 2/5 'C': prev x2")
    assert preset_nav.describe_plan(5, 2, 2) == (
        "load preset 2/5 from anchor 2/5: already on target (empty plan)")
    with pytest.raises(ValueError):
        preset_nav.describe_plan(0, 0, 0)
