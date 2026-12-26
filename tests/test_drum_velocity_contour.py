"""The step-sequencer emitter's authored velocity contour (the b14 polish fix).

The house pack's reference contour (skills/drum-programming-genre/references/
house.md) existed only as documentation: the emitter wrote flat 1-bits and
every groove machine-gunned at one velocity (recorded gap in STATUS.md; the
operator rated the b14 ChatGPT loop "sounds so bad"). The contour now rides the
same pass through the native `channels.setStepVelocityContour` action - one
verified bridge exchange per channel, active steps only, honest degradation
when a build lacks the native step-parameter APIs."""

from __future__ import annotations

from typing import Any

import pytest

from fl_studio_mcp.bridge_client import RPCError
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


class _FakeBridge:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []
        self.fail_actions: set[str] = set()
        self.grids: dict[int, list[int]] = {}

    def call(self, action: str, **params: Any) -> dict:
        self.calls.append((action, params))
        if action in self.fail_actions:
            raise RPCError(action, "channels.setStepParameterByIndex not available")
        if action == "channels.setStepSequence":
            self.grids[params["index"]] = params["steps"]
        if action == "channels.setStepVelocityContour":
            seq = self.grids.get(params["index"], [])
            return {"written": sum(1 for pos, v in enumerate(params["velocities"])
                                   if v >= 0 and pos < len(seq) and seq[pos] == 1),
                    "verified": True}
        return {"verified": True}


@pytest.fixture()
def contour_bridge(monkeypatch):
    fake = _FakeBridge()
    monkeypatch.setattr(generators, "get_client", lambda: fake)
    return fake


def _tools() -> dict:
    reg = Registrar()
    generators.register(reg)
    return reg.tools


CHANNELS = {"kick": 0, "clap": 1, "clhat": 2, "ophat": 3}


def _contour_call(fake, channel):
    for action, params in fake.calls:
        if action == "channels.setStepVelocityContour" and params["index"] == channel:
            return params["velocities"]
    raise AssertionError(f"no contour call for channel {channel}")


def test_house_emitter_applies_the_pack_contour_by_default(contour_bridge):
    result = _tools()["gen_emit_drum_pattern_step_seq"](
        channel_map=dict(CHANNELS), style="house")
    assert result["placed_hits"] == 22  # kick 4 + clap 2 + clhat 12 + ophat 4
    assert result["velocity_contour"] == {
        "kick": {"applied": True, "written": 4},
        "clap": {"applied": True, "written": 2},
        "clhat": {"applied": True, "written": 12},
        "ophat": {"applied": True, "written": 4},
    }
    assert _contour_call(contour_bridge, 0) == [
        112, -1, -1, -1, 104, -1, -1, -1, 104, -1, -1, -1, 104, -1, -1, -1]
    assert _contour_call(contour_bridge, 1) == [
        -1, -1, -1, -1, 108, -1, -1, -1, -1, -1, -1, -1, 100, -1, -1, -1]
    assert _contour_call(contour_bridge, 2) == [
        84, 62, -1, 62, 62, 62, -1, 62, 84, 62, -1, 62, 62, 62, -1, 62]
    assert _contour_call(contour_bridge, 3) == [
        -1, -1, 66, -1, -1, -1, 66, -1, -1, -1, 66, -1, -1, -1, 66, -1]


def test_contour_scales_with_repeats_across_bars(contour_bridge):
    _tools()["gen_emit_drum_pattern_step_seq"](
        channel_map={"kick": 0}, style="house", repeats=8)
    velocities = _contour_call(contour_bridge, 0)
    assert len(velocities) == 128
    # Bar downbeats (every 16 steps) carry the 112 accent.
    assert [v for i, v in enumerate(velocities) if i % 16 == 0] == [112] * 8
    assert velocities.count(104) == 24


def test_disable_flag_keeps_flat_velocity(contour_bridge):
    result = _tools()["gen_emit_drum_pattern_step_seq"](
        channel_map=dict(CHANNELS), style="house", velocity_contour=False)
    assert result["placed_hits"] == 22
    assert "velocity_contour" not in result
    assert not [a for a, _p in contour_bridge.calls
                if a == "channels.setStepVelocityContour"]


def test_style_without_authored_contour_stays_flat(contour_bridge):
    result = _tools()["gen_emit_drum_pattern_step_seq"](
        channel_map={"kick": 0}, style="boom_bap")
    assert result["placed_hits"] > 0
    assert "velocity_contour" not in result


def test_contour_failure_degrades_honestly_and_keeps_the_grid_write(contour_bridge):
    contour_bridge.fail_actions.add("channels.setStepVelocityContour")
    result = _tools()["gen_emit_drum_pattern_step_seq"](
        channel_map={"kick": 0}, style="house")
    assert result["placed_hits"] == 4  # the grids were written first
    assert result["velocity_contour"]["kick"]["applied"] is False
    assert "not available" in result["velocity_contour"]["kick"]["error"]


def test_bridge_failure_of_the_grid_write_still_fails_the_tool(contour_bridge):
    contour_bridge.fail_actions.add("channels.setStepSequence")
    result = _tools()["gen_emit_drum_pattern_step_seq"](
        channel_map={"kick": 0}, style="house")
    assert result["ok"] is False  # the primary write never degrades
