"""Per-plugin parameter adapters for FL Studio stock plugins.

FL's ``plugins`` API exposes no unit metadata, no formulas and no ranges. The
only unit oracles are the trailing bracket labels in ``getParamName`` (for
example ``"[dB]"`` or ``"(kHz)"``) and the display text of
``getParamValueString`` (for example ``"-6.0 dB"``, ``"880 Hz"``, ``"62%"``,
``"1:4"``). This module turns those display strings into structured facts.

Invariant: adapters are fast paths only; every write verifies against the
plugin's own display string and falls back to bisection (the bridge's
one-callback ``plugins.setParamValue`` bisection). Unknown plugins get no
adapter (``lookup`` returns ``None``) and the caller must fall back to that
same bisection, which needs no adapter knowledge at all.

Classification never guesses a formula from two points. With exactly two
numeric endpoints ``classify_param`` records a ``linear_candidate`` as
metadata with ``trusted_for_writes: False``; it is never used to compute
write positions. ``kind`` is ``"continuous"`` only when every endpoint string
parses numerically in the same unit and the readings are monotonic; anything
else (non-numeric text, mixed units, empty strings, flat or unordered
readings, a single endpoint) classifies as ``"display_only"``. ``"stepped"``
and ``"text"`` are reserved for curated ``ADAPTERS`` knowledge: endpoint
samples alone cannot prove a parameter is stepped.

This module is pure: it never imports the bridge and never talks to FL.
"""

from __future__ import annotations

import math
import re
from typing import TypedDict

__all__ = [
    "ADAPTERS",
    "Adapter",
    "AdapterFull",
    "EndpointReading",
    "LinearCandidate",
    "ParamClassification",
    "ParamSpec",
    "ParamSpecFull",
    "classify_param",
    "lookup",
    "normalize_plugin_name",
    "verify_target",
]

# Mirrors the bridge's per-unit table (device_FLStudioMCP._close_enough): in
# seconds a 0.05 absolute would accept a 0 ms attack in place of a 50 ms one.
_RELATIVE_TOLERANCE = 0.01
_DEFAULT_ABSOLUTE_TOLERANCE = 0.05
_UNIT_ABSOLUTE_TOLERANCE = {"s": 0.003, "%": 0.51, "ratio": 0.051}

# Canonical display units, mirroring the bridge's _UNIT_BASE: kHz readings
# scale to hz, ms readings scale to s, unknown suffixes keep their own
# lowercased name. Bare numbers (no unit suffix) canonically read "raw".
_UNIT_CANONICAL: dict[str, tuple[str, float]] = {
    "hz": ("hz", 1.0),
    "khz": ("hz", 1000.0),
    "db": ("db", 1.0),
    "dbfs": ("db", 1.0),
    "ms": ("s", 0.001),
    "s": ("s", 1.0),
    "sec": ("s", 1.0),
    "secs": ("s", 1.0),
    "seconds": ("s", 1.0),
    "%": ("%", 1.0),
    "st": ("st", 1.0),
    "semitone": ("st", 1.0),
    "semitones": ("st", 1.0),
    "ct": ("cents", 1.0),
    "cent": ("cents", 1.0),
    "cents": ("cents", 1.0),
    "ratio": ("ratio", 1.0),
}

# Ratio-shaped displays ("1:4", "8:1", Delay 3's "2:0"). Unsigned, like the
# bridge's _RATIO_RE.
_RATIO_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*:\s*(\d+(?:\.\d+)?)\s*$")
# A number with an optional lowercase unit suffix, like the bridge's _AMOUNT_RE.
_AMOUNT_RE = re.compile(r"([-+]?(?:inf|\d+(?:\.\d*)?|\.\d+))\s*([a-z%]*)")
# Trailing bracket unit label on a parameter name, like the bridge's _PARAM_UNIT_RE.
_PARAM_UNIT_RE = re.compile(r"[\[(]\s*([a-z%]+)\s*[\])]\s*$", re.IGNORECASE)
_X64_SUFFIX_RE = re.compile(r"(?:_x64|\(x64\))$", re.IGNORECASE)
_FRUITY_PREFIX = "fruity "

