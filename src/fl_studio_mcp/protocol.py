"""Protocol 3 constants and JSON encoding for the file transport."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from typing import Any

PROTOCOL = 3
MAX_COMMAND_BYTES = 16 * 1024 * 1024
MAX_BATCH_ACTIONS = 32
COMMAND_NAME = "mcp_command.json"
RESPONSE_NAME = "mcp_response.json"
HEARTBEAT_NAME = "mcp_heartbeat.json"
LOCK_NAME = "mcp_command.lock"


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON field: " + key)
        result[key] = value
    return result


def _finite_number(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("nonfinite JSON number")
    return number


def _check_depth(value, depth=0):
    if depth > 64:
        raise ValueError("JSON nesting exceeds 64 levels")
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise ValueError("JSON object keys must be strings")
            _check_depth(item, depth + 1)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _check_depth(item, depth + 1)


def decode_object(raw: bytes) -> dict[str, Any]:
    if len(raw) > MAX_COMMAND_BYTES:
        raise ValueError("JSON message exceeds size limit")
    result = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object,
                        parse_constant=_finite_number, parse_float=_finite_number)
    _check_depth(result)
    if not isinstance(result, dict):
        raise ValueError("expected JSON object")
    return result


def valid_response_record(value: Any) -> bool:
    if not isinstance(value, dict) or type(value.get("ok")) is not bool:
        return False
    if value["ok"]:
        return "result" in value and "error" not in value
    return isinstance(value.get("error"), str) and bool(value["error"].strip())


def batch_error(records: Any) -> str | None:
    """Interpret only the defined RPC batch envelope, not arbitrary nested fields."""
    if not isinstance(records, list) or not records:
        return "Missing or empty batch results"
    for index, record in enumerate(records):
        if not valid_response_record(record):
            return f"Malformed batch result at index {index}; execution may be partial"
        result = record.get("result")
        if not record["ok"] or (isinstance(result, dict) and
                                "ok" in result and result["ok"] is not True):
            return f"Batch item {index} did not succeed; execution may be partial"
    return None


def incomplete_status(value: Any, *, batch: bool = False) -> str | None:
    """Recognize pending/uncertain operation receipts, including native batches."""
    if not isinstance(value, dict):
        return None
    status = value.get("status")
    if isinstance(status, str):
        if status in ("partial", "unknown", "unverified"):
            return "unknown" if status == "unverified" else status
        if status in ("pending", "running", "dispatched", "awaiting_user"):
            return "pending"
    if value.get("mode") == "async":
        return "pending"
    if batch and isinstance(value.get("results"), list):
        states = [incomplete_status(row.get("result")) for row in value["results"]
                  if valid_response_record(row) and row["ok"]]
        for state in ("unknown", "partial", "pending"):
            if state in states:
                return state
    return None


BATCH_ITEM_OUTCOMES = ("returned", "rejected", "error", "malformed", "pending", "partial", "unknown")


def batch_item_outcome(record: Any) -> str:
    """Summarize a native item without retaining payload values or error text."""
    if not valid_response_record(record):
        return "malformed"
    if not record["ok"]:
        state = record.get("status")
        return state if state in ("rejected", "unknown") else "error"
    result = record["result"]
    return incomplete_status(result) or (
        "error" if isinstance(result, dict) and result.get("ok", True) is not True else "returned")


def valid_identity(value: Any) -> bool:
    return (isinstance(value, dict) and set(value) == {"controller", "project"}
            and isinstance(value["controller"], str) and 0 < len(value["controller"]) <= 128
            and type(value["project"]) is int and 0 <= value["project"] < 2**63)


def encode_command(request_id: int, payload: dict[str, Any], *, identity=None) -> bytes:
    if type(request_id) is not int or request_id <= 0:
        raise ValueError("expected positive integer request ID")
    if not isinstance(payload, dict) or {"protocol", "id", "identity"} & payload.keys():
        raise ValueError("reserved command envelope fields")
    _check_depth(payload)
    envelope = {"protocol": PROTOCOL, "id": request_id, **payload}
    if identity is not None:
        if not valid_identity(identity):
            raise ValueError("invalid controller/project identity")
        envelope["identity"] = identity
    body = json.dumps(envelope, ensure_ascii=False, allow_nan=False,
                      separators=(",", ":")).encode("utf-8")
    if len(body) > MAX_COMMAND_BYTES:
        raise ValueError(f"command exceeds {MAX_COMMAND_BYTES} bytes")
    return body


@dataclass
class RPCError(RuntimeError):
    action: str
    message: str
    status: str | None = None

    def __str__(self) -> str:
        return f"{self.action}: {self.message}"
