import asyncio
import math
from collections.abc import Callable
from functools import reduce

from ritmelli.features.mix.state import MixState
from ritmelli.kernel import Role, State
from ritmelli.kernel.keeper import Snapshot
from ritmelli.ports.session.states import STATES_PER_SECOND, States
from ritmelli.transports.http_local import Encoded

TICK = 1 / 1024
APART = math.ceil(1 / STATES_PER_SECOND / TICK)
EARLY = 16
MOST_READS = 20


def snapshot(rev: int, *parts: object) -> str:
    now = Snapshot(rev, reduce(State.put, parts, State()))
    event = Encoded().state(now, Role.REMOTE).decode()
    return event.removeprefix("event: state\ndata: ").removesuffix("\n\n")


def message(raw: str, cuts: int) -> str:
    return f'{cuts} {{"type": "state", {raw[1:]}'


class Session:
    """The states of one session, on a clock that moves only when a test says so.

    `sent` has each message that went out, with the TICKs the clock had moved. The cut
    puts its own count in front, so one cut too many shows in the next message. `behind`
    has a time, and what comes once the states read the clock then and leave the loop.
    """

    def __init__(self) -> None:
        self.at = self.wakes_at = self.reads = 0
        self.cuts = self.cut_takes = self.saying = 0
        self.sent: list[tuple[int, str]] = []
        self.sleeps: list[float] = []
        self.link_holds = self.link_breaks = False
        self.behind: tuple[int, Callable[[], None]] | None = None
        self.states = States(self._say, self._shortened, self._now, self._sleep)

    async def _say(self, text: str) -> None:
        self.sent.append((self.at, text))
        self.saying += 1
        try:
            while self.link_holds:
                await asyncio.sleep(0)
        finally:
            self.saying -= 1
        if self.link_breaks:
            raise ConnectionError

    def _shortened(self, whole: str) -> str:
        self.at += self.cut_takes
        self.cuts += 1
        return f"{self.cuts} {whole}"

    def _now(self) -> float:
        self.reads += 1
        if self.reads > MOST_READS:
            raise RuntimeError("the states read the clock again and again")
        if self.behind and self.at >= self.behind[0]:
            asyncio.get_running_loop().call_soon(self.behind[1])
            self.behind = None
        return self.at * TICK

    async def _sleep(self, seconds: float) -> None:
        """Wakes up early, as asyncio does by up to a step of the Windows clock."""
        self.sleeps.append(seconds)
        ticks = math.ceil(seconds / TICK)
        self.wakes_at = self.at + max(ticks - EARLY, (ticks + 1) // 2)
        try:
            await asyncio.sleep(0)
            while self.at < self.wakes_at:
                await asyncio.sleep(0)
        finally:
            self.wakes_at = 0

    async def passes(self, ticks: int) -> None:
        until, self.reads = self.at + ticks, 0
        await self._settles()
        while 0 < self.wakes_at <= until:
            self.at = self.wakes_at
            await self._settles()
        self.at = max(self.at, until)
        assert self.reads <= MOST_READS

    async def _settles(self) -> None:
        for _ in range(5):
            await asyncio.sleep(0)


def test_50_revs_in_a_second_send_a_few_snapshots_and_the_last_is_the_newest() -> None:
    session = Session()
    slider = [snapshot(rev, MixState(volume=rev / 50)) for rev in range(50)]

    async def slide() -> None:
        running = asyncio.create_task(session.states.run())
        for raw in slider:
            session.states.heard(raw)
            await session.passes(16)
        await session.passes(1024)
        running.cancel()

    asyncio.run(slide())
    slid = [(0, 0), (205, 12), (410, 25), (615, 38), (820, 49)]
    assert session.sent == [
        (at, message(slider[rev], n)) for n, (at, rev) in enumerate(slid, 1)
    ]
    assert session.sleeps[0] == 1 / STATES_PER_SECOND - 16 * TICK


def test_each_reply_waits_for_its_snapshot_also_after_the_link_breaks() -> None:
    session = Session()
    awaited = (*range(6, 24, 2), 505)

    async def relinks() -> None:
        states = session.states
        states.heard(snapshot(5))
        for rev in awaited:
            states.replied(rev)
        session.link_breaks = True
        broken = asyncio.create_task(states.run())
        await session.passes(APART)
        session.link_breaks = False
        states.again()
        running = asyncio.create_task(states.run())
        await session.passes(APART)
        for rev in (*range(6, 24), 505):
            states.heard(snapshot(rev))
            await session.passes(APART)
        running.cancel()
        assert isinstance(broken.exception(), ConnectionError)

    asyncio.run(relinks())
    assert [text for _, text in session.sent] == [
        message(snapshot(rev), n) for n, rev in enumerate((5, 5, *awaited), 1)
    ]