# Display strings are sampled at these normalized positions.
_ENDPOINT_POSITIONS: dict[int, tuple[float, ...]] = {1: (0.0,), 2: (0.0, 1.0), 3: (0.0, 0.5, 1.0)}


class EndpointReading(TypedDict):
    """One sampled display string and its parsed meaning."""

    position: float
    text: str
    value: float | None
    unit: str


class LinearCandidate(TypedDict):
    """Metadata from two points. NEVER trusted for computing write positions."""

    slope: float
    intercept: float
    trusted_for_writes: bool


class ParamClassification(TypedDict):
    """Result of :func:`classify_param`."""

    unit: str
    numeric: bool
    monotonic: bool | None
    kind: str
    endpoints: list[EndpointReading]


class ClassifiedParam(ParamClassification, total=False):
    """Classification with the optional two-point linear metadata."""

    linear_candidate: LinearCandidate


class ParamSpec(TypedDict):
    """Required fields of an adapter parameter entry."""

    unit: str
    kind: str


class ParamSpecFull(ParamSpec, total=False):
    """Adapter parameter entry with optional overrides and knowledge notes."""

    tolerance: float
    notes: str


class Adapter(TypedDict):
    """Required fields of a plugin adapter."""

    display: str
    params: dict[str, ParamSpecFull]


class AdapterFull(Adapter, total=False):
    """Plugin adapter with optional adapter-level notes."""

    notes: str


def normalize_plugin_name(name: str) -> str:
    """Normalize a plugin name into the ``ADAPTERS`` key space.

    Casefolds, strips a trailing ``_x64`` / ``(x64)`` marker, strips one
    leading ``fruity `` prefix and collapses whitespace, so "Fruity Parametric
    EQ 2" and "Parametric EQ 2" both become "parametric eq 2".
    """
    s = " ".join(str(name or "").split()).casefold()
    s = _X64_SUFFIX_RE.sub("", s).strip()
    if s.startswith(_FRUITY_PREFIX):
        s = s[len(_FRUITY_PREFIX):].strip()
    return " ".join(s.split())


def _parse_display(text: object) -> tuple[float, str] | None:
    """Parse one FL display string into a canonical ``(value, unit)`` pair.

    "-6.0 dB" -> (-6.0, "db"), "4.2 kHz" -> (4200.0, "hz"), "120 ms" ->
    (0.12, "s"), "62%" -> (62.0, "%"), "1:4" -> (0.25, "ratio"), "+3 st" ->
    (3.0, "st"), "50 ct" -> (50.0, "cents"), "65" -> (65.0, "raw"). Unknown
    suffixes keep their own lowercased name ("2 ratio" -> (2.0, "ratio")).

    Returns ``None`` for text without a usable number: "High pass", "Off",
    "" and ratio-shaped strings with a zero denominator (Delay 3's synced
    "2:0" note divisions) all parse as ``None``.
    """
    if text is None:
        return None
    s = str(text).strip().lower()
    s = s.replace("\u2212", "-").replace("\u221e", "inf").replace(",", ".")
    ratio = _RATIO_RE.match(s)
    if ratio:
        left, right = (float(part) for part in ratio.groups())
        return (left / right, "ratio") if right else None
    m = _AMOUNT_RE.search(s)
    if not m:
        return None
    num, suffix = m.group(1), m.group(2)
    if "inf" in num:
        value = float("-inf") if num.startswith("-") else float("inf")
    else:
        value = float(num)
    base, scale = _UNIT_CANONICAL.get(suffix, (suffix, 1.0)) if suffix else ("raw", 1.0)
    return value * scale, base


