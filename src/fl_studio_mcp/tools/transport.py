"""Transport controls: play, stop, record, position, tempo, loop, signature."""

from __future__ import annotations

import sys
import time
from typing import Annotated, Any, Literal, Optional

from pydantic import Field

from .. import fl_windows
from ..bridge_client import get_client
from ._meta import ToolRegistrar


def _dialogs_soon(wait: float = 0.5) -> list[str]:
    """FL's open dialog titles, giving a just-triggered dialog `wait` s to appear."""
    if sys.platform not in ("win32", "darwin"):
        return []
    deadline = time.monotonic() + wait
    while True:
        titles = fl_windows.open_dialogs()
        if titles or time.monotonic() >= deadline:
            return titles
        time.sleep(0.05)


def register(tools: ToolRegistrar) -> None:
    @tools.write("Toggle Playback")
    def transport_play(
        allow_audio_recording: Annotated[bool, Field(strict=True, description="True only for explicitly authorized recording; ordinary playback refuses to start while Record is armed.")] = False,
    ) -> dict[str, Any]:
        """Start or toggle song/pattern playback in FL Studio (Play/Pause button).

        Check `transport_status` first if you need to avoid accidentally pausing an active
        transport, and use `transport_stop` to halt playback and reset the playhead.
        Switches focus away from plugins with their own transport (such as Edison) so the
        main FL Studio transport responds; raises a tool error if the bridge is offline.
        """
        return get_client().call("transport.start", allow_audio_recording=allow_audio_recording)

    @tools.write("Stop Playback", idempotent=True)
    def transport_stop() -> dict[str, Any]:
        """Stop FL Studio playback and return the playhead to the start or loop marker.

        Use instead of `transport_play` whenever you want guaranteed silence rather than a
        play/pause toggle; safe to call repeatedly when already stopped. Switches focus away
        from plugins that steal transport keys; raises a tool error if the bridge is offline.
        """
        return get_client().call("transport.stop")

    @tools.write("Toggle Recording")
    def transport_record(
        allow_audio_recording: Annotated[bool, Field(strict=True, description="True only when the user explicitly authorizes recording including possible audio capture. Disarming does not require this flag.")] = False,
    ) -> dict[str, Any]:
        """Toggle FL Studio's global record arm state on or off.

        Check `transport_status` before toggling and use `transport_set_recording_options`
        to configure precount, metronome, or loop-recording switches beforehand.
        Arming requires explicit recording intent; the filter cannot be read by the bridge.
        Arming may open FL Studio's modal "What would you like to record?" prompt, which
        blocks all further bridge edits until answered in FL; on Windows and macOS (with
        Accessibility granted), the response flags `record_prompt_open=True` with recovery guidance.
        """
        result = get_client().call("transport.record", allow_audio_recording=allow_audio_recording)
        if isinstance(result, dict) and fl_windows.RECORD_PROMPT_TITLE in _dialogs_soon():
            result["record_prompt_open"] = True
            result["hint"] = ("FL asks what to record. Answer it in FL (tick 'Don't show this "
                              "in the future' to skip it next time); edits fail until then.")
        return result

    @tools.read("Read Transport Status")
    def transport_status() -> dict[str, Any]:
        """Read current FL Studio playback and record state, playhead position, loop mode, and BPM.

        Use before starting/stopping playback, writing tempo-dependent notes, or verifying
        transport mutations; use `transport_song_length` for total song duration or
        `transport_recording_options` for metronome and precount switches. Read-only; raises
        a tool error if the bridge is offline.
        """
        return get_client().call("transport.status")

    @tools.write("Seek Playhead", idempotent=True)
    def transport_set_position(
        position: Annotated[
            float,
            Field(strict=True, ge=0, le=2147483647, allow_inf_nan=False, description="Nonnegative target offset from the start of the song or pattern in the chosen unit."),
        ],
        unit: Annotated[
            Literal["seconds", "bars", "ticks"],
            Field(description="Unit for `position`: 'bars' (default, 0-based bar offset using project meter), 'seconds', or 'ticks' (PPQ ticks)."),
        ] = "bars",
    ) -> dict[str, Any]:
        """Move FL Studio's playhead to an absolute position in bars, seconds, or ticks.

        Use for absolute seeking and auditioning sections; use `transport_jog` for small
        relative 16th-note nudges or `arrangement_jump_marker` to jump between timeline
        markers. Does not start playback and does not create an undo entry; returns the
        resulting position in bars.
        """
        return get_client().call("transport.setPosition", position=position, unit=unit)

    @tools.read("Read Song Length")
    def transport_song_length() -> dict[str, Any]:
        """Read total length of the current FL Studio song or active pattern across time units.

        Returns length in ticks, seconds, milliseconds, bars, and 16th-note steps. Use
        `transport_status` for current playhead position and playback state, or
        `pattern_list` for individual pattern step lengths. Read-only.
        """
        return get_client().call("transport.length")

    @tools.write("Select Song or Pattern Mode", idempotent=True)
    def transport_set_loop_mode(
        mode: Annotated[
            Literal["song", "pattern"],
            Field(description="Playback mode to activate: 'song' plays the Playlist timeline, 'pattern' loops the selected pattern."),
        ],
    ) -> dict[str, Any]:
        """Switch FL Studio between Song (Playlist) mode and Pattern loop mode.

        Use 'pattern' when auditioning channel-rack grooves or piano-roll edits on one
        pattern, and 'song' when checking full playlist arrangements or running
        `mixer_diagnose` over a song section. Idempotent; raises on invalid mode or offline bridge.
        """
        return get_client().call("transport.setLoopMode", mode=mode)

    @tools.write("Set Playback Speed", idempotent=True)
    def transport_set_playback_speed(
        speed: Annotated[
            float,
            Field(strict=True, ge=0.25, le=4, allow_inf_nan=False, description="Playback speed multiplier between 0.25 and 4.0, where 1.0 is normal speed."),
        ],
    ) -> dict[str, Any]:
        """Set FL Studio's temporary playback speed multiplier without changing project BPM.

        Use to audition fast passages slowly (e.g. 0.5) or skim long arrangements (e.g. 2.0);
        use `transport_set_tempo` to permanently change the project's BPM. Values outside
        0.25..4.0 are rejected.
        """
        return get_client().call("transport.setPlaybackSpeed", speed=speed)

    @tools.write("Set Project Tempo", idempotent=True)
    def transport_set_tempo(
        bpm: Annotated[
            float,
            Field(strict=True, ge=10, le=522, allow_inf_nan=False, description="Target BPM (10 to 522, rounded to the nearest thousandth)."),
        ],
    ) -> dict[str, Any]:
        """Set the FL Studio project tempo to an exact BPM value.

        Prefer this over `transport_tap_tempo` whenever a target BPM is known, and read
        `transport_status` afterward to verify. Records a proper undo entry via FL's REC
        event system. Invalid values are rejected; mismatched native readback is unresolved.
        """
        return get_client().call("transport.setTempo", bpm=bpm)

    @tools.write("Tap Project Tempo")
    def transport_tap_tempo() -> dict[str, Any]:
        """Send one tap-tempo pulse to FL Studio to interactively estimate project BPM.

        Requires repeated timed calls to establish a new tempo; use `transport_set_tempo`
        instead whenever you know the desired numeric BPM. Mutates live tempo once enough
        taps accumulate.
        """
        return get_client().call("transport.tapTempo")

    @tools.write("Set Project Time Signature", idempotent=True)
    def transport_set_time_signature(
        numerator: Annotated[
            int,
            Field(strict=True, ge=1, le=32, description="Beats per bar (integer 1..32)."),
        ],
        denominator: Annotated[
            Literal[1, 2, 4, 8, 16, 32],
            Field(description="Beat subdivision: one of 1, 2, 4, 8, 16, 32."),
        ],
    ) -> dict[str, Any]:
        """Set the FL Studio project's time signature numerator and denominator.

        Affects bar-to-tick conversions across `piano_roll_*`, `pattern_set_length`, and
        `arrangement_set_selection`. On FL versions where direct time-signature setters are
        restricted, returns `ok=False`. Even a dispatched write cannot prove both meter
        values through the native API; inspect them in FL Studio and reconcile locally
        before another mutation.
        """
        return get_client().call("transport.setTimeSignature", numerator=numerator, denominator=denominator)

    @tools.write("Toggle Metronome")
    def transport_toggle_metronome() -> dict[str, Any]:
        """Flip FL Studio's metronome click on or off without reading its prior state.

        Prefer `transport_set_recording_options(metronome=True/False)` when you want an
        explicit target state instead of blindly toggling, and check `transport_recording_options`
        to inspect the current switch. Does not affect project audio rendering.
        """
        return get_client().call("transport.toggleMetronome")

    @tools.write("Toggle Recording Countdown")
    def transport_toggle_countdown_before_recording() -> dict[str, Any]:
        """Flip FL Studio's countdown-before-recording (precount) switch on or off.

        Prefer `transport_set_recording_options(countdown=True/False)` to guarantee a
        specific state rather than blindly toggling, and inspect `transport_recording_options`
        first if unsure. Takes effect on the next recording pass.
        """
        return get_client().call("transport.toggleCountdownBeforeRec")

    @tools.read("Read Recording Options")
    def transport_recording_options() -> dict[str, Any]:
        """Read FL Studio's global recording toolbar switches (metronome, precount, loop record, step edit).

        Returns boolean states for `metronome`, `countdown` (precount), `wait_for_input`,
        `loop_record`, and `step_edit` (null where the running FL version lacks a getter;
        overdub has no getter in FL). Pair with `transport_set_recording_options` to change them.
        """
        return get_client().call("transport.recordingOptions")

    @tools.write("Set Recording Options")
    def transport_set_recording_options(
        metronome: Annotated[
            Optional[bool],
            Field(strict=True, description="Set metronome click on (True) or off (False); omit/None to leave unchanged."),
        ] = None,
        countdown: Annotated[
            Optional[bool],
            Field(strict=True, description="Set countdown before recording / precount on (True) or off (False); omit/None to leave unchanged."),
        ] = None,
        wait_for_input: Annotated[
            Optional[bool],
            Field(strict=True, description="Set wait-for-input-to-start-playing on (True) or off (False); omit/None to leave unchanged."),
        ] = None,
        loop_record: Annotated[
            Optional[bool],
            Field(strict=True, description="Set loop recording on (True) or off (False); omit/None to leave unchanged."),
        ] = None,
        step_edit: Annotated[
            Optional[bool],
            Field(strict=True, description="Set step-editing mode on (True) or off (False); omit/None to leave unchanged."),
        ] = None,
        toggle_overdub: Annotated[
            bool,
            Field(strict=True, description="Set True to flip blend-recording (overdub) mode; FL exposes no getter for overdub, so only toggling is supported."),
        ] = False,
    ) -> dict[str, Any]:
        """Explicitly enable or disable FL Studio's recording toolbar switches in one call.

        Prefer this over `transport_toggle_metronome` and
        `transport_toggle_countdown_before_recording` whenever you want deterministic on/off
        states; omit any parameter to keep its current value. Reports the requested new
        states because FL's getters lag until the callback completes.
        """
        return get_client().call(
            "transport.setRecordingOptions", metronome=metronome, countdown=countdown,
            wait_for_input=wait_for_input, loop_record=loop_record, step_edit=step_edit,
            toggle_overdub=toggle_overdub,
        )

    @tools.write("Nudge Playhead")
    def transport_jog(
        steps: Annotated[
            int,
            Field(strict=True, ge=-512, le=512,
                  description="Signed number of 16th-note steps to move the playhead (positive = forward, negative = backward; at most 512 per call)."),
        ],
    ) -> dict[str, Any]:
        """Shift FL Studio's playhead relative to its current position by 16th-note steps.

        Use for small relative nudges; use `transport_set_position` to jump to an exact bar,
        second, or tick offset, or `arrangement_jump_marker` to step between timeline markers.
        Clamped at the beginning of the song; does not create an undo entry.
        """
        return get_client().call("transport.jog", steps=steps)

    @tools.write("Control Step Edit Mode", idempotent=True)
    def transport_step_edit(
        enabled: Annotated[
            Optional[bool],
            Field(strict=True, description="Turn FL Studio's Step Edit mode on (True) or off (False); omit/None to read current state without toggling."),
        ] = None,
        passthrough_notes: Annotated[
            Optional[bool],
            Field(strict=True, description="When True, MIDI Note On/Off messages arriving on the fLMCP MIDI port pass through unhandled so FL records them at the Step Edit cursor (useful as an API-native macOS fallback); False swallows them on that port so they never reach FL; None keeps the current setting (the bridge starts out leaving notes to FL untouched). Applied even when FL can't report Step Edit state."),
        ] = None,
    ) -> dict[str, Any]:
        """Read or toggle FL Studio's Step Edit recording mode and configure MIDI note passthrough on the fLMCP bridge port.

        Pair with `ui_snap_mode` to choose the step division before feeding MIDI notes into the
        selected channel's Piano Roll without relying on UI menu automation. Returns `step_edit`,
        `changed`, and `passthrough_notes` (or a structured unsupported response on older FL APIs).
        """
        return get_client().call(
            "transport.stepEdit",
            enabled=enabled,
            passthrough_notes=passthrough_notes,
        )
