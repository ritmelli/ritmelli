import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from unittest.mock import Mock

from ritmelli.features.mix.state import MixState
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import Role, State
from ritmelli.kernel.keeper import Snapshot
from ritmelli.ports.session.states import STATES_PER_SECOND, States
from ritmelli.transports.http_local import Encoded

TICK = 1 / 64
QUEUE = QueueState(items=(Entry("q1", "mock:one", "One"),))


def snapshot(rev: int, volume: float = 1.0) -> str:
    now = Snapshot(rev, State().put(MixState(volume=volume)).put(QUEUE))
    event = Encoded().state(now, Role.REMOTE).decode()
    return event.removeprefix("event: state\ndata: ").removesuffix("\n\n")


def message(raw: str) -> str:
    return '{"type": "state", ' + raw[1:]


SLIDER = [snapshot(rev, rev / 50) for rev in range(50)]
SLID = [(0, 0), (13, 13), (26, 26), (39, 39), (52, 49)]


class Session:
    """The states of one session, on a clock that moves only when a test says so.

    `sent` has each message that went out, with the TICKs the clock had moved.
    """

    def __init__(self) -> None:
        self.at = 0.0
        self.sent: list[tuple[float, str]] = []
        self.sleeps: list[float] = []
        self.link_is_free = asyncio.Event()
        self.link_is_free.set()
        self.shortened = Mock(side_effect=str)
        self.states = States(self._say, self.shortened, lambda: self.at, self._sleep)

    async def _say(self, text: str) -> None:
        self.sent.append((self.at / TICK, text))
        await self.link_is_free.wait()

    async def _sleep(self, seconds: float) -> None:
        """Wakes up to a TICK early, as asyncio does on the clock of Windows."""
        self.sleeps.append(seconds)
        until = self.at + seconds - TICK
        await asyncio.sleep(0)
        while self.at <= until:
            await asyncio.sleep(0)

    async def passes(self, seconds: float) -> None:
        for _ in range(round(seconds / TICK)):
            for _ in range(5):
                await asyncio.sleep(0)
            self.at += TICK

    @asynccontextmanager
    async def linked(self) -> AsyncGenerator[None]:
        running = asyncio.create_task(self.states.run())
        yield
        running.cancel()

    async def slide(self) -> None:
        async with self.linked():
            for raw in SLIDER:
                self.states.heard(raw)
                await self.passes(TICK)
            await self.passes(1)


def test_50_revs_in_a_second_send_a_few_snapshots_and_the_last_is_the_newest() -> None:
    session = Session()
    asyncio.run(session.slide())
    assert session.sent == [(at, message(SLIDER[rev])) for at, rev in SLID]
    assert session.shortened.call_count == len(SLID)
    assert session.sleeps[0] == 1 / STATES_PER_SECOND - TICK


def test_the_wait_after_a_slow_cut_counts_from_when_its_snapshot_goes_out() -> None:
    session = Session()

    def slow(whole: str) -> str:
        if not session.sent:
            session.at += 1
        return whole

    session.shortened.side_effect = slow
    asyncio.run(session.slide())
    assert session.sent == [(64 + at, message(SLIDER[rev])) for at, rev in SLID]


def test_one_equal_before_the_cut_goes_out_only_for_a_reply_that_waits_for_it() -> None:
    session = Session()

    def cut(whole: str) -> str:
        return whole.partition(', "state"')[0]

    async def reply() -> None:
        async with session.linked():
            session.states.replied(40)
            session.states.heard(snapshot(40))
            await session.passes(TICK)
            session.states.heard(snapshot(41))
            await session.passes(1)
            session.states.replied(41)
            session.states.replied(43)
            await session.passes(1)
            for raw in (snapshot(42), snapshot(44)):
                session.states.heard(raw)
                await session.passes(1)
            session.states.replied(45)
            await session.passes(1)

    session.shortened.side_effect = cut
    asyncio.run(reply())
    expected = [(0, 40), (65, 41), (193, 44)]
    assert session.sent == [(at, cut(message(snapshot(n)))) for at, n in expected]
    assert session.shortened.call_count == len(expected)


def test_a_new_link_gets_what_waited_and_after_each_caps_the_newest_again() -> None:
    session = Session()
    raws = [snapshot(40), *(snapshot(rev, 0.5) for rev in (41, 42, 43))]

    async def drop() -> None:
        async with session.linked():
            session.states.replied(43)
            for raw in raws[:2]:
                session.states.heard(raw)
                await session.passes(TICK)
        async with session.linked():
            await session.passes(1)
        async with session.linked():
            session.states.heard(raws[2])
            await session.passes(TICK)
            session.states.again()
            await session.passes(TICK)
            session.states.again()
            await session.passes(1)
            session.states.heard(raws[3])
            await session.passes(1)

    asyncio.run(drop())
    expected = [(0, 0), (13, 1), (67, 2), (80, 2), (132, 3)]
    assert session.sent == [(at, message(raws[n])) for at, n in expected]


def test_a_reply_ahead_of_its_snapshot_waits_for_it() -> None:
    session = Session()

    async def early() -> None:
        async with session.linked():
            session.states.replied(session.states.rev())
            await session.passes(1)
            session.states.heard(snapshot(0))
            await session.passes(TICK)
            session.states.replied(0)
            await session.passes(1 / 4)
            session.states.replied(1)
            await session.passes(TICK)
            session.states.heard(snapshot(1))
            await session.passes(1)

    assert session.states.rev() == 0
    asyncio.run(early())
    assert session.states.rev() == 1
    expected = [(64, 0), (77, 0), (90, 1)]
    assert session.sent == [(at, message(snapshot(rev))) for at, rev in expected]


def test_what_comes_while_a_snapshot_is_on_its_way_waits_its_turn() -> None:
    session = Session()

    async def slow() -> None:
        async with session.linked():
            session.link_is_free.clear()
            session.states.heard(SLIDER[40])
            await session.passes(TICK)
            session.states.heard(SLIDER[41])
            await session.passes(1 / 4)
            session.link_is_free.set()
            await session.passes(1)
            session.link_is_free.clear()
            session.states.heard(SLIDER[42])
            await session.passes(TICK)
            session.states.replied(42)
            session.link_is_free.set()
            await session.passes(1)
            session.link_is_free.clear()
            session.states.heard(SLIDER[43])
            await session.passes(TICK)
            session.states.again()
            session.link_is_free.set()
            await session.passes(1)

    asyncio.run(slow())
    expected = [(0, 40), (17, 41), (81, 42), (94, 42), (146, 43), (159, 43)]
    assert session.sent == [(at, message(SLIDER[rev])) for at, rev in expected]
