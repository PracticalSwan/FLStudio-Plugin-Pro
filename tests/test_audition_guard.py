"""Audition guard: cross-process single flight, contention, body-exception passthrough.

The round-4 regression (caught live): a TimeoutError raised BY the guarded
body (a hung capture) must surface as TimeoutError, never be translated into
the "another audition" contention error.
"""
from contextlib import contextmanager

import pytest

from fl_studio_mcp import paths
from fl_studio_mcp.bridge_client import audition_guard
from fl_studio_mcp.protocol import RPCError


@pytest.fixture
def guard_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "bridge_dir", lambda: tmp_path)
    return tmp_path


def test_contention_raises_and_lock_file_persists(guard_dir):
    lock_seen = []

    @contextmanager
    def holder():
        with audition_guard(0.2):
            lock_seen.append((guard_dir / "audition.lock").exists())
            yield
            lock_seen.append((guard_dir / "audition.lock").exists())

    with holder():
        with pytest.raises(RPCError, match="another audition"):
            with audition_guard(0.05):
                pass
    assert lock_seen == [True, True]
    assert (guard_dir / "audition.lock").exists()  # never deleted


def test_body_exception_propagates_and_lock_releases(guard_dir):
    sentinel = RuntimeError("body failure")

    @contextmanager
    def failing_body():
        with audition_guard(0.5):
            raise sentinel

    with pytest.raises(RuntimeError, match="body failure"):
        with failing_body():
            pass
    # the lock was released: a second acquisition succeeds
    with audition_guard(0.2):
        pass


def test_body_timeouterror_passes_through_untranslated(guard_dir):
    hung = TimeoutError("live capture did not finish within the meter window")

    @contextmanager
    def hanging_body():
        with audition_guard(0.2):
            raise hung

    with pytest.raises(TimeoutError) as excinfo:
        with hanging_body():
            pass
    assert excinfo.value is hung  # NOT translated into the contention RPCError
    # and the guard is reusable afterwards
    with audition_guard(0.2):
        pass


def test_guard_is_released_when_the_body_raises(guard_dir):
    with pytest.raises(ValueError):
        with audition_guard(0.2):
            raise ValueError
    with audition_guard(0.2):  # released: no contention residue
        pass
