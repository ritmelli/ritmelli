import threading
import time
from types import SimpleNamespace
from typing import Any, override
from unittest.mock import Mock

import pytest

from ritmelli.audio import run as audio
from ritmelli.diagnostics.calls_test import Told
from ritmelli.machine.watch import start
from ritmelli.machine.watch.parts import Part
from ritmelli.machine.watch.parts_test import scripted
from ritmelli.reports.allowlist_test import SECRETS

NIGHT = 8 * 3600.0


class Pc:
    """A PC whose clock goes on by each wait of the watch, and then by what holds the
    whole app in that turn."""

    def __init__(self, recorded: Told, monkeypatch: pytest.MonkeyPatch, /) -> None:
        self.recorded, self.patch = recorded, monkeypatch

    def told(self, *held: float, sound: str | None) -> list[tuple[str, Any]]:
        """The code and the numbers of each line. `sound` is the script of the sound,
        and None leaves the one of the app."""
        now, left, ended = 0.0, iter(held), threading.Event()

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
            self.patch.setattr(start, "parts", Mock(return_value=[scripted(sound)]))
        self.recorded.clear()
        stop = start.start()
        assert ended.wait(1)
        stop()
        return [(each["code"], each["numbers"]) for each in self.recorded]


@pytest.fixture
def pc(recorded: Told, monkeypatch: pytest.MonkeyPatch) -> Pc:
    return Pc(recorded, monkeypatch)


def test_a_sound_that_gives_no_frame_for_3_s_is_told_once(pc: Pc) -> None:
    pc.patch.setattr(audio, "meter", lambda: None)
    assert pc.told(*[0.0] * 9, sound=None) == [("stall.sound", {"seconds": 3.0})]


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
def test_a_turn_that_breaks_leaves_a_fault_and_stop_waits_a_second_for_one_that_hangs(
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
    stop = start.start()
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


def test_a_watch_that_cannot_start_leaves_a_fault_and_the_app_goes_on(
    recorded: Told, monkeypatch: pytest.MonkeyPatch
) -> None:
    refused = Mock(side_effect=RuntimeError("can't start new thread"))
    monkeypatch.setattr(threading, "_start_new_thread", refused)
    start.start()()
    [fault] = recorded
    assert (fault["where"], fault["fault"]["type"]) == ("stall-watch", "RuntimeError")
