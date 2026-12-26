import asyncio
from collections.abc import Callable

import pytest

from ritmelli.ports.session.relink import (
    LAST_TRY_S,
    LOST_S,
    UNREACHABLE_S,
    WAIT_SPREAD,
    Clock,
    Once,
    Relink,
    Waits,
)


class Time:
    def __init__(self) -> None:
        self.at = 0.0
        self.drawn = 0.0
        self.slept: list[float] = []
        self.clock = Clock(lambda: self.at, self.sleep, lambda: self.drawn)

    async def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.at += seconds


def ran(once: Once, time: Time) -> tuple[str, list[str]]:
    said: list[str] = []
    return asyncio.run(Relink(once, said.append, time.clock).run()), said


def test_the_wait_grows_at_each_drop_and_the_draw_adds_up_to_half_of_it() -> None:
    time = Time()
    time.drawn = 1.0
    waits = Waits(time.clock)
    assert [waits.after_drop() for _ in range(6)] == [1.5, 3, 6, 12, 15, 15]


def test_only_a_link_that_stayed_up_takes_the_wait_back_to_the_first_one() -> None:
    time = Time()
    waits = Waits(time.clock)
    waited: list[float] = []
    for seconds_up in (5, 29, 30):
        waits.up()
        time.at += seconds_up
        waited.append(waits.after_drop())
    assert waited == [1, 2, 1]


def test_with_no_first_link_the_tries_end_as_unreachable() -> None:
    def tried(ends: float, drawn: float, back: float = 60) -> tuple[str, list[float]]:
        time = Time()
        time.drawn = drawn
        starts: list[float] = []

        async def refused_until_back(up: Callable[[], None]) -> str | None:
            starts.append(time.at)
            if time.at >= back:
                return "call_ended"
            time.at = max(time.at, ends)
            return None

        reason, _ = ran(refused_until_back, time)
        return reason, [*starts, time.at]

    last = 30 - LAST_TRY_S
    latest = last + LAST_TRY_S * WAIT_SPREAD
    assert tried(8, drawn=0) == ("unreachable", [0, 9, 11, 15, 23, last, 30])
    assert tried(8, drawn=1) == ("unreachable", [0, 9.5, 12.5, 18.5, latest, 30])
    assert tried(last - 0.5, drawn=0) == ("unreachable", [0, last + 0.5, 30])
    assert tried(last, drawn=0) == ("unreachable", [0, 30])
    assert tried(8, drawn=0, back=25)[0] == "call_ended"


def test_a_link_that_does_not_come_back_is_lost() -> None:
    time = Time()

    async def dropped(up: Callable[[], None]) -> None:
        if time.at == 3:
            up()
            time.at = 40

    assert ran(dropped, time) == ("lost", ["linked", "lost"])
    assert time.slept[:8] == [1, 2, 1, 2, 4, 8, 10, 10]
    assert time.at == 40 + 120


def test_a_network_that_drops_after_each_return_goes_on_with_few_links() -> None:
    time = Time()

    async def blinking(up: Callable[[], None]) -> str | None:
        up()
        time.at += 5
        return "call_ended" if time.at >= 240 else None

    reason, said = ran(blinking, time)
    links = said.count("linked")
    assert reason == "call_ended"
    assert said == [*["linked", "lost"] * (links - 1), "linked"]
    assert links < 30


def test_the_time_left_cuts_only_a_try_that_is_not_up() -> None:
    def after_a_late_wake(
        then: Once, at: float = UNREACHABLE_S - 0.01, drops: bool = False
    ) -> tuple[str, list[str], int]:
        time = Time()
        tries = 0

        async def wakes_late(seconds: float) -> None:
            time.at = at

        async def once(up: Callable[[], None]) -> str | None:
            nonlocal tries
            tries += 1
            if tries > 1:
                return await then(up)
            if drops:
                up()
            return None

        time.clock = time.clock._replace(sleep=wakes_late)
        return *ran(once, time), tries

    async def silent(up: Callable[[], None]) -> None:
        await asyncio.Event().wait()

    async def answered(up: Callable[[], None]) -> str:
        up()
        await asyncio.sleep(0.05)
        return "call_ended"

    async def broken(up: Callable[[], None]) -> None:
        raise TimeoutError

    assert after_a_late_wake(silent) == ("unreachable", [], 2)
    assert after_a_late_wake(answered) == ("call_ended", ["linked"], 2)
    with pytest.raises(TimeoutError):
        after_a_late_wake(broken)
    for late in (0, 0.2):
        never_up = after_a_late_wake(silent, UNREACHABLE_S + late)
        assert never_up == ("unreachable", [], 1)
        dropped = after_a_late_wake(silent, LOST_S + late, drops=True)
        assert dropped == ("lost", ["linked", "lost"], 1)