def _unit_from_param_name(name: str) -> str:
    """Canonical unit hinted by a parameter name: "Threshold [dB]" -> "db",
    "Cutoff (kHz)" -> "hz", any standalone "ratio" word -> "ratio", else "".
    Unlike the bridge's raw ``_param_display_unit`` result, bracket units are
    canonicalized (kHz reads "hz")."""
    label = str(name or "")
    m = _PARAM_UNIT_RE.search(label)
    if m:
        return _UNIT_CANONICAL.get(m.group(1).lower(), ("", 1.0))[0]
    return "ratio" if re.search(r"\bratio\b", label, re.IGNORECASE) else ""


def classify_param(name: str, value_strings: list[str]) -> ClassifiedParam:
    """Classify a parameter from its name and the display strings read at the
    normalized endpoints 0, 0.5 and 1 (the caller supplies 1-3 strings).

    Returns ``{"unit", "numeric", "monotonic", "kind", "endpoints"}`` plus
    ``"linear_candidate"`` when exactly two strings were given and both parse
    in one unit (metadata only, ``trusted_for_writes: False``). ``unit`` is
    the canonical unit of the readings ("db", "hz", "%", "s", "ratio", "st",
    "cents", "raw" for bare numbers, "" when unknown); the parameter name's
    trailing bracket label and a "ratio" word are the fallback for bare
    numeric readings. ``monotonic`` is ``None`` with fewer than two parsed
    readings, ``False`` when readings are flat or unordered (the bridge
    refuses to bisect flat endpoints) and ``True`` when they are ordered.
    ``kind`` is "continuous" only for numeric, same-unit, monotonic readings;
    everything else is "display_only".
    """
    strings = list(value_strings)
    if not 1 <= len(strings) <= 3:
        raise ValueError("value_strings must hold 1-3 endpoint readings, got %d" % len(strings))
    positions = _ENDPOINT_POSITIONS[len(strings)]
    fallback_unit = _unit_from_param_name(name)
    parsed = [_parse_display(s) for s in strings]
    readings: list[EndpointReading] = []
    for pos, text, got in zip(positions, strings, parsed):
        readings.append({
            "position": pos,
            "text": str(text),
            "value": got[0] if got else None,
            "unit": got[1] if got else "",
        })
    result: ClassifiedParam = {
        "unit": fallback_unit,
        "numeric": False,
        "monotonic": None,
        "kind": "display_only",
        "endpoints": readings,
    }
    if not all(got is not None for got in parsed):
        return result
    units = {got[1] for got in parsed if got is not None}
    if len(units) != 1:
        # Mixed units ("880 Hz" next to "0.5 s") have no single numeric reading.
        return result
    common_unit = units.pop()
    values = [got[0] for got in parsed if got is not None]
    result["numeric"] = True
    result["unit"] = common_unit if common_unit != "raw" else (fallback_unit or "raw")
    if len(values) == 1:
        result["monotonic"] = None
    else:
        increasing = all(a <= b for a, b in zip(values, values[1:]))
        decreasing = all(a >= b for a, b in zip(values, values[1:]))
        flat = all(v == values[0] for v in values)
        result["monotonic"] = (increasing or decreasing) and not flat
    result["kind"] = "continuous" if result["monotonic"] else "display_only"
    if len(strings) == 2:
        # Two points never prove a formula; recorded as untrusted metadata only.
        result["linear_candidate"] = {
            "slope": values[1] - values[0],
            "intercept": values[0],
            "trusted_for_writes": False,
        }
    return result


