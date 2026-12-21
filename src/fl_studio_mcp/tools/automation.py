"""Live automation tool contracts with FL-side recording filter enforcement."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import Field

from ..bridge_client import get_client
from ._meta import ToolRegistrar

_PointsNormDesc = (
    "Ordered list of automation breakpoints `{time_bars: float, value: float}` where "
    "`time_bars` counts from playback start (>= 0) and `value` is normalized 0.0..1.0."
)
_PointsPanDesc = (
    "Ordered list of automation breakpoints `{time_bars: float, value: float}` where "
    "`time_bars` counts from playback start (>= 0) and `value` spans -1.0 (left) to +1.0 (right)."
)


def register(tools: ToolRegistrar) -> None:
    @tools.write("Record Tempo Automation", destructive=True)
    def automation_record_tempo(
        points: Annotated[
            list[dict],
            Field(description="Ordered list of `{time_bars: float, bpm: float}` breakpoints (time offset from playback start in bars, target tempo in BPM)."),
        ],
    ) -> dict[str, Any]:
        """Request live tempo automation across the given `{time_bars, bpm}` points.

        Currently blocked before arming because the bridge cannot verify FL's automation-only
        recording filter. Use `transport_set_tempo` for a static project BPM.
        """
        return get_client().call("automation.recordTempo", points=points)

    @tools.write("Record Channel Volume Automation", destructive=True)
    def automation_record_channel_volume(
        channel: Annotated[
            int,
            Field(description="0-based global Channel Rack index whose volume knob will be automated."),
        ],
        points: Annotated[list[dict], Field(description=_PointsNormDesc)],
    ) -> dict[str, Any]:
        """Request live pre-mixer volume automation (0.0..1.0) for a Channel Rack instrument.

        Currently blocked before arming because the bridge cannot verify FL's automation-only
        recording filter. Use `channel_set_volume` for a static channel level.
        """
        return get_client().call("automation.recordChannelVolume", channel=channel, points=points)

    @tools.write("Record Channel Pan Automation", destructive=True)
    def automation_record_channel_pan(
        channel: Annotated[
            int,
            Field(description="0-based global Channel Rack index whose stereo pan knob will be automated."),
        ],
        points: Annotated[list[dict], Field(description=_PointsPanDesc)],
    ) -> dict[str, Any]:
        """Request live stereo pan automation (-1.0 left to +1.0 right) for a Channel Rack instrument.

        Currently blocked before arming because the bridge cannot verify FL's automation-only
        recording filter. Use `channel_set_pan` for a fixed position.
        """
        return get_client().call("automation.recordChannelPan", channel=channel, points=points)

    @tools.write("Record Mixer Volume Automation", destructive=True)
    def automation_record_mixer_volume(
        track: Annotated[
            int,
            Field(description="Mixer track index whose fader will be automated (0 = Master, 1..N = insert tracks)."),
        ],
        points: Annotated[list[dict], Field(description=_PointsNormDesc)],
    ) -> dict[str, Any]:
        """Request live Mixer fader automation (0.0..1.0, where 0.8 is 0 dB).

        Currently blocked before arming because the bridge cannot verify FL's automation-only
        recording filter. Use `mixer_set_volume_db` for a static fader level.
        """
        return get_client().call("automation.recordMixerVolume", track=track, points=points)

    @tools.write("Record Plugin Parameter Automation", destructive=True)
    def automation_record_plugin_param(
        channel: Annotated[
            int,
            Field(description="0-based global Channel Rack index when `location='channel'`, or Mixer track index (0 = Master, 1..N) when `location='mixer'`."),
        ],
        param: Annotated[
            int,
            Field(description="0-based automatable plugin parameter index (resolve via `plugin_find_param` or `plugin_params`)."),
        ],
        points: Annotated[list[dict], Field(description=_PointsNormDesc)],
        slot: Annotated[
            int,
            Field(description="0-based Mixer FX slot index (see `mixer_fx_slots`) when `location='mixer'`; keep -1 when `location='channel'`."),
        ] = -1,
        location: Annotated[
            Literal["channel", "mixer"],
            Field(description="Target plugin location: 'channel' (Channel Rack synth/generator, default) or 'mixer' (Mixer FX slot)."),
        ] = "channel",
    ) -> dict[str, Any]:
        """Request live normalized automation (0.0..1.0) for a plugin parameter.

        Points are normalized 0.0..1.0; to plan them in real units (dB, Hz, %), resolve each
        target with `plugin_resolve_param_target` first and use its `value` here - the plugin's
        own display string is the unit oracle, never an assumed linear mapping. Currently blocked
        before arming because the bridge cannot verify FL's automation-only recording filter. Use
        `plugin_set_param_value` or `plugin_set_param` for a static setting.
        """
        return get_client().call("automation.recordPluginParam", channel=channel, param=param,
                                 slot=slot, location=location, points=points)
