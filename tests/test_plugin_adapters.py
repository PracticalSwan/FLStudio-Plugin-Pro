"""Tests for the pure plugin adapter module.

Every display string here is fabricated; there are no bridge imports and no
live FL calls.
"""

import pytest

from fl_studio_mcp import plugin_adapters
from fl_studio_mcp.plugin_adapters import (
    ADAPTERS,
    classify_param,
    lookup,
    normalize_plugin_name,
    verify_target,
)

_REQUIRED_PLUGINS = (
    "parametric eq 2",
    "limiter",
    "reeverb 2",
    "delay 3",
    "convolver",
    "compressor",
    "3x osc",
)
_VALID_KINDS = {"continuous", "stepped", "display_only", "text"}


# --- normalize_plugin_name ----------------------------------------------------


def test_normalize_plugin_name_variants():
    assert normalize_plugin_name("Fruity Parametric EQ 2") == "parametric eq 2"
    assert normalize_plugin_name("Parametric EQ 2") == "parametric eq 2"
    assert normalize_plugin_name("fruity limiter_x64") == "limiter"
    assert normalize_plugin_name("Fruity Limiter (X64)") == "limiter"
    assert normalize_plugin_name("  Fruity   Delay 3 ") == "delay 3"
    assert normalize_plugin_name("Serum") == "serum"
    assert normalize_plugin_name("3x Osc") == "3x osc"
    assert normalize_plugin_name("") == ""


# --- classify_param -----------------------------------------------------------


def test_classify_db_endpoints_are_continuous():
    r = classify_param("Threshold [dB]", ["-6.0 dB", "-60 dB"])
    assert r["numeric"] is True
    assert r["unit"] == "db"
    assert r["monotonic"] is True
    assert r["kind"] == "continuous"
    assert r["linear_candidate"]["trusted_for_writes"] is False
    assert r["linear_candidate"]["slope"] == pytest.approx(-54.0)
    assert r["linear_candidate"]["intercept"] == pytest.approx(-6.0)
    assert [e["value"] for e in r["endpoints"]] == pytest.approx([-6.0, -60.0])
    assert [e["unit"] for e in r["endpoints"]] == ["db", "db"]


def test_classify_hz_scales_khz_and_stays_continuous():
    r = classify_param("Band 1 freq", ["880 Hz", "4.2 kHz"])
    assert r["unit"] == "hz"
    assert r["monotonic"] is True
    assert r["kind"] == "continuous"
    assert [e["value"] for e in r["endpoints"]] == pytest.approx([880.0, 4200.0])
    assert r["endpoints"][1]["text"] == "4.2 kHz"
    assert r["endpoints"][1]["position"] == 1.0
    assert r["endpoints"][0]["position"] == 0.0


def test_classify_percent_and_seconds_scale_ms():
    pct = classify_param("Output wet", ["35%", "80%"])
    assert (pct["unit"], pct["kind"], pct["monotonic"]) == ("%", "continuous", True)
    sec = classify_param("Release", ["50 ms", "0.3 s"])
    assert (sec["unit"], sec["kind"]) == ("s", "continuous")
    assert [e["value"] for e in sec["endpoints"]] == pytest.approx([0.05, 0.3])


def test_classify_ratio_reads_the_quotient():
    r = classify_param("Ratio", ["1:4", "1:8"])
    assert r["unit"] == "ratio"
    assert r["kind"] == "continuous"
    assert [e["value"] for e in r["endpoints"]] == pytest.approx([0.25, 0.125])
    comp = classify_param("Comp ratio", ["8:1", "4:1"])
    assert [e["value"] for e in comp["endpoints"]] == pytest.approx([8.0, 4.0])
    assert comp["monotonic"] is True


def test_classify_ratio_shaped_zero_denominator_is_not_a_number():
    # Delay 3's synced note divisions ("2:0") are ratio-shaped text, not numbers.
    r = classify_param("Time", ["2:0", "3:0"])
    assert r["numeric"] is False
    assert r["kind"] == "display_only"


def test_classify_non_numeric_text_is_display_only():
    r = classify_param("Band 1 type", ["High pass", "Peaking"])
    assert r["numeric"] is False
    assert r["monotonic"] is None
    assert r["kind"] == "display_only"
    assert all(e["value"] is None for e in r["endpoints"])
    assert [e["text"] for e in r["endpoints"]] == ["High pass", "Peaking"]


def test_classify_empty_strings_are_display_only():
    r = classify_param("Mystery", ["", "", ""])
    assert r["numeric"] is False
    assert r["monotonic"] is None
    assert r["kind"] == "display_only"


def test_classify_single_endpoint_cannot_prove_continuity():
    r = classify_param("Threshold [dB]", ["-6.0 dB"])
    assert r["numeric"] is True
    assert r["monotonic"] is None
    assert r["kind"] == "display_only"
    assert "linear_candidate" not in r


def test_classify_mixed_units_are_display_only():
    r = classify_param("Weird", ["880 Hz", "0.5 s"])
    assert r["numeric"] is False
    assert r["kind"] == "display_only"


def test_classify_non_monotonic_readings_are_display_only():
    r = classify_param("Level", ["50%", "80%", "20%"])
    assert r["numeric"] is True
    assert r["monotonic"] is False
    assert r["kind"] == "display_only"


def test_classify_flat_endpoints_are_not_bisectable():
    r = classify_param("Threshold [dB]", ["-6.0 dB", "-6.0 dB"])
    assert r["monotonic"] is False
    assert r["kind"] == "display_only"


