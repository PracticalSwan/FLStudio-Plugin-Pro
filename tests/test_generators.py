"""Music theory sanity checks for the pure-Python generator layer."""

from __future__ import annotations

import pytest

from fl_studio_mcp.tools.generators import (
    CHORDS, CLAP, CLHAT, COMMON_PROGRESSIONS, DRUM_PATTERNS, KICK, OPHAT,
    SCALES, SNARE, _chord_midi, _parse_root,
)


def test_parse_root():
    assert _parse_root("C4") == 60
    assert _parse_root("A4") == 69
    assert _parse_root("C5") == 72
    assert _parse_root("F#3") == 54


def test_parse_root_flats_equal_sharps():
    assert _parse_root("Bb3") == _parse_root("A#3")
    assert _parse_root("Eb4") == _parse_root("D#4")
    assert _parse_root("Ab2") == _parse_root("G#2")


def test_progression_degrees_are_diatonic():
    for name, prog in COMMON_PROGRESSIONS.items():
        for degree, _quality in prog:
            assert 0 <= degree <= 6, f"{name}: degree {degree} out of 0..6"


def test_c_major_triad():
    assert _chord_midi(60, "maj") == [60, 64, 67]


def test_c_min7():
    assert _chord_midi(60, "min7") == [60, 63, 67, 70]


def test_c_maj_first_inversion():
    # C major, 1st inversion: E G C
    assert _chord_midi(60, "maj", inversion=1) == [64, 67, 72]


def test_all_scales_have_unique_intervals():
    for name, iv in SCALES.items():
        assert iv == sorted(iv), f"{name} not ascending"
        assert len(set(iv)) == len(iv), f"{name} has dupes"


def test_all_chords_start_at_root():
    for name, iv in CHORDS.items():
        assert iv[0] == 0, name


def test_all_progressions_use_valid_qualities():
    for name, prog in COMMON_PROGRESSIONS.items():
        for degree, quality in prog:
            assert quality in CHORDS, f"{name}: unknown quality {quality}"


def test_drum_patterns_are_16_steps():
    for name, grid in DRUM_PATTERNS.items():
        for drum, hits in grid.items():
            assert len(hits) == 16, f"{name}/{drum} has {len(hits)} steps"
            assert all(h in (0, 1) for h in hits), f"{name}/{drum} has non-bit value"


def test_house_style_matches_the_reference_pack():
    """Fail-to-pass for the Batch-13 live production finding: the built-in
    house style used to put open hats on odd 16ths (the reference pack's
    own "garage, not house" trap), carried the offbeat 8ths on the closed
    hat, and had no clap. It must match
    skills/drum-programming-genre/references/house.md exactly."""
    grid = DRUM_PATTERNS["house"]
    on = lambda voice: [i for i, hit in enumerate(grid[voice]) if hit]
    assert on(KICK) == [0, 4, 8, 12]
    assert on(CLAP) == [4, 12]
    assert on(OPHAT) == [2, 6, 10, 14]
    assert all(step % 2 == 0 for step in on(OPHAT)), "odd-16th open hats are garage, not house"
    assert on(CLHAT) == [s for s in range(16) if s not in (2, 6, 10, 14)]
    assert not grid.get(SNARE)  # the clap carries beats 2 and 4 in house


# --- emitter repeats (b18: the recorded 4-bar-only gap) ----------------------

from typing import Any

from fl_studio_mcp.tools import generators


class Registrar:
    def __init__(self) -> None:
        self.tools: dict[str, Any] = {}

    def _reg(self, name: str, **_kw):
        def deco(fn):
            self.tools[fn.__name__] = fn
            return fn
        return deco

    def read(self, name: str, **kw):
        return self._reg(name, **kw)

    def write(self, name: str, **kw):
        return self._reg(name, **kw)


def _emit_tools(monkeypatch):
    captured: dict[str, Any] = {}

    def fake_emit(notes, *, clear_first, channel, pattern):
        captured["notes"] = notes
        return {"ok": True, "status": "completed"}

    monkeypatch.setattr(generators, "_emit_notes_to_piano_roll", fake_emit)
    reg = Registrar()
    generators.register(reg)
    return reg.tools, captured


def test_chord_progression_repeats_tiles_the_phrase(monkeypatch):
    tools, captured = _emit_tools(monkeypatch)
    tools["gen_emit_chord_progression"](0, repeats=2)
    doubled = captured["notes"]
    tools["gen_emit_chord_progression"](0)
    single = captured["notes"]
    assert len(doubled) == 2 * len(single)
    phrase = 4.0  # I-V-vi-IV at one bar per chord
    tail = [dict(note, time=note["time"] - phrase) for note in doubled
            if note["time"] >= phrase]
    assert tail == single


def test_chord_progression_default_emits_the_golden_i_v_vi_iv(monkeypatch):
    tools, captured = _emit_tools(monkeypatch)
    tools["gen_emit_chord_progression"](0, root="C4", scale="major")
    assert captured["notes"] == [
        {"midi": 60, "time": 0.0, "duration": 1.0, "velocity": 0.78},
        {"midi": 64, "time": 0.0, "duration": 1.0, "velocity": 0.78},
        {"midi": 67, "time": 0.0, "duration": 1.0, "velocity": 0.78},
        {"midi": 67, "time": 1.0, "duration": 1.0, "velocity": 0.78},
        {"midi": 71, "time": 1.0, "duration": 1.0, "velocity": 0.78},
        {"midi": 74, "time": 1.0, "duration": 1.0, "velocity": 0.78},
        {"midi": 69, "time": 2.0, "duration": 1.0, "velocity": 0.78},
        {"midi": 72, "time": 2.0, "duration": 1.0, "velocity": 0.78},
        {"midi": 76, "time": 2.0, "duration": 1.0, "velocity": 0.78},
        {"midi": 65, "time": 3.0, "duration": 1.0, "velocity": 0.78},
        {"midi": 69, "time": 3.0, "duration": 1.0, "velocity": 0.78},
        {"midi": 72, "time": 3.0, "duration": 1.0, "velocity": 0.78},
    ]


def test_bassline_repeats_stays_aligned_with_chords(monkeypatch):
    tools, captured = _emit_tools(monkeypatch)
    tools["gen_emit_bassline"](0, repeats=2)
    doubled = captured["notes"]
    tools["gen_emit_bassline"](0)
    single = captured["notes"]
    assert len(doubled) == 2 * len(single)
    first_of_second_phrase = [n for n in doubled if 4.0 <= n["time"] < 5.0]
    assert [n["midi"] for n in first_of_second_phrase] == \
        [n["midi"] for n in single[:len(first_of_second_phrase)]]


def test_repeats_bounds_are_fail_closed(monkeypatch):
    tools, _captured = _emit_tools(monkeypatch)
    for bad in (0, -1, 9, 2.5, True):
        with pytest.raises(ValueError, match="repeats must be an integer"):
            tools["gen_emit_chord_progression"](0, repeats=bad)
        with pytest.raises(ValueError, match="repeats must be an integer"):
            tools["gen_emit_bassline"](0, repeats=bad)


