"""Arrangement management (multi-arrangement projects)."""

from __future__ import annotations

from typing import Annotated, Any

from pydantic import Field

from ..bridge_client import get_client
from ..protocol import RPCError
from ._meta import ToolRegistrar


_MAX_TICK = 2_147_483_647
_TICK = Annotated[int, Field(strict=True, ge=0, le=_MAX_TICK,
                             description="Absolute 0-based Playlist tick in the project timebase.")]


def _selection_status(client) -> dict[str, Any]:
    result = client.call("arrangement.selectionStatus")
    if (not isinstance(result, dict) or type(result.get("active")) is not bool
            or type(result.get("can_set")) is not bool
            or any(type(result.get(key)) is not int for key in ("start_tick", "end_tick", "ticks_per_bar"))
            or result["ticks_per_bar"] <= 0
            or (result["active"] and not 0 <= result["start_tick"] < result["end_tick"] <= _MAX_TICK)):
        raise RPCError("arrangement.selectionStatus", "Invalid native selection readback")
    return result


def register(tools: ToolRegistrar) -> None:
    @tools.read("Read Playlist Timeline Selection")
    def arrangement_selection_status() -> dict[str, Any]:
        """Read active Playlist selection bounds in absolute ticks and the current ticks per bar.

        This reads the Playlist, not the Piano Roll editor. Inactive endpoints may be -1.
        The can_set flag indicates whether the native range setter and clearer are available.
        """
        return _selection_status(get_client())

    @tools.write("Select Playlist Tick Range", idempotent=True)
    def arrangement_set_selection_ticks(start_tick: _TICK, end_tick: _TICK) -> dict[str, Any]:
        """Set a nonempty Playlist loop range using exact project ticks, without bar rounding.

        Read arrangement_selection_status first for the current timebase and selection.
        Read back the actual native range; a mismatch is an error, not a verified edit.
        """
        if type(start_tick) is not int or type(end_tick) is not int or not 0 <= start_tick < end_tick <= _MAX_TICK:
            raise ValueError("Selection requires 0 <= start_tick < end_tick <= 2147483647")
        client = get_client()
        if not _selection_status(client)["can_set"]:
            raise RPCError("arrangement.setSelection", "Native Playlist selection is unavailable")
        result = client.call("arrangement.setSelection", start_tick=start_tick, end_tick=end_tick)
        if (not isinstance(result, dict) or result.get("ok") is False):
            raise RPCError("arrangement.setSelection", "Native Playlist selection was rejected")
        observed = _selection_status(client)
        if (not observed["active"] or observed["start_tick"] != start_tick
                or observed["end_tick"] != end_tick):
            raise RPCError("arrangement.setSelection", "Native selection readback mismatch; inspect before retrying")
        return {**observed, "verified": True}

    @tools.write("Select Playlist Section", idempotent=True)
    def arrangement_set_selection(
        start_bar: Annotated[
            float,
            Field(description="1-based inclusive start bar on the Playlist timeline (e.g. 1.0 = beginning of bar 1, 9.0 = bar 9)."),
        ],
        end_bar: Annotated[
            float,
            Field(description="1-based exclusive end bar on the Playlist timeline (must be greater than `start_bar`, e.g. 17.0 selects bars 9–16)."),
        ],
    ) -> dict[str, Any]:
        """Select a 1-based bar range `[start_bar, end_bar)` on FL Studio's Playlist timeline.

        Use to loop a specific chorus/verse for playback, `mixer_diagnose`, or
        `mixer_peak_watch`; call `arrangement_clear_selection` afterward to remove the
        timeline selection. Converts bars using the project's current time signature; raises
        if `end_bar <= start_bar`.
        """
        return get_client().call("arrangement.setSelection", start_bar=start_bar, end_bar=end_bar)

    @tools.write("Clear Playlist Selection", idempotent=True)
    def arrangement_clear_selection() -> dict[str, Any]:
        """Remove the active Playlist timeline loop selection in FL Studio.

        Use after auditioning or diagnosing a bar range set with `arrangement_set_selection`
        so playback returns to the full song. Idempotent and safe when no selection is active.
        """
        return get_client().call("arrangement.clearSelection")

    @tools.read("Current Arrangement")
    def arrangement_current() -> dict[str, Any]:
        """Read the active Playlist arrangement index and display name in FL Studio.

        Use in multi-arrangement projects to verify which arrangement is open before
        diagnosing, marking, or seeking; FL Studio's public scripting API cannot enumerate
        or switch inactive arrangements (use `project_inspect_flp` offline on a saved `.flp`
        to list all arrangements). Read-only.
        """
        return get_client().call("arrangement.current")

    @tools.read("List Arrangements")
    def arrangement_list() -> dict[str, Any]:
        """Return the current arrangement status placeholder (FL's live scripting API cannot enumerate arrangements).

        Hidden from default toolsets (`unsupported` preset only); use `arrangement_current`
        for live state or `project_inspect_flp` on a saved `.flp` file to inspect all
        arrangements offline.
        """
        return get_client().call("arrangement.list")

    @tools.write("Select Arrangement", idempotent=True)
    def arrangement_select(
        index: Annotated[
            int,
            Field(description="0-based arrangement index requested (FL's public scripting API requires switching arrangements manually in the UI)."),
        ],
    ) -> dict[str, Any]:
        """Request switching the active Playlist arrangement (unsupported by FL's public live API).

        Hidden from default toolsets (`unsupported` preset only); returns a structured
        limitation notice instructing the user to switch arrangements in FL Studio's Playlist header.
        """
        return get_client().call("arrangement.select", index=index)

    @tools.write("Jump to Timeline Marker")
    def arrangement_jump_marker(
        direction: Annotated[
            int,
            Field(description="Marker navigation direction: +1 jumps to the next timeline marker, -1 jumps to the previous marker."),
        ] = 1,
    ) -> dict[str, Any]:
        """Move FL Studio's playhead to the next (+1) or previous (-1) Playlist timeline marker.

        Use with `playlist_list_markers` (FL exposes marker names in order but not their
        bar positions); use `transport_set_position` to jump to an exact bar or second, or
        `transport_jog` for 16th-note nudges.
        """
        return get_client().call("arrangement.jumpMarker", direction=direction)

    @tools.read("Read Arrangement Playback Time")
    def arrangement_play_time() -> dict[str, Any]:
        """Read the active arrangement's current playhead time in ticks, bars, and seconds.

        Use when inspecting timeline position relative to arrangements and markers; use
        `transport_status` if you also need playing/recording state, loop mode, and BPM.
        Read-only.
        """
        return get_client().call("arrangement.playTime")
