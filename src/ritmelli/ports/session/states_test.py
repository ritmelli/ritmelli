import asyncio
import json
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from functools import reduce

import pytest

from ritmelli.features.mix.state import MixState
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import Role, State
from ritmelli.kernel.keeper import Snapshot
from ritmelli.ports.session.states import States
from ritmelli.transports.http_local import Encoded

TICK = 1 / 64


def snapshot(rev: int, *parts: object) -> str:
    now = Snapshot(rev, reduce(State.put, parts, State()))
    event = Encoded().state(now, Role.REMOTE).decode()
    return event.removeprefix("event: state\ndata: ").removesuffix("\n\n")


def message(raw: str) -> str:
    return '{"type": "state", ' + raw[1:]


class Session:
    """The states of one session, on a clock that moves only when a test says so."""

    def __init__(self) -> None:
        self.at = 0.0
        self.sent: list[tuple[float, str]] = []
        self.link_is_free = asyncio.Event()
        self.link_is_free.set()
        self.states = States(self._say, lambda: self.at, self._sleep)

    async def _say(self, text: str) -> None:
        self.sent.append((self.at, text))
        await self.link_is_free.wait()

    async def _sleep(self, seconds: float) -> None:
        """Wakes up to a TICK early, as asyncio does on the clock of Windows."""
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

    async def slide(self, raws: list[str]) -> None:
        async with self.linked():
            for raw in raws:
                self.states.heard(raw)
                await self.passes(TICK)
            await self.passes(1)


def test_50_revs_in_a_second_send_a_few_snapshots_and_the_last_is_the_newest() -> None:
    session = Session()
    raws = [snapshot(rev, MixState(volume=rev / 50)) for rev in range(50)]
    asyncio.run(session.slide(raws))
    expected = [(0, 0), (13, 13), (26, 26), (39, 39), (52, 49)]
    assert session.sent == [(n * TICK, message(raws[rev])) for n, rev in expected]


def test_the_wait_after_a_slow_cut_counts_from_when_its_snapshot_goes_out(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, loads = Session(), json.loads

    def slow(text: str) -> object:
        session.at += 1
        return loads(text)

    monkeypatch.setattr(json, "loads", slow)
    long = QueueState(items=(Entry("q1", "mock:one", "x" * 100_000),))
    volumes = [MixState(volume=rev / 50) for rev in range(1, 50)]
    raws = [snapshot(rev, part) for rev, part in enumerate([long, *volumes])]
    asyncio.run(session.slide(raws))
    expected = [(0, 0), (13, 13), (26, 26), (39, 39), (52, 49)]
    assert session.sent == [(1 + n * TICK, message(raws[rev])) for n, rev in expected]


def test_an_equal_snapshot_goes_out_only_for_a_reply_that_waits_for_it() -> None:
    session = Session()

    async def reply() -> None:
        async with session.linked():
            for rev in (40, 41):
                session.states.heard(snapshot(rev))
                await session.passes(1)
            session.states.replied(41)
            session.states.replied(43)
            await session.passes(1)
            for rev in (42, 44):
                session.states.heard(snapshot(rev))
                await session.passes(1)

    asyncio.run(reply())
    expected = [(0.0, 40), (2.0, 41), (4.0, 44)]
    assert session.sent == [(at, message(snapshot(rev))) for at, rev in expected]


def test_after_the_caps_of_a_new_link_the_newest_goes_out_though_equal() -> None:
    session = Session()

    async def drop() -> None:
        async with session.linked():
            session.states.heard(snapshot(40))
            await session.passes(1)
        session.states.again()
        async with session.linked():
            await session.passes(1)

    asyncio.run(drop())
    assert session.sent == [(at, message(snapshot(40))) for at in (0.0, 1.0)]


def test_a_reply_before_the_first_snapshot_waits_for_it() -> None:
    session = Session()

    async def early() -> None:
        async with session.linked():
            session.states.replied(session.states.rev())
            await session.passes(1)
            session.states.heard(snapshot(7))
            await session.passes(1)

    assert session.states.rev() == 0
    asyncio.run(early())
    assert session.states.rev() == 7
    assert session.sent == [(1.0, message(snapshot(7)))]


def test_a_reply_sent_while_a_snapshot_is_on_its_way_gets_one_of_its_own() -> None:
    session = Session()

    async def slow() -> None:
        async with session.linked():
            session.link_is_free.clear()
            session.states.heard(snapshot(40))
            await session.passes(1)
            session.states.heard(snapshot(41))
            session.states.replied(41)
            session.link_is_free.set()
            await session.passes(1)

    asyncio.run(slow())
    expected = [(0.0, 40), (1.0, 41)]
    assert session.sent == [(at, message(snapshot(rev))) for at, rev in expected]
