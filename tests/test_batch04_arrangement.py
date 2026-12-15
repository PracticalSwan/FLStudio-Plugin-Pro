"""Typed Playlist selection contract; no FL installation needed."""
from anyio import run
from mcp.client import Client

from fl_studio_mcp.server import build_app
from fl_studio_mcp.tools import arrangement


class FakeBridge:
    def __init__(self):
        self.calls = []
        self.selection = {"active": False, "start_tick": -1, "end_tick": -1,
                          "ticks_per_bar": 384, "can_set": True}
        self.mismatch = False

    def call(self, action, **kwargs):
        self.calls.append((action, kwargs))
        if action == "arrangement.setSelection":
            self.selection.update(active=True, start_tick=kwargs["start_tick"],
                                  end_tick=kwargs["end_tick"] + int(self.mismatch))
        return self.selection.copy()


def test_native_tick_selection_discovery_and_validation(monkeypatch):
    fake = FakeBridge()
    monkeypatch.setattr(arrangement, "get_client", lambda: fake)
    monkeypatch.setenv("FLMCP_TOOLSETS", "all")

    async def exercise():
        async with Client(build_app()) as client:
            tools = {t.name: t for t in (await client.list_tools()).tools}
            assert tools["arrangement_selection_status"].annotations.read_only_hint is True
            assert tools["arrangement_set_selection_ticks"].annotations.read_only_hint is False
            read = await client.call_tool("arrangement_selection_status", {})
            assert not read.is_error and read.structured_content["active"] is False
            for args in ({"start_tick": True, "end_tick": 100},
                         {"start_tick": 0.5, "end_tick": 100},
                         {"start_tick": "0", "end_tick": 100},
                         {"start_tick": -1, "end_tick": 100},
                         {"start_tick": 96, "end_tick": 96},
                         {"start_tick": 0, "end_tick": 2147483648}):
                before = len(fake.calls)
                result = await client.call_tool("arrangement_set_selection_ticks", args)
                assert result.is_error
                assert len(fake.calls) == before
            result = await client.call_tool("arrangement_set_selection_ticks", {"start_tick": 1, "end_tick": 385})
            assert not result.is_error
            assert result.structured_content["verified"] is True
            assert result.structured_content["start_tick"] == 1
            assert result.structured_content["end_tick"] == 385
            fake.mismatch = True
            result = await client.call_tool("arrangement_set_selection_ticks", {"start_tick": 96, "end_tick": 192})
            assert result.is_error
    run(exercise)
