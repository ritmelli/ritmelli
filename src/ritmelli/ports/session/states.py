import asyncio
from collections.abc import Awaitable, Callable

from ritmelli.kernel import Constant

STATES_PER_SECOND = Constant(
    5,
    "snapshots",
    why="The app gives a snapshot for each rev, and a slider moved by hand gives many.",
)

type SayRaw = Callable[[str], Awaitable[None]]
type Sleep = Callable[[float], Awaitable[None]]


class States:
    """Picks the snapshots of the app that go out to the relay, each one `shortened`.

    One equal to the last that went out is skipped, except after a reply or a caps.
    """

    def __init__(
        self,
        say: SayRaw,
        shortened: Callable[[str], str],
        now: Callable[[], float],
        sleep: Sleep,
    ) -> None:
        self._say, self._shortened = say, shortened
        self._now, self._sleep = now, sleep
        self._woken = asyncio.Event()
        self._rev = 0
        self._newest = ""
        self._sent = ""
        self._owed = set[int]()
        self._next_at = 0.0

    def heard(self, raw: str) -> None:
        start, _, self._newest = raw.partition(", ")
        self._rev = int(start.removeprefix('{"rev": '))
        self._woken.set()

    def rev(self) -> int:
        return self._rev

    def replied(self, rev: int) -> None:
        self._owed.add(rev)
        self._woken.set()

    def again(self) -> None:
        self._sent = ""
        self._woken.set()

    async def run(self) -> None:
        while True:
            await self._woken.wait()
            while (wait := self._next_at - self._now()) > 0:
                await self._sleep(wait)
            self._woken.clear()
            later = {rev for rev in self._owed if rev > self._rev}
            if self._newest and (self._newest != self._sent or later != self._owed):
                self._sent, self._owed = self._newest, later
                message = self._message()
                self._next_at = self._now() + 1 / STATES_PER_SECOND
                await self._say(message)

    def _message(self) -> str:
        whole = f'{{"type": "state", "rev": {self._rev}, {self._newest}'
        return self._shortened(whole)
