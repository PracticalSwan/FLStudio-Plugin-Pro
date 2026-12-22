"""Exercise the real stdio subprocess without touching FL Studio or its data."""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

from anyio import run
from mcp import StdioServerParameters
from mcp.client import Client


async def check() -> None:
    with tempfile.TemporaryDirectory(prefix="flsp-stdio-") as raw:
        root = Path(raw)
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "fl_studio_mcp", "serve"],
            env={
                "FLMCP_USER_DATA_DIR": str(root),
                "FLMCP_BRIDGE_DIR": str(root / "bridge"),
                "FLMCP_TOOLSETS": "compact",
                "FLMCP_DISABLE_TOOLS": "",
                "FLMCP_TIMEOUT": "1",
                "FLMCP_JOURNAL_PERSIST": "0",
                "PYTHONUTF8": "1",
            },
        )
        async with Client(params, read_timeout_seconds=20) as client:
            tools = (await client.list_tools()).tools
            names = {tool.name for tool in tools}
            assert len(names) == len(tools) == 15, names
            assert {"fl_ping", "fl_search_tools", "fl_project", "fl_piano_roll", "fl_samples"} <= names
            result = await client.call_tool("fl_ping", {})
            assert not result.is_error, result.content
            data = result.structured_content
            if data is None:
                data = json.loads(result.content[0].text)
            if isinstance(data, dict) and set(data) == {"result"}:
                data = data["result"]
            assert isinstance(data, dict), data
            assert data["midi_bridge"]["online"] is False, data
            assert data["piano_roll"]["installed"] is False, data
            assert data["available_capabilities"] == [], data
            print(f"PASS: real stdio, {len(names)} unique tools, truthful offline status")


if __name__ == "__main__":
    run(check)
