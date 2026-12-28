import threading
from collections.abc import Callable
from unittest.mock import Mock

import pytest

from ritmelli.machine.watch import start, start_test

CLEANUP_S = 12.5


def cleanup_clock(monkeypatch: pytest.MonkeyPatch) -> Mock:
    clock = Mock()
    clock.monotonic.return_value = 0.0
    monkeypatch.setattr(start_test, "time", clock)
    return clock


def test_cleanup_interrupted_before_the_signal_still_releases_the_watch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    request, worker = Mock(), Mock()
    stopped, freed = threading.Event(), threading.Event()
    clock = cleanup_clock(monkeypatch)
    send = freed.set

    def interrupt() -> None:
        clock.monotonic.return_value += 10.0
        raise InterruptedError

    def release() -> None:
        clock.monotonic.return_value += 0.25
        send()

    monkeypatch.setattr(freed, "set", release)
    with pytest.raises(InterruptedError), monkeypatch.context() as patch:
        with start_test.held_watch(request, patch, start, stopped, freed) as workers:
            request.addfinalizer.assert_called_once()
            workers.append(worker)
            patch.setattr(stopped, "set", interrupt)
    [finish] = request.addfinalizer.call_args.args
    finish()
    assert stopped.is_set() and freed.is_set()
    worker.join.assert_called_once_with(CLEANUP_S - 10.0 - 0.25)


@pytest.mark.parametrize("site", ["stop", "cleanup", "release"])
def test_an_alarm_inside_set_reaches_the_caller_after_the_event_is_set(
    site: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    request, worker, signals = Mock(), Mock(), Mock()
    timeout = Mock(side_effect=InterruptedError)
    frame = object()
    handlers = {signals.SIGALRM: timeout}

    def deliver(number: int) -> None:
        handlers[number](number, frame)

    signals.getsignal.side_effect = handlers.get
    signals.signal.side_effect = handlers.__setitem__
    signals.raise_signal.side_effect = deliver
    monkeypatch.setattr(start_test, "signal", signals)
    stopped, freed = threading.Event(), threading.Event()
    event = freed if site == "release" else stopped
    send = event.set

    def interrupted() -> None:
        if not event.is_set():
            signals.raise_signal(signals.SIGALRM)
        send()

    monkeypatch.setattr(event, "set", interrupted)
    watch = start_test.held_watch(request, monkeypatch, start, stopped, freed)
    with pytest.raises(InterruptedError), watch as workers:
        workers.append(worker)
        if site == "stop":
            stopped.set()
    assert event.is_set()
    assert handlers[signals.SIGALRM] is timeout
    timeout.assert_called_once_with(signals.SIGALRM, frame)
    [finish] = request.addfinalizer.call_args.args
    finish()
    assert stopped.is_set() and freed.is_set()
    worker.join.assert_called_once()


def interrupted_join(
    monkeypatch: pytest.MonkeyPatch, *, alive: bool = False
) -> tuple[Mock, Mock, Callable[[], None]]:
    request, worker = Mock(), Mock(is_alive=lambda: alive)
    clock = cleanup_clock(monkeypatch)
    stopped, freed = threading.Event(), threading.Event()
    worker.join.side_effect = [InterruptedError, None]
    watch = start_test.held_watch(request, monkeypatch, start, stopped, freed)
    with pytest.raises(InterruptedError), watch as workers:
        workers.append(worker)
    [finish] = request.addfinalizer.call_args.args
    worker.join.assert_called_once_with(CLEANUP_S)
    return worker, clock, finish


def test_a_watch_that_ignores_stop_gets_no_more_time_after_an_interrupted_join(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def check_retry(elapsed: float, *, alive: bool) -> None:
        with monkeypatch.context() as patch:
            worker, clock, finish = interrupted_join(patch, alive=alive)

            def wait(seconds: float) -> None:
                clock.monotonic.return_value += seconds + (0.001 if alive else 0.0)

            clock.monotonic.return_value = elapsed
            clock.sleep.side_effect = AssertionError("waited past the deadline")
            worker.join.reset_mock()
            worker.join.side_effect = wait
            patch.setattr(threading, "enumerate", lambda: [worker])
            with pytest.raises(AssertionError, match="did not stop"):
                finish()
            worker.join.assert_called_once_with(CLEANUP_S - elapsed)

    check_retry(CLEANUP_S, alive=False)
    check_retry(10.0, alive=True)


def test_cleanup_waits_for_a_worker_still_listed_after_the_second_join(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    worker, clock, finish = interrupted_join(monkeypatch)
    clock.monotonic.return_value = CLEANUP_S / 2

    def wait(seconds: float) -> None:
        now = clock.monotonic()
        assert 0 < seconds <= CLEANUP_S - now
        assert seconds <= 0.01
        clock.monotonic.return_value = max(now + seconds, CLEANUP_S - 0.005)

    clock.sleep.side_effect = wait
    listed = Mock(side_effect=[[worker], [worker], []])
    monkeypatch.setattr(threading, "enumerate", listed)
    finish()
    worker.join.assert_called_with(CLEANUP_S / 2)
    assert clock.sleep.call_count == 2
    assert listed.call_count == 3