def test_classify_unit_fallback_from_param_name():
    db = classify_param("Threshold [dB]", ["5", "20"])
    assert db["unit"] == "db"
    assert db["numeric"] is True and db["kind"] == "continuous"
    hz = classify_param("Cutoff (kHz)", ["1", "4"])
    assert hz["unit"] == "hz"
    assert hz["numeric"] is True
    ratio = classify_param("Ratio", ["3", "8"])
    assert ratio["unit"] == "ratio"
    bare = classify_param("Amount", ["3", "8"])
    assert bare["unit"] == "raw"


def test_classify_two_points_yield_only_untrusted_linear_metadata():
    two = classify_param("Gain", ["10", "20"])
    assert two["linear_candidate"] == {"slope": 10.0, "intercept": 10.0, "trusted_for_writes": False}
    three = classify_param("Gain", ["10", "15", "20"])
    assert "linear_candidate" not in three


def test_classify_rejects_bad_endpoint_counts():
    with pytest.raises(ValueError):
        classify_param("X", [])
    with pytest.raises(ValueError):
        classify_param("X", ["1", "2", "3", "4"])


# --- ADAPTERS content ---------------------------------------------------------


def test_adapters_cover_required_plugins_with_valid_specs():
    assert set(_REQUIRED_PLUGINS) <= set(ADAPTERS)
    for key, adapter in ADAPTERS.items():
        assert adapter["display"], key
        for pattern, spec in adapter["params"].items():
            assert pattern == pattern.casefold(), key
            assert spec["kind"] in _VALID_KINDS, (key, pattern)
            assert isinstance(spec["unit"], str), (key, pattern)
            if "tolerance" in spec:
                assert spec["tolerance"] > 0, (key, pattern)


def test_parametric_eq_band_type_note_documents_calibrated_positions():
    note = ADAPTERS["parametric eq 2"]["params"]["type"]["notes"]
    assert "High pass" in note and "3/7" in note
    assert "stepped" == ADAPTERS["parametric eq 2"]["params"]["type"]["kind"]


def test_limiter_ratio_entry_documents_both_display_shapes():
    note = ADAPTERS["limiter"]["params"]["ratio"]["notes"]
    assert "X:1" in note and "1:X" in note


# --- lookup -------------------------------------------------------------------


def test_lookup_prefers_the_longest_matching_pattern():
    got = lookup("Fruity Limiter", "Comp threshold")
    assert got == ADAPTERS["limiter"]["params"]["comp threshold"]
    assert got is not None and got["unit"] == "db"
    assert lookup("Parametric EQ 2", "Band 3 freq")["unit"] == "hz"
    assert lookup("Fruity Parametric EQ 2", "Band 1 type")["kind"] == "stepped"
    assert lookup("Fruity Reeverb 2", "Early reflection level")["unit"] == "%"


def test_lookup_returns_none_for_unknown_plugin_or_param():
    assert lookup("Serum", "Threshold") is None
    assert lookup("Fruity Limiter", "Harmony") is None
    assert lookup("", "Threshold") is None


# --- verify_target ------------------------------------------------------------


def test_verify_target_relative_tolerance_edge():
    # 1% of 6.0 dB is 0.06 dB, which dominates the 0.05 dB absolute default.
    assert verify_target("-6.06 dB", -6.0, "db") is True
    assert verify_target("-6.07 dB", -6.0, "db") is False


def test_verify_target_per_unit_absolutes():
    # Seconds: 0.003 absolute, not the 0.05 default.
    assert verify_target("0.052 s", 0.05, "s") is True
    assert verify_target("0.055 s", 0.05, "s") is False
    # Percent: 0.51 absolute.
    assert verify_target("35.5%", 35.0, "%") is True
    assert verify_target("36%", 35.0, "%") is False
    # Ratio compares the a/b quotient with a 0.051 absolute.
    assert verify_target("1:4", 0.25, "ratio") is True
    assert verify_target("1:8", 0.25, "ratio") is False


def test_verify_target_explicit_tolerance_overrides_the_absolute_part():
    assert verify_target("900 Hz", 880.0, "hz", tolerance=10.0) is False  # 20 > max(10, 8.8)
    assert verify_target("900 Hz", 880.0, "hz", tolerance=25.0) is True  # 20 <= 25
    assert verify_target("880 Hz", 880.0, "hz") is True


def test_verify_target_scales_ms_and_khz_to_canonical_units():
    assert verify_target("120 ms", 0.12, "s") is True
    assert verify_target("4.2 kHz", 4200.0, "hz") is True
    assert verify_target("120 ms", 120.0, "s") is False  # ms already scaled to seconds


def test_verify_target_refuses_unparseable_and_incompatible_displays():
    assert verify_target("880 Hz", 880.0, "db") is False
    assert verify_target("High pass", 1.0, "raw") is False
    assert verify_target("2:0", 2.0, "raw") is False  # zero-denominator note division
    assert verify_target("", 65.0, "raw") is False
    assert verify_target("-6 dB", float("inf"), "db") is False


def test_verify_target_reads_bare_displays_in_the_requested_unit():
    assert verify_target("65", 65.0, "raw") is True
    assert verify_target("65", 65.0, "%") is True


def test_verify_target_unitless_target_accepts_any_display_unit():
    # Mirrors the bridge: a unitless target compares the display's number as-is.
    assert verify_target("-6.0 dB", -6.0, "") is True
    assert verify_target("880 Hz", 880.0, "") is True


# --- stated invariant ---------------------------------------------------------


def test_module_docstring_states_the_bisection_invariant():
    doc = plugin_adapters.__doc__ or ""
    assert "adapters are fast paths only" in doc
    assert "falls back to bisection" in doc
