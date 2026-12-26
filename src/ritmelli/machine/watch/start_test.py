import threading
import time
from collections.abc import Sequence
from dataclasses import replace
from types import SimpleNamespace
from typing import Any, override
from unittest.mock import Mock, call

import pytest

from ritmelli.audio import run as audio
from ritmelli.audio.core.meters import Meter
from ritmelli.audio.mock import meter
from ritmelli.diagnostics.calls_test import Told
from ritmelli.machine.watch import start
from ritmelli.machine.watch.parts import Part, parts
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
SILENCE = meter(0, 0.0)
STALL = ("stall.sound", {"seconds": 3.0})
SLEPT = ("app.slept", {"lasted_seconds": 28800.0})


def over(lasted: float, /) -> tuple[str, Any]:
    return "stall.sound", {"over": True, "lasted_seconds": lasted}


def stopped(lasted: float, /) -> tuple[str, Any]:
    return "app.suspended", {"lasted_seconds": lasted}


def silence(*frames: int | None) -> list[Meter | None]:
    """The meters of a sound with no song on: the frame goes on, and not `aired`."""
    return [None if each is None else replace(SILENCE, frame=each) for each in frames]


class Pc:
    """A PC that was on and asleep before the watch starts, so its clocks differ. They
    go on by each wait of the watch, and by what holds the whole app in that turn. That
    comes right after the time awake is read: in Windows, reading it frees Python, and
    a thread that waits takes it there."""

    def __init__(self, recorded: Told, monkeypatch: pytest.MonkeyPatch, /) -> None:
        self.recorded, self.patch = recorded, monkeypatch

    def told(
        self,
        *turns: Clocks | float,
        sound: str | Sequence[Meter | None] = "",
        closed: Clocks | float = 0.0,
    ) -> list[tuple[str, Any]]:
        """The code and the numbers of each line. A number is the seconds the app was
        suspended. `sound` is the script of the sound, or the meters the one of the app
        gives: the first as the watch starts, and the last from then on. The app closes
        `closed` after the last turn."""
        now, left, ended = Clocks(100.0, 28900.0, 7.0), iter(turns), threading.Event()

        def go_on(by: Clocks | float, /) -> None:
            nonlocal now
            by = by if isinstance(by, Clocks) else suspended(by)
            now = Clocks(*map(sum, zip(now, by, strict=True)))

        def awake() -> float:
            read, turn = now.awake, next(left, None)
            if turn is None:
                ended.set()
            go_on(closed if turn is None else turn)
            return read

        class Paced(threading.Event):
            @override
            def wait(self, timeout: float | None = None) -> bool:
                if not ended.is_set():
                    go_on(timeout or 0.0)
                return ended.is_set()

        clock = {"monotonic": lambda: now.real, "process_time": lambda: now.worked}
        self.patch.setattr(start, "Event", Paced)
        self.patch.setattr(start, "awake", awake)
        self.patch.setattr(start, "time", SimpleNamespace(**clock))

        def watched(began: float, /) -> list[Part]:
            return [scripted(sound, began)] if isinstance(sound, str) else parts(began)

        meters = iter(sound)
        self.patch.setattr(start, "parts", watched)
        self.patch.setattr(audio, "meter", lambda: next(meters, sound[-1]))
        self.recorded.clear()
        stop = start.start()
        assert ended.wait(1)
        stop()
        lines = self.recorded
        return [(each.get("code", each["kind"]), each.get("numbers")) for each in lines]


@pytest.fixture
def pc(recorded: Told, monkeypatch: pytest.MonkeyPatch) -> Pc:
    return Pc(recorded, monkeypatch)


def test_a_sound_that_gives_no_new_frame_is_told_once(pc: Pc) -> None:
    frames = [None, *(meter(each, 0.0) for each in (0, 0, 0, 0, 0, 0, 1))]
    assert pc.told(*[0.0] * 7, sound=frames) == [STALL, over(6.0)]
    assert "stuck" not in str(pc.recorded)


def test_only_a_frame_newer_than_the_one_the_wait_began_with_is_a_sound_that_goes_on(
    pc: Pc,
) -> None:
    pc.patch.setattr(threading.current_thread(), "name", "ritmelli-sound")
    late = silence(None, None, 0, 0, 0, 0, 0, 1, 2, 3)
    assert pc.told(*[0.0] * 9, sound=late) == [STALL, over(5.0)]
    played = silence(None, None, 1, 2, 3, 4, 5, 5, 5, 5, 6)
    assert pc.told(*[0.0] * 10, sound=played) == [STALL, over(4.0)]
    first = pc.recorded[0]["threads"][0]
    assert (first["name"], first["stuck"]) == ("ritmelli-sound", True)
    assert pc.told(*[0.0] * 4, sound=silence(7, 7, 7, 7, 8)) == [STALL, over(4.0)]
    late = silence(1, 2, 50)
    assert pc.told(0.0, NIGHT, 0.0, 0.0, 0.0, sound=late) == [SLEPT, STALL]
    assert pc.told(0.0, 0.0, 0.0, sound=silence(None)) == [STALL]


