"""Independent audit regressions for transport and batch receipts."""
import json
import time

import pytest

from fl_studio_mcp import __version__, protocol
from fl_studio_mcp.action_journal import ActionJournal
from fl_studio_mcp.bridge_client import BridgeClient, _read_object


@pytest.mark.parametrize("payload", [
    {"action": "test.echo", "params": {"value": float("nan")}},
    {"action": "test.echo", "params": {"value": float("inf")}},
    {"action": "test.echo", "id": 8},
    {"action": "test.echo", "protocol": 99},
])
def test_invalid_command_encoding(payload):
    with pytest.raises(ValueError):
        protocol.encode_command(42, payload)


@pytest.mark.parametrize("raw", [
    '{"ok":true,"ok":false}', '{"x":NaN}', '{"x":1e999}',
])
def test_invalid_wire_objects_are_rejected(tmp_path, raw):
    file = tmp_path / "wire.json"
    file.write_text(raw, encoding="utf-8")
    assert _read_object(file) == {}


@pytest.mark.parametrize("patch", [{"protocol": float(protocol.PROTOCOL)}, {"bridge_version": "99.0.0"}])
def test_heartbeat_rejects_incompatible_version(tmp_path, patch):
    client = BridgeClient(bridge_dir=tmp_path)
    heartbeat = {"protocol": protocol.PROTOCOL, "bridge_version": __version__, "ts": time.time(),
                 "identity": {"controller": "test", "project": 0}, "project_state": "ready", "pid": 1}
    heartbeat.update(patch)
    client.heartbeat_file.write_text(json.dumps(heartbeat), encoding="utf-8")
    assert not client.is_connected()


@pytest.mark.parametrize("result", [
    {"ok": "false"},
    {"results": [{"ok": True, "result": 1}, {"ok": False, "error": "failure"}]},
    {"results": [{"ok": "false", "result": 1}]},
])
def test_batch_journal_rejects_incomplete_success(result):
    entry = ActionJournal(persist=False).record("fl_batch", {}, result=result)
    assert entry is not None and not entry.ok and entry.error
