"""Pure planning helpers for qualified FL Studio preset navigation.

The FL plugins module exposes ``getPresetCount``, ``nextPreset`` and
``prevPreset`` -- but no current-preset-index getter and no ``setPreset`` on
API 45. Loading a specific preset therefore means stepping ``prev``/``next``
a computed number of times from a KNOWN anchor position and verifying the
result by parameter fingerprint instead of by index. Everything here is pure
logic over data passed in: no I/O, no logging, no bridge imports.

LIVE-PROVEN END-OF-LIST BEHAVIOR (2026-12-21, Fruity Delay 3, count 10, FL
26.2.1 build 5875): ``prevPreset`` x ``count`` from an unknown position left
all 26 parameters unchanged -- preset stepping WRAPS, it does not clamp.
Under a true wrap no sequence of relative steps can reach an absolute anchor
from an unknown position, so the anchor MUST come from outside: a freshly
loaded plugin sits on its init state (for Delay 3 the preset named
"Default"), and the caller supplies that index here. Plans are then exact
modular arithmetic, not guesses.

The CALLER owns the destructive-action protocol:

(a) save an undo checkpoint BEFORE stepping, because preset loads overwrite
    the current tweaks;
(b) dispatch ONE action per callback and verify afterwards by comparing
    parameter fingerprints (``fingerprint`` + ``preset_changed``) -- the
    current preset index is unreadable, so fingerprint movement is the only
    evidence a preset actually loaded;
(c) treat first contact with a plugin's preset list as potentially
    dialog-raising; some plugins open a confirmation or browser dialog the
    first time their preset list is navigated.
"""

from __future__ import annotations


def plan_navigation(count: int, target_index: int, current_index: int) -> list[tuple[str, int]]:
    """Build the collapsed prev/next step plan from a KNOWN anchor position.

    ``current_index`` is the preset the plugin is on right now -- for the
    qualified flow this is the index of the init preset ("Default") in the
    enumerated names, immediately after a fresh ``mixer_load_effect``. The
    plan takes the shortest way around the wrap:

    * ``delta = (target - current) mod count``; ``delta <= count - delta``
      means ``("next", delta)``, otherwise ``("prev", count - delta)``;
    * ``delta == 0`` yields an empty plan (already on the target -- still
      verify by fingerprint, and report honestly that nothing moved).

    Raises:
        ValueError: if ``count < 1`` or either index is outside ``[0, count)``.
    """
    if count < 1:
        raise ValueError(f"count must be >= 1, got {count}")
    for name, index in (("target_index", target_index), ("current_index", current_index)):
        if not 0 <= index < count:
            raise ValueError(f"{name} must be in [0, {count - 1}] for count={count}, got {index}")
    delta = (target_index - current_index) % count
    if delta == 0:
        return []
    if delta <= count - delta:
        return [("next", delta)]
    return [("prev", count - delta)]


def find_preset_index(names: list[str], wanted: str, *, casefold: bool = True) -> int:
    """Return the index of ``wanted`` within the enumerated preset ``names``.

    Matching is exact first; with ``casefold=True`` (the default) a
    casefold-exact match is accepted when no exact-case match exists, first
    match winning. Raises ``ValueError`` naming ``wanted`` and showing at most
    5 available names -- never the whole list -- when nothing matches or when
    ``names`` is empty.
    """
    if not names:
        raise ValueError(f"cannot locate preset {wanted!r}: no preset names available")
    try:
        return names.index(wanted)
    except ValueError:
        pass
    if casefold:
        folded = wanted.casefold()
        for index, name in enumerate(names):
            if name.casefold() == folded:
                return index
    preview = ", ".join(repr(name) for name in names[:5])
    suffix = "" if len(names) <= 5 else f" (first 5 of {len(names)})"
    raise ValueError(f"preset {wanted!r} not found; available presets: {preview}{suffix}")


def fingerprint(params: list[tuple[int, float]]) -> list[tuple[int, float]]:
    """Return the normalized, sorted fingerprint of ``(param, value)`` pairs.

    Values are rounded to 4 decimals for stable comparison and negative zero
    is normalized to ``0.0``; entries are sorted by ``(param, value)`` so
    snapshot ordering never affects equality. The input list is not mutated
    and duplicate ``param`` ids are preserved.
    """
    return sorted((param, round(float(value), 4) + 0.0) for param, value in params)


def preset_changed(
    before: list[tuple[int, float]],
    after: list[tuple[int, float]],
    *,
    min_delta: float = 0.01,
) -> bool:
    """Return True when at least one param moved by ``>= min_delta``.

    Params are matched by id; a param present in only one snapshot counts as
    changed. Values are compared exactly as given -- pass ``fingerprint()``
    output when float noise must be stabilized first. This comparison is the
    qualified evidence that a preset actually loaded, since the current preset
    index is unreadable on API 45.
    """
    before_map = dict(before)
    after_map = dict(after)
    for param in before_map.keys() | after_map.keys():
        if param not in before_map or param not in after_map:
            return True
        if abs(after_map[param] - before_map[param]) >= min_delta:
            return True
    return False


def describe_plan(count: int, target_index: int, current_index: int,
                  names: list[str] | None = None) -> str:
    """Render the plan as a one-line log summary, e.g.::

        load preset 0/10 'Bandpass' from anchor 2/10 'Default': prev x2

    Renders exactly the plan :func:`plan_navigation` builds (same validation,
    same shortest-wrap rule), so invalid arguments raise ``ValueError`` the
    same way. Names are quoted when ``names`` is given and the indices resolve
    within it; otherwise the line omits them.
    """
    steps = plan_navigation(count, target_index, current_index)
    label = f"load preset {target_index}/{count}"
    if names is not None and 0 <= target_index < len(names):
        label += f" {names[target_index]!r}"
    label += f" from anchor {current_index}/{count}"
    if names is not None and 0 <= current_index < len(names):
        label += f" {names[current_index]!r}"
    rendered = ", ".join(f"{direction} x{times}" for direction, times in steps) or \
        "already on target (empty plan)"
    return f"{label}: {rendered}"
