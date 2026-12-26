import threading
import time
from unittest import mock

import pytest

from ritmelli.ports.sound_device import watch
from ritmelli.ports.win_volume.run import Devices

FIRST = Devices(("IN 1",), ("Speakers",), "IN 1", "Speakers")
PLUGGED = Devices(("IN 1", "Headset"), ("Speakers", "Headset"), "IN 1", "Headset")


def test_each_lap_waits_and_tells_a_first_or_changed_list_apart_from_an_equal_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    laps = [OSError("no endpoint"), FIRST, FIRST, PLUGGED]
    waits: list[float | None] = []

    class Paced(threading.Event):
        def wait(self, timeout: float | None = None) -> bool:
            waits.append(timeout)
            return len(waits) > len(laps) and super().wait()

    monkeypatch.setattr(watch, "Event", Paced)
    changed, same = list[Devices](), list[Devices]()
    watch.watch(mock.Mock(side_effect=laps), changed.append, same.append)()
    assert (changed, same, waits) == ([FIRST, PLUGGED], [FIRST], [watch.WATCH_S] * 5)


def test_stop_ends_the_thread_in_the_middle_of_its_wait_within_a_second() -> None:
    before = set(threading.enumerate())
    stop = watch.watch(lambda: FIRST, lambda _: None, lambda _: None)
    [thread] = set(threading.enumerate()) - before
    began = time.monotonic()
    stop()
    assert time.monotonic() - began < 1
    assert (thread.daemon, thread.is_alive()) == (True, False)
