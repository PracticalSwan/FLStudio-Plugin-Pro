"""Client-side mutation guards and heartbeat tolerance (audit round 2026-12-20).

Raw (`fl_call_raw`) and batch callers bypass typed-tool validation, so
`_mutation_input_error` must itself reject the argument shapes whose native
handlers would die on a KeyError and wedge the mutation path on an 'unknown'
receipt. The heartbeat reader must tolerate one torn read: the controller
rewrites the heartbeat in place, so a read can collide with that write.
"""
from __future__ import annotations

import time
from unittest.mock import Mock

from fl_studio_mcp import __version__, bridge_client

VALID_IDENTITY = {"controller": "17256:1797775127822030000:587031859000000", "project": 0}

_VALID_HEARTBEAT = {"protocol": 3, "bridge_version": __version__, "identity": VALID_IDENTITY,
                    "project_state": "ready", "pid": 17256, "ts": None}


def _heartbeat():
    heartbeat = dict(_VALID_HEARTBEAT)
    heartbeat["ts"] = time.time()
    return heartbeat


def test_jog_step_bound_is_enforced_client_side():
    assert bridge_client._mutation_input_error("transport.jog", {"steps": 513})
    assert bridge_client._mutation_input_error("transport.jog", {"steps": -513})
    assert bridge_client._mutation_input_error("transport.jog", {"steps": "3"})
    assert bridge_client._mutation_input_error("transport.jog", {"steps": True})
    assert bridge_client._mutation_input_error("transport.jog", {})
    assert bridge_client._mutation_input_error("transport.jog", {"steps": 512}) is None
    assert bridge_client._mutation_input_error("transport.jog", {"steps": -512}) is None
    assert bridge_client._mutation_input_error("transport.jog", {"steps": 0}) is None


def test_numeric_required_arguments_are_validated():
    cases = {
        "channels.setSwing": {"amount": 1},
        "channels.setPitch": {"index": 0, "semitones": 1},
        "channels.setVolume": {"index": 0, "volume": 1},
        "mixer.setVolume": {"track": 0, "volume": 1},
    }
    for action, valid in cases.items():
        assert bridge_client._mutation_input_error(action, dict(valid)) is None, action
        without_key = {k: v for k, v in valid.items()
                       if k not in ("amount", "semitones", "volume")}
        assert bridge_client._mutation_input_error(action, without_key), (action, "missing")
        assert bridge_client._mutation_input_error(action, dict(valid, **{list(
            set(valid) - set(without_key))[0]: "x"})), (action, "string value")
        key = list(set(valid) - set(without_key))[0]
        assert bridge_client._mutation_input_error(action, dict(valid, **{key: float("nan")}))
        assert bridge_client._mutation_input_error(action, dict(valid, **{key: float("inf")}))
        assert bridge_client._mutation_input_error(action, dict(valid, **{key: True}))


def test_channel_and_track_index_must_be_nonnegative_integers():
    assert bridge_client._mutation_input_error("channels.setVolume", {"index": -1, "volume": 1})
    assert bridge_client._mutation_input_error("mixer.setVolume", {"track": -1, "volume": 1})
    assert bridge_client._mutation_input_error("channels.setVolume",
                                               {"index": True, "volume": 1})


def test_fresh_heartbeat_retries_a_torn_read(monkeypatch, tmp_path):
    client = bridge_client.BridgeClient(bridge_dir=tmp_path)
    valid = _heartbeat()
    reader = Mock(side_effect=[{}, valid])
    monkeypatch.setattr(bridge_client, "_read_object", reader)
    assert client._fresh_heartbeat() == valid
    assert reader.call_count == 2, "one short retry after a torn read"


def test_fresh_heartbeat_does_not_reread_a_valid_file(monkeypatch, tmp_path):
    client = bridge_client.BridgeClient(bridge_dir=tmp_path)
    valid = _heartbeat()
    reader = Mock(return_value=valid)
    monkeypatch.setattr(bridge_client, "_read_object", reader)
    assert client._fresh_heartbeat() == valid
    assert reader.call_count == 1


def test_solo_index_is_validated_for_raw_callers():
    assert bridge_client._mutation_input_error("channels.solo", {})
    assert bridge_client._mutation_input_error("channels.solo", {"solo": True})
    assert bridge_client._mutation_input_error("channels.solo", {"index": -1, "solo": True})
    assert bridge_client._mutation_input_error("channels.solo", {"index": 0, "solo": True}) is None


def test_mutation_receipt_state_classification():
    """The receipt-state decision for tracked mutations: ok results and
    explicit markers classify first, then ok=False splits on the 'unchanged'
    marker (zero-action refusal vs genuinely uncertain applied mutation)."""
    state = bridge_client._mutation_receipt_state
    assert state({"ok": True, "steps": 3}) is None
    assert state({"ok": False, "unchanged": True, "error": "feature missing"}) == "rejected"
    assert state({"ok": False, "error": "applied but unverifiable"}) == "unknown"
    assert state({"ok": False, "status": "partial"}) == "partial"
    assert state({"ok": True, "unchanged": True}) is None

