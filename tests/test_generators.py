"""Music theory sanity checks for the pure-Python generator layer."""

from __future__ import annotations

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