# Curated per-plugin knowledge, keyed by :func:`normalize_plugin_name`.
# Patterns are lowercase substrings of param names; ``lookup`` picks the
# longest match. Unknown plugins and parameters have no entry here, and the
# caller falls back to bisection. Units are canonical ("hz", "db", "s", "%",
# "ratio", "raw"); "kind" uses the classification vocabulary. Facts come from
# the FL 26.1.7 display calibration in fx_chains.py and fx_intents.py.
ADAPTERS: dict[str, AdapterFull] = {
    "parametric eq 2": {
        "display": "Fruity Parametric EQ 2",
        "params": {
            "type": {
                "unit": "",
                "kind": "stepped",
                "notes": "Band-type knob is stepped: set the exact normalized position, never "
                         "interpolate. Calibrated positions: 3/7 -> 'High pass', 1/7 -> 'Low pass', "
                         "5/7 -> 'Low shelf', 6/7 -> 'Peaking', 1.0 -> 'High shelf'.",
            },
            "order": {
                "unit": "",
                "kind": "stepped",
                "notes": "Filter order switch: position 0.5 reads '2'.",
            },
            "freq": {
                "unit": "hz",
                "kind": "continuous",
                "notes": "EQ frequency is nonlinear in normalized position; trust only the "
                         "plugin's own display string, never a two-point fit.",
            },
            "level": {"unit": "db", "kind": "continuous"},
        },
    },
    "limiter": {
        "display": "Fruity Limiter",
        "params": {
            "comp threshold": {"unit": "db", "kind": "continuous", "notes": "Compression stage threshold."},
            "threshold": {"unit": "db", "kind": "continuous"},
            "ceiling": {"unit": "db", "kind": "continuous", "notes": "Limiter output ceiling ('Limiter ceiling')."},
            "ratio": {
                "unit": "ratio",
                "kind": "continuous",
                "notes": "Compression reads 'X:1', expansion reads '1:X'; compare the a/b quotient.",
            },
            "attack": {"unit": "s", "kind": "continuous"},
            "release": {"unit": "s", "kind": "continuous"},
            "gain": {"unit": "db", "kind": "continuous"},
        },
    },
    "compressor": {
        "display": "Fruity Compressor",
        "params": {
            "threshold": {"unit": "db", "kind": "continuous"},
            "ratio": {"unit": "ratio", "kind": "continuous"},
            "attack": {"unit": "s", "kind": "continuous"},
            "release": {"unit": "s", "kind": "continuous"},
        },
    },
    "reeverb 2": {
        "display": "Fruity Reeverb 2",
        "params": {
            "decay": {"unit": "s", "kind": "continuous", "notes": "'Decay time' reads like '1.4 sec'."},
            "predelay": {"unit": "s", "kind": "continuous"},
            "room size": {
                "unit": "raw",
                "kind": "continuous",
                "notes": "Reads as a plain number; targets are written as bare numbers.",
            },
            "dry": {"unit": "%", "kind": "continuous"},
            "wet": {"unit": "%", "kind": "continuous"},
            "early reflection": {"unit": "%", "kind": "continuous"},
            "low cut": {
                "unit": "hz",
                "kind": "display_only",
                "notes": "Display lags the knob: write calibrated positions, never interpolate. "
                         "Position 161/2981 reads '180 Hz'.",
            },
            "high cut": {
                "unit": "hz",
                "kind": "display_only",
                "notes": "Display lags the knob: write calibrated positions, never interpolate. "
                         "Position 60/216 reads '6500 Hz'.",
            },
        },
    },
    "delay 3": {
        "display": "Fruity Delay 3",
        "params": {
            "tempo sync": {
                "unit": "",
                "kind": "stepped",
                "notes": "Two-state switch: position 0.0 reads 'Off', 1.0 reads 'On'.",
            },
            "time": {
                "unit": "s",
                "kind": "display_only",
                "notes": "Display quantizes: free time reads like '105.7 ms' (calibrated position "
                         "0.4380704), synced time reads note divisions like '2:0' (position 95/767), "
                         "which is not a number. Set calibrated positions, never interpolate.",
            },
            "feedback": {"unit": "%", "kind": "continuous", "notes": "'Feedback level' reads as a percentage."},
            "wet": {"unit": "%", "kind": "continuous", "notes": "'Output wet' and 'Input wet' read as percentages."},
            "dry": {"unit": "%", "kind": "continuous", "notes": "'Output dry' reads as a percentage."},
        },
    },
    "convolver": {
        "display": "Fruity Convolver",
        "params": {
            "wet": {"unit": "%", "kind": "continuous"},
            "dry": {"unit": "%", "kind": "continuous"},
            "mix": {"unit": "%", "kind": "continuous"},
        },
    },
    "soft clipper": {
        "display": "Fruity Soft Clipper",
        "params": {
            "threshold": {"unit": "db", "kind": "continuous"},
            "post gain": {"unit": "%", "kind": "continuous", "notes": "'Post gain' reads as a percentage."},
        },
    },
    "stereo enhancer": {
        "display": "Fruity Stereo Enhancer",
        "params": {
            "stereo separation": {
                "unit": "%",
                "kind": "display_only",
                "notes": "Reads 'N% separated' below center and 'N% merged' above it, so the shown "
                         "percentage is not the knob position. Calibrated: separated pct -> "
                         "0.5 - 0.5*pct/100, merged pct -> 0.5 + 0.5*pct/100.",
            },
        },
    },
    "3x osc": {
        "display": "3x Osc",
        "notes": "No verified parameter knowledge yet; the caller falls back to bisection.",
        "params": {},
    },
}


