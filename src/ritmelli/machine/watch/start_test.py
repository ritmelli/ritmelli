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
from ritmelli.machine.watch.start import Clocks
from ritmelli.reports.allowlist_test import SECRETS


def held(seconds: float, /) -> Clocks:
    return Clocks(seconds, seconds, seconds)


def suspended(seconds: float, /) -> Clocks:
    return Clocks(seconds, seconds, 0.0)


def asleep(seconds: float, /) -> Clocks:
    """The app worked before the PC slept, in the same turn."""
    return Clocks(0.0, seconds, 0.5)


CALM = suspended(0.0)
NIGHT = asleep(8 * 3600.0)


class Pc:
    """A PC that was on and asleep before the watch starts, so its clocks differ. They
    go on by each wait of the watch, and by what holds the whole app in that turn. That
    comes right after the time awake is read: in Windows, reading it frees Python, and
    a thread that waits takes it there."""

    def __init__(self, recorded: Told, monkeypatch: pytest.MonkeyPatch, /) -> None:
        self.recorded, self.patch = recorded, monkeypatch

    def told(self, *turns: Clocks, sound: str | None = "") -> list[tuple[str, Any]]:
        """The code and the numbers of each line. `sound` is the script of the sound,
        and None leaves the one of the app."""
        now, left, ended = Clocks(100.0, 28900.0, 7.0), iter(turns), threading.Event()

        def go_on(by: Clocks, /) -> None:
            nonlocal now
            now = Clocks(*map(sum, zip(now, by, strict=True)))

        def awake() -> float:
            read = now.awake
            if (turn := next(left, None)) is None:
                ended.set()
            else:
                go_on(turn)
            return read

        class Paced(threading.Event):
            @override
            def wait(self, timeout: float | None = None) -> bool:
                go_on(suspended(timeout or 0.0))
                return ended.is_set()

        clock = {"monotonic": lambda: now.real, "process_time": lambda: now.worked}
        self.patch.setattr(start, "Event", Paced)
        self.patch.setattr(start, "awake", awake)
        self.patch.setattr(start, "time", SimpleNamespace(**clock))
        if sound is not None:

            def only(began: float, /) -> list[Part]:
                return [scripted(sound, began)]

            self.patch.setattr(start, "parts", only)
        self.recorded.clear()
        stop = start.start()
        assert ended.wait(1)
        stop()
        return [(each["code"], each["numbers"]) for each in self.recorded]


@pytest.fixture
def pc(recorded: Told, monkeypatch: pytest.MonkeyPatch) -> Pc:
    return Pc(recorded, monkeypatch)


def test_a_sound_that_gives_no_new_frame_is_told_once(pc: Pc) -> None:
    frames = iter([0, 0, 0, 0, 0, 0, 1])
    pc.patch.setattr(audio, "meter", lambda: meter(next(frames), 0.0))
    assert pc.told(*[CALM] * 7, sound=None) == [
        ("stall.sound", {"seconds": 3.0}),
        ("stall.sound", {"over": True, "lasted_seconds": 6.0}),
    ]


def test_a_night_asleep_is_told_and_the_wait_of_a_stall_starts_over(pc: Pc) -> None:
    slept = ("app.slept", {"lasted_seconds": 28800.0})
    assert pc.told(CALM, CALM, NIGHT, CALM, CALM, sound="xxxx") == [slept]
    again = [slept, ("stall.sound", {"seconds": 3.0})]
    assert pc.told(CALM, CALM, NIGHT, CALM, CALM, CALM, sound="xxxxx") == again
    assert pc.told(asleep(3.0), CALM, asleep(2.0), CALM, CALM, sound="xxxxx") == []


def test_a_long_turn_held_the_interpreter_only_when_the_app_worked_in_it(
    pc: Pc,
) -> None:
    def stands(*_names: str) -> list[tuple[str, Any]]:
        return pc.told(held(2.0), sound="x")

    assert stands(*SECRETS) == [("stall.interpreter", {"seconds": 3.0})]
    [stall] = pc.recorded
    assert (stall["kind"], stall["opens"]) == ("stall", True)
    assert not [each for each in stall["threads"] if "stuck" in each]
    assert "'stands'" in str(stall)
    assert not [each for each in SECRETS if each in str(stall)]
    a_tenth, less = Clocks(9.0, 28809.0, 1.0), Clocks(9.0, 28809.0, 0.5)
    slept = ("app.slept", {"lasted_seconds": 28800.0})
    assert pc.told(a_tenth) == [("stall.interpreter", {"seconds": 10.0}), slept]
    assert pc.told(less) == [("app.suspended", {"lasted_seconds": 10.0}), slept]
    shortest = [("app.suspended", {"lasted_seconds": 3.0})]
    assert pc.told(suspended(2.0), sound="x") == shortest
    shorter = [("stall.sound", {"seconds": 3.5})]
    assert pc.told(CALM, held(1.5), sound="xx") == shorter


def test_a_stall_already_told_goes_on_without_the_turns_that_held_the_whole_app(
    pc: Pc,
) -> None:
    assert pc.told(CALM, CALM, CALM, suspended(9.0), NIGHT, CALM, sound="xxx") == [
        ("stall.sound", {"seconds": 3.0}),
        ("app.suspended", {"lasted_seconds": 10.0}),
        ("app.slept", {"lasted_seconds": 28800.0}),
        ("stall.sound", {"over": True, "lasted_seconds": 4.0}),
    ]


def test_what_repeats_is_told_once_a_minute_and_what_lasts_a_minute_always(
    pc: Pc,
) -> None:
    often = ("app.suspended", {"lasted_seconds": 5.0})
    assert pc.told(*[suspended(4.0)] * 25) == [often] * 3
    assert pc.told(*[held(4.0)] * 25) == [("stall.interpreter", {"seconds": 5.0})] * 3
    long = ("app.suspended", {"lasted_seconds": 60.0})
    slept = ("app.slept", {"lasted_seconds": 4.0})
    night = ("app.slept", {"lasted_seconds": 28800.0})
    turns = suspended(4.0), suspended(59.0), asleep(4.0), asleep(4.0), NIGHT
    assert pc.told(*turns) == [often, long, slept, night]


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
