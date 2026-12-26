import sys
import threading
import time
from types import SimpleNamespace
from typing import Any, override
from unittest.mock import Mock

import pytest

from ritmelli.audio import run as audio
from ritmelli.audio.mock import meter
from ritmelli.diagnostics.calls_test import Told
from ritmelli.machine.watch import start
from ritmelli.machine.watch.parts import Part
from ritmelli.machine.watch.parts_test import scripted
from ritmelli.ports.window import run as window
from ritmelli.reports.allowlist_test import SECRETS

NIGHT = 8 * 3600.0


class Pc:
    """A PC on for a NIGHT when the watch starts. Its clock goes on by each wait of the
    watch, and then by what holds the whole app in that turn."""

    def __init__(self, recorded: Told, monkeypatch: pytest.MonkeyPatch, /) -> None:
        self.recorded, self.patch = recorded, monkeypatch
        self.loop = Mock(is_closed=lambda: False)

    def told(self, *held: float, sound: str | None) -> list[tuple[str, Any]]:
        """The code and the numbers of each line. `sound` is the script of the only part
        there is, and None leaves the parts of the app, with a connection that never
        answers."""
        now, left, ended = NIGHT, iter(held), threading.Event()

        class Paced(threading.Event):
            @override
            def wait(self, timeout: float | None = None) -> bool:
                nonlocal now
                if (seconds := next(left, None)) is None:
                    ended.set()
                    return True
                now += (timeout or 0.0) + seconds
                return False

        self.patch.setattr(start, "Event", Paced)
        self.patch.setattr(start, "time", SimpleNamespace(monotonic=lambda: now))
        if sound is not None:

            def only(_loop: object, began: float, /) -> list[Part]:
                return [scripted(sound, began)]

            self.patch.setattr(start, "parts", only)
        self.recorded.clear()
        self.loop.reset_mock()
        stop = start.start(self.loop)
        assert ended.wait(1)
        stop()
        return [(each["code"], each["numbers"]) for each in self.recorded]


@pytest.fixture
def pc(recorded: Told, monkeypatch: pytest.MonkeyPatch) -> Pc:
    return Pc(recorded, monkeypatch)


def test_each_part_is_told_in_its_own_time_and_off_windows_there_is_no_window(
    pc: Pc,
) -> None:
    def told_on(platform: str) -> list[tuple[str, Any]]:
        meters = iter([None, *(meter(each, 0.0) for each in (0, 0, 0, 0, 0, 1, 2, 3))])
        hung = iter([None, None, *[threading.get_ident()] * 6, None])
        pc.patch.setattr(audio, "meter", lambda: next(meters))
        pc.patch.setattr(window, "hung", lambda: next(hung))
        pc.patch.setattr(sys, "platform", platform)
        told = pc.told(*[0.0] * 9, sound=None)
        pc.loop.call_soon_threadsafe.assert_called_once()
        return told

    anywhere = [
        ("stall.sound", {"seconds": 3.0}),
        ("stall.connection", {"seconds": 5.0}),
        ("stall.sound", {"over": True, "lasted_seconds": 5.0}),
    ]
    assert told_on("linux") == anywhere
    assert told_on("win32") == [
        *anywhere,
        ("stall.window", {"seconds": 5.0}),
        ("stall.window", {"over": True, "lasted_seconds": 7.0}),
    ]
    stuck = pc.recorded[3]["threads"][0]
    assert (stuck["stuck"], stuck["name"]) == (True, "MainThread")


def test_a_night_asleep_is_no_part_of_a_stall_and_the_wait_starts_over(pc: Pc) -> None:
    assert pc.told(0.0, 0.0, NIGHT, 0.0, 0.0, sound="xxxx") == []
    again = [("stall.sound", {"seconds": 3.0})]
    assert pc.told(0.0, 0.0, NIGHT, 0.0, 0.0, 0.0, sound="xxxxx") == again
    assert pc.told(2.0, sound="x") == []
    assert pc.told(0.0, 1.5, sound="xx") == [("stall.sound", {"seconds": 3.5})]


def test_a_stall_already_told_goes_on_without_the_turn_the_app_was_suspended(
    pc: Pc,
) -> None:
    assert pc.told(0.0, 0.0, 0.0, 9.0, 0.0, sound="xxx") == [
        ("stall.sound", {"seconds": 3.0}),
        ("stall.sound", {"over": True, "lasted_seconds": 4.0}),
    ]


@pytest.mark.timeout(10)
def test_a_turn_that_breaks_leaves_a_fault_and_stop_does_not_wait_out_one_that_hangs(
    recorded: Told, monkeypatch: pytest.MonkeyPatch
) -> None:
    hung, freed, broken = threading.Event(), threading.Event(), iter([True])

    class Eager(threading.Event):
        @override
        def wait(self, timeout: float | None = None) -> bool:
            return self.is_set()

    def ask() -> tuple[bool, None]:
        if next(broken, False):
            raise LookupError(*SECRETS)
        hung.set()
        return freed.wait(5), None

    monkeypatch.setattr(start, "Event", Eager)
    only = Mock(return_value=[Part("stall.sound", 3.0, ask, 0.0)])
    monkeypatch.setattr(start, "parts", only)
    stop = start.start(Mock())
    assert hung.wait(5)
    [thread] = [each for each in threading.enumerate() if each.name == start.NAME]
    began = time.monotonic()
    stop()
    took = time.monotonic() - began
    freed.set()
    thread.join(5)
    assert (0.9 < took < 2, thread.daemon, thread.is_alive()) == (True, True, False)
    [fault] = recorded
    assert (fault["where"], fault["fault"]["type"]) == ("stall-watch", "LookupError")
    assert not [each for each in SECRETS if each in str(recorded)]