def lookup(plugin_name: str, param_name: str) -> ParamSpecFull | None:
    """Match a parameter against an adapter's lowercase substring patterns.

    Both names are normalized/casefolded first; the most specific (longest)
    matching pattern wins and a shallow copy of its entry is returned. Unknown
    plugins and unmatched parameters return ``None`` so the caller falls back
    to bisection.
    """
    adapter = ADAPTERS.get(normalize_plugin_name(plugin_name))
    if adapter is None:
        return None
    low = str(param_name or "").strip().casefold()
    matches = [(len(pattern), pattern) for pattern in adapter["params"] if pattern in low]
    if not matches:
        return None
    best_pattern = max(matches)[1]
    return dict(adapter["params"][best_pattern])


def verify_target(display_string: str, target_value: float, unit: str,
                  tolerance: float | None = None) -> bool:
    """Decide whether a plugin display string verifies a real-unit write target.

    Parses the display string with the same rules as :func:`classify_param`
    and accepts it when the canonical unit is compatible with ``unit`` and the
    absolute difference is within ``max(absolute, 1% of the target)``. The
    absolute default mirrors the bridge per unit: 0.003 s, 0.51 %, 0.051
    ratio, 0.05 otherwise; ``tolerance`` overrides only the absolute part.
    Displays with an explicit unit must match canonically ("4.2 kHz" verifies
    unit "hz" against target 4200.0, "120 ms" verifies unit "s" against
    0.12); a bare numeric display is read in the requested unit, mirroring
    the bridge's param-name fallback (callers should pass the unit resolved
    from the parameter name), and a unitless target ("") accepts any display
    unit, mirroring the bridge's unitless-target comparison. Unparseable
    displays, unit-incompatible displays and non-finite targets never verify.
    """
    target = float(target_value)
    if not math.isfinite(target):
        return False
    parsed = _parse_display(display_string)
    if parsed is None:
        return False
    value, actual_unit = parsed
    requested = (unit or "").strip().casefold()
    requested_unit = _UNIT_CANONICAL.get(requested, (requested, 1.0))[0] if requested else ""
    if actual_unit != "raw" and requested_unit and actual_unit != requested_unit:
        return False
    if tolerance is not None:
        absolute = float(tolerance)
    else:
        absolute = _UNIT_ABSOLUTE_TOLERANCE.get(requested_unit, _DEFAULT_ABSOLUTE_TOLERANCE)
    return abs(value - target) <= max(absolute, abs(target) * _RELATIVE_TOLERANCE)
