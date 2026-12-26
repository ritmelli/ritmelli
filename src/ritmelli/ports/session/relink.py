"""Links a session again after each drop, until it ends or the time to come back is
over. It does not know what a link is made of."""

import asyncio
from collections.abc import Awaitable, Callable
from typing import NamedTuple

from ritmelli.kernel import Constant

FIRST_WAIT_S = Constant(
    1.0, "s", why="A Wi-Fi that blinks is back at once, so the first try comes soon."
)
LONGEST_WAIT_S = Constant(
    10.0,
    "s",
    why="The wait doubles up to here. A longer one would leave the person out of the"
    " session well after the network is back.",
)
WAIT_SPREAD = Constant(
    0.5,
    "of the wait, or of LAST_TRY_S when the wait is cut",
    why="The most that the draw adds, so the PCs do not all come back at the same"
    " moment when the relay restarts.",
)
STEADY_S = Constant(
    30.0,
    "s",
    why="Only a link that stayed up this long takes the wait back to the first one. The"
    " server counts the links of a session, and a network that drops soon after each"
    " return would use them up.",
)
UNREACHABLE_S = Constant(
    30.0, "s", why="The person has just accepted, and waits for the first link."
)
LOST_S = Constant(
    120.0, "s", why="The server keeps the session of a PC that dropped for this long."
)
LAST_TRY_S = Constant(
    5.0,
    "s",
    why="The last wait is cut so that one more try starts in these last seconds, at a"
    " moment the draw picks, early enough for the link to come up. A try that ends in"
    " them is the last one.",
)

Once = Callable[[Callable[[], None]], Awaitable[str | None]]


class Clock(NamedTuple):
    """The draw gives a number from 0 to 1."""

    now: Callable[[], float]
    sleep: Callable[[float], Awaitable[None]]
    draw: Callable[[], float]


class Waits:
    """How long to wait before each new try of one link."""

    def __init__(self, clock: Clock) -> None:
        self._clock = clock
        self._next: float = FIRST_WAIT_S
        self._up_since: float | None = None

    def up(self) -> None:
        self._up_since = self._clock.now()

    def after_drop(self) -> float:
        """The seconds to wait now, also after a try that never came up."""
        since, self._up_since = self._up_since, None
        if since is not None and self._clock.now() - since >= STEADY_S:
            self._next = FIRST_WAIT_S
        wait = self._next
        self._next = min(wait * 2, LONGEST_WAIT_S)
        return wait * (1 + WAIT_SPREAD * self._clock.draw())


class Relink:
    """Once makes one whole link: it calls what it is given when the link is up, and
    returns the reason the session ended, or None when the link dropped or never came
    up. It is cancelled when the time is over and it is not up yet."""

    def __init__(self, once: Once, say: Callable[[str], None], clock: Clock) -> None:
        self._once = once
        self._say = say
        self._clock = clock
        self._waits = Waits(clock)

    async def run(self) -> str:
        """The reason the session ended. Says linked and lost at each change."""
        until, reason = self._clock.now() + UNREACHABLE_S, "unreachable"
        linked = False

        def up() -> None:
            nonlocal linked
            linked = True
            limit.reschedule(None)
            self._waits.up()
            self._say("linked")

        while True:
            left = until - self._clock.now()
            if left <= 0:
                return reason
            limit = asyncio.timeout(left)
            try:
                async with limit:
                    ended = await self._once(up)
            except TimeoutError:
                if limit.expired():
                    return reason
                raise
            if ended is not None:
                return ended
            if linked:
                linked = False
                self._say("lost")
                until, reason = self._clock.now() + LOST_S, "lost"
            left = until - self._clock.now()
            if left <= LAST_TRY_S:
                await self._clock.sleep(left)
                return reason
            last = left - LAST_TRY_S * (1 - WAIT_SPREAD * self._clock.draw())
            wait = min(self._waits.after_drop(), last)
            await self._clock.sleep(max(wait, FIRST_WAIT_S))
