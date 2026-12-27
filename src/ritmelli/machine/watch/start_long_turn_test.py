from typing import Any

import pytest

from ritmelli.diagnostics.calls_test import Told
from ritmelli.machine.watch.start import Clocks
from ritmelli.machine.watch.start_test import (
    NIGHT,
    SLEPT,
    STALL,
    Pc,
    asleep,
    over,
    suspended,
)
from ritmelli.reports.allowlist_test import SECRETS


def held(seconds: float, /) -> Clocks:
    return Clocks(seconds, seconds, seconds)


def interpreter(seconds: float, /) -> tuple[str, Any]:
    return "stall.interpreter", {"seconds": seconds}


@pytest.fixture(params=range(4))
def pc(
    recorded: Told, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> Pc:
    """What is told is the same wherever a hold comes: in the wait, or after each read
    of a clock."""
    return Pc(recorded, monkeypatch, request.param)


def test_a_night_asleep_is_told_and_the_wait_of_a_stall_starts_over(pc: Pc) -> None:
    assert pc.told(0.0, 0.0, NIGHT, 0.0, 0.0, sound="xxxxx") == [SLEPT]
    again = pc.told(0.0, 0.0, NIGHT, 0.0, 0.0, 0.0, sound="xxxxxxx")
    assert again == [SLEPT, STALL]
    assert pc.told(asleep(3.0), 0.0, asleep(2.0), 0.0, 0.0, sound="xxxxx") == []


def test_a_long_turn_held_the_interpreter_only_when_the_app_worked_in_it(
    pc: Pc,
) -> None:
    def stands(*_names: str) -> list[tuple[str, Any]]:
        return pc.told(held(2.0), sound="x")

    assert stands(*SECRETS) == [interpreter(3.0)]
    [stall] = pc.recorded
    assert (stall["kind"], stall["opens"]) == ("stall", True)
    assert not [each for each in stall["threads"] if "stuck" in each]
    assert "'stands'" in str(stall)
    assert not [each for each in SECRETS if each in str(stall)]
    a_tenth, less = Clocks(9.0, 28809.0, 1.0), Clocks(9.0, 28809.0, 0.5)
    assert pc.told(a_tenth) == [interpreter(10.0), SLEPT]
    assert pc.told(less) == [suspended(10.0), SLEPT]
    opens = [(each["kind"], each["opens"]) for each in pc.recorded]
    assert opens == [("reason", False)] * 2
    assert pc.told(Clocks(4.0, 4.0, 0.5)) == [interpreter(5.0)]
    assert pc.told(Clocks(19.0, 19.0, 1.0)) == [suspended(20.0)]
    assert pc.told(Clocks(19.0, 19.0, 1.95)) == [suspended(20.0)]
    assert pc.told(Clocks(3.53, 3.53, 0.453125)) == [interpreter(4.53)]
    assert pc.told(Clocks(3.5314, 3.5314, 0.453125)) == [suspended(4.531)]
    assert pc.told(Clocks(2.439, 2.439, 0.34375)) == [suspended(3.439)]
    assert pc.told(2.0, sound="x") == [suspended(3.0)]
    shorter = [("stall.sound", {"seconds": 3.5})]
    assert pc.told(0.0, held(1.5), sound="xxx") == shorter
    assert pc.told(0.0, held(1.0), sound="xxx") == [STALL]


def test_a_stall_already_told_goes_on_without_the_turns_that_held_the_whole_app(
    pc: Pc,
) -> None:
    told = pc.told(0.0, 0.0, 0.0, 9.0, NIGHT, 0.0, sound="xxxxx")
    assert told == [STALL, suspended(10.0), SLEPT, over(4.0)]


def test_a_hold_is_told_whole_as_the_clocks_are_read_and_not_as_the_app_closes(
    pc: Pc,
) -> None:
    assert pc.told(0.0, 20.0, 0.0, 0.0, sound=".xxx") == [suspended(21.0)]
    for long in (held(9.0), 9.0, NIGHT):
        assert pc.told(0.0, sound="xx", closed=long) == []
    pc.after = 0, 3, 7
    assert pc.told(*[held(0.9)] * 3) == []
    pc.after = 3, 7
    assert pc.told(held(4.0)) == [interpreter(5.0)]
    pc.after = 2, 6
    assert pc.told(1.5, sound="xx") == [suspended(4.0)]
    assert pc.told(4.0, asleep(2.5)) == [suspended(9.0)]
    assert pc.told(0.0, starting=4.0) == []
    for reads in (1, 2, 3):
        pc.after = (reads,)
        assert pc.told(0.0, starting=4.0) == []
        assert pc.told(asleep(2.5), starting=1.0) == []
    assert pc.told(0.0, starting=NIGHT) == [SLEPT]
    pc.after = (4,)
    first = [pc.told(0.0, starting=each) for each in (held(5.0), 90.0, NIGHT)]
    assert first == [[interpreter(6.0)], [suspended(91.0)], [SLEPT]]


def test_what_repeats_is_told_once_a_minute_and_what_lasts_a_minute_always(
    pc: Pc,
) -> None:
    often = suspended(5.0)
    assert pc.told(*[4.0] * 25) == [often] * 3
    assert pc.told(*[held(4.0)] * 25) == [interpreter(5.0)] * 3
    slept, long = ("app.slept", {"lasted_seconds": 4.0}), suspended(60.0)
    assert pc.told(4.0, 59.0, asleep(4.0), asleep(4.0), NIGHT) == [
        often,
        long,
        slept,
        SLEPT,
    ]
    assert pc.told(59.0, 4.0) == [long]
    assert pc.told(4.0, *[0.0] * 54, 4.0) == [often]
    assert pc.told(4.0, Clocks(9.0, 28809.0, 0.5)) == [often, SLEPT]
    both = pc.told(held(4.0), Clocks(9.0, 28809.0, 1.0))
    assert both == [interpreter(5.0), SLEPT]
    assert pc.told(asleep(4.0), Clocks(57.0, 61.0, 0.0)) == [slept, suspended(58.0)]
    assert pc.told(4.0, 49.0, writing=10.0) == [often, long]
    told = pc.told(held(4.0), held(49.0), writing=10.0)
    assert told == [interpreter(5.0), interpreter(60.0)]


def test_the_minute_goes_from_when_a_line_is_out_in_time_awake_for_each_code_apart(
    pc: Pc,
) -> None:
    pc.told(*[held(4.0)] * 25, writing=held(54.0))
    assert [each["at"] for each in pc.recorded] == [59.0, 119.0, 179.0]
    pc.told(held(4.0), NIGHT, *[held(4.0)] * 12)
    assert [each["at"] for each in pc.recorded] == [5.0, 6.0, 66.0]
    slept = ("app.slept", {"lasted_seconds": 4.0})
    turns = held(4.0), 4.0, asleep(4.0)
    assert pc.told(*turns, *turns) == [interpreter(5.0), suspended(5.0), slept]
    assert pc.told(*turns[::-1]) == [slept, suspended(5.0), interpreter(5.0)]