def test_a_night_asleep_is_no_part_of_a_stall_and_the_wait_starts_over(pc: Pc) -> None:
    assert pc.told(0.0, 0.0, NIGHT, 0.0, 0.0, sound="xxxxx") == [SLEPT]
    again = pc.told(0.0, 0.0, NIGHT, 0.0, 0.0, 0.0, sound="xxxxxxx")
    assert again == [SLEPT, STALL]
    assert pc.told(2.0, sound="x") == [stopped(3.0)]
    assert pc.told(0.0, 1.5, sound="xxx") == [("stall.sound", {"seconds": 3.5})]
    due = [("stall.sound", {"seconds": pytest.approx(3.99)})]
    assert pc.told(1.99, 0.0, sound=silence(7)) == due
    quiet = [STALL, over(4.0), SLEPT, ("stall.sound", {"seconds": 60.75})]
    script = "xxx." + "x" * 62
    assert pc.told(*[0.0] * 4, NIGHT, 0.75, *[0.0] * 59, sound=script) == quiet


def test_a_night_asleep_is_told_and_the_wait_of_a_stall_starts_over(pc: Pc) -> None:
    assert pc.told(CALM, CALM, NIGHT, CALM, CALM, sound="xxxxx") == [SLEPT]
    again = pc.told(CALM, CALM, NIGHT, CALM, CALM, CALM, sound="xxxxxxx")
    assert again == [SLEPT, STALL]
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
    assert pc.told(a_tenth) == [("stall.interpreter", {"seconds": 10.0}), SLEPT]
    assert pc.told(less) == [stopped(10.0), SLEPT]
    assert pc.told(suspended(2.0), sound="x") == [stopped(3.0)]
    shorter = [("stall.sound", {"seconds": 3.5})]
    assert pc.told(CALM, held(1.5), sound="xxx") == shorter


def test_a_stall_already_told_goes_on_without_the_turns_that_held_the_whole_app(
    pc: Pc,
) -> None:
    turns = CALM, CALM, CALM, suspended(9.0), NIGHT, CALM
    went_on = [STALL, stopped(10.0), SLEPT, over(4.0)]
    assert pc.told(*turns, sound="xxxxx") == went_on


def test_a_stall_already_told_goes_on_without_the_turn_the_app_was_suspended(
    pc: Pc,
) -> None:
    longer = [STALL, stopped(10.0), over(4.0)]
    assert pc.told(0.0, 0.0, 0.0, 9.0, 0.0, sound="xxxx") == longer
    longest = [STALL, stopped(91.0), over(9.0)]
    assert pc.told(*[0.0] * 8, 90.0, 0.0, sound="x" * 9) == longest


def test_as_the_app_closes_a_stall_already_told_may_end_and_no_new_one_is_told(
    pc: Pc,
) -> None:
    assert pc.told(0.0, 0.0, 0.0, sound="xxx.", closed=0.5) == [STALL, over(3.5)]
    assert pc.told(0.0, 0.0, 0.0, sound="xxxx", closed=0.5) == [STALL]
    assert pc.told(0.0, 0.0, sound="xxx", closed=1.0) == []
    assert pc.told(0.0, 0.0, 0.0, sound="xxx.", closed=NIGHT) == [STALL, over(3.0)]
    broken: list[Any] = [*silence(7, 7, 7, 7), "no meter"]
    assert pc.told(0.0, 0.0, 0.0, sound=broken) == [STALL, ("fault", None)]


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

    stopping = Mock(wraps=Eager(), join=Mock())
    monkeypatch.setattr(start, "Event", lambda: stopping)
    only = Mock(return_value=[Part("stall.sound", 3.0, ask, 0.0)])
    monkeypatch.setattr(start, "parts", only)
    stop = start.start()
    assert hung.wait(5)
    [thread] = [each for each in threading.enumerate() if each.name == start.NAME]
    stopping.join.side_effect = thread.join
    monkeypatch.setattr(thread, "join", stopping.join)
    began = time.monotonic()
    stop()
    took = time.monotonic() - began
    assert stopping.mock_calls[-2:] == [call.set(), call.join(1.0)]
    freed.set()
    thread.join(5)
    assert (0.9 < took < 2, thread.daemon, thread.is_alive()) == (True, True, False)
    [fault] = recorded
    assert fault["opens"]
    assert (fault["where"], fault["fault"]["type"]) == ("stall-watch", "LookupError")
    assert not [each for each in SECRETS if each in str(recorded)]
