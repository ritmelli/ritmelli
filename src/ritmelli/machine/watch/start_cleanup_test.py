import threading
from unittest.mock import Mock

import pytest

from ritmelli.machine.watch import start, start_test


def test_cleanup_interrupted_before_the_signal_still_releases_the_watch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    request, worker = Mock(), Mock()
    stopped, freed = threading.Event(), threading.Event()
    with pytest.raises(InterruptedError), monkeypatch.context() as patch:
        with start_test.held_watch(request, patch, start, stopped, freed) as workers:
            request.addfinalizer.assert_called_once()
            workers.append(worker)
            patch.setattr(stopped, "set", Mock(side_effect=InterruptedError))
    [finish] = request.addfinalizer.call_args.args
    finish()
    assert stopped.is_set() and freed.is_set()
    worker.join.assert_called_once()


def test_a_watch_that_ignores_stop_gets_no_more_time_after_an_interrupted_join(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    request, worker, clock = Mock(), Mock(), Mock()
    clock.monotonic.return_value = 0.0
    clock.sleep.side_effect = AssertionError("waited past the deadline")
    monkeypatch.setattr(start_test, "time", clock)
    stopped, freed = threading.Event(), threading.Event()
    worker.join.side_effect = [InterruptedError, None]
    watch = start_test.held_watch(request, monkeypatch, start, stopped, freed)
    with pytest.raises(InterruptedError), watch as workers:
        workers.append(worker)
    [finish] = request.addfinalizer.call_args.args
    [limit] = worker.join.call_args.args
    assert 0 < limit < float("inf")
    clock.monotonic.return_value = limit
    monkeypatch.setattr(threading, "enumerate", lambda: [worker])
    with pytest.raises(AssertionError, match="did not stop"):
        finish()
    worker.join.assert_called_with(0)
