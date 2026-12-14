"""Regression checks for truthful live-qualification receipts."""
from types import SimpleNamespace

import pytest
from anyio import run

from scripts.live_check import Check


class Client:
    def __init__(self, response):
        self.response = response

    async def call_tool(self, *_):
        return self.response


def response(structured=None, text="", error=False):
    return SimpleNamespace(structured_content=structured, content=[SimpleNamespace(text=text)],
                           is_error=error)


@pytest.mark.parametrize("payload", [
    response(text="not JSON"),
    response(text='"success"'),
    response({"result": "success"}),
    response({"ok": "false"}),
    response({"ok": 1}),
    response({}),
    response(error=True),
])
def test_malformed_response_cannot_pass(payload):
    check = Check(Client(payload))
    run(check.expect, "test")
    assert check.results[0][0] == "FAIL"


@pytest.mark.parametrize("payload", [
    response({"ok": True, "value": 7}),
    response({"result": {"value": 7}}),
    response(text='{"value": 7}'),
    response({"ok": True, "result": 7}),
])
def test_valid_object_passes(payload):
    check = Check(Client(payload))
    run(check.expect, "test", lambda data: data.get("value", data.get("result")) == 7)
    assert check.results[0][0] == "PASS"


@pytest.mark.parametrize("data", [
    {"message": "success"},
    {"ok": True, "status": "dispatched"},
    {"ok": True, "status": "running"},
    {"ok": True, "status": []},
    {"ok": True, "results": [{"ok": True, "result": {"status": "pending"}}]},
    {"ok": True, "results": [{"ok": True, "result": 1}, {"ok": False, "error": "bad target"}]},
])
def test_unverified_or_partial_results_are_not_passes(data):
    check = Check(Client(response(data)))
    run(check.expect, "fl_batch" if "results" in data else "test")
    assert check.results[0][0] != "PASS"


def test_predicate_exception_fails_check():
    check = Check(Client(response({"value": 1})))
    run(check.expect, "test", lambda data: data["missing"] == 1)
    assert check.results[0][0] == "FAIL"
