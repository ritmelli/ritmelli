import asyncio
from collections.abc import Callable

import pytest

from ritmelli.ports.session.relink import Clock, Once, Relink, Waits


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
    shortest = Waits(time.clock)
    assert [shortest.after_drop() for _ in range(6)] == [1, 2, 4, 8, 10, 10]
    time.drawn = 1.0
    longest = Waits(time.clock)
    assert [longest.after_drop() for _ in range(6)] == [1.5, 3, 6, 12, 15, 15]


def test_only_a_link_that_stayed_up_takes_the_wait_back_to_the_first_one() -> None:
    time = Time()
    waits = Waits(time.clock)
    waited: list[float] = []
    for seconds_up in (5, 29, 30, 5):
        waits.up()
        time.at += seconds_up
        waited.append(waits.after_drop())
    assert waited == [1, 2, 1, 2]


def test_with_no_first_link_the_tries_end_as_unreachable() -> None:
    time = Time()
    tried: list[float] = []

    async def refused(up: Callable[[], None]) -> None:
        tried.append(time.at)
        time.at += 1

    assert ran(refused, time) == ("unreachable", [])
    assert (tried, time.at) == ([0, 2, 5, 10, 19], 30)


def test_a_link_that_does_not_come_back_is_lost() -> None:
    time = Time()

    async def dropped(up: Callable[[], None]) -> None:
        if time.at == 3:
            up()
            time.at = 40

    assert ran(dropped, time) == ("lost", ["linked", "lost"])
    assert time.slept == [1, 2, 1, 2, 4, 8, *[10] * 10, 5]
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
    def after_a_slow_try(then: Once) -> tuple[str, list[str]]:
        time = Time()

        async def once(up: Callable[[], None]) -> str | None:
            if time.at == 0:
                time.at = 28.99
                return None
            return await then(up)

        return ran(once, time)

    async def silent(up: Callable[[], None]) -> None:
        await asyncio.Event().wait()

    async def answered(up: Callable[[], None]) -> str:
        up()
        await asyncio.sleep(0.05)
        return "call_ended"

    async def broken(up: Callable[[], None]) -> None:
        raise TimeoutError

    assert after_a_slow_try(silent) == ("unreachable", [])
    assert after_a_slow_try(answered) == ("call_ended", ["linked"])
    with pytest.raises(TimeoutError):
        after_a_slow_try(broken)
