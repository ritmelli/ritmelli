import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from itertools import product
from selectors import SelectorKey, SelectSelector

import numpy as np

from ritmelli.audio.raw_voice.gate import Blocked, RawBlock
from ritmelli.ports.session.relay_test import SHARED
from ritmelli.ports.session.relink import Clock
from ritmelli.ports.session.voice import After, Microphone, RawVoice, Voice

PCM, TIME, PART = (
    bytes.fromhex(each["hex"]) + bytes(each["zeros"])
    for each in SHARED["audio_from_pc"]
)


class Jump(SelectSelector):
    """Moves the clock where a real one would wait."""

    at = 1000.0

    def select(self, timeout: float | None = None) -> list[tuple[SelectorKey, int]]:
        self.at += timeout or 0
        return super().select(0)


class Time(asyncio.SelectorEventLoop):
    def __init__(self) -> None:
        self.jump = Jump()
        super().__init__(self.jump)

    def time(self) -> float:
        return self.jump.at


class Ring:
    shut: Blocked | None = None
    allowed = closed = False

    @property
    def blocked(self) -> Blocked | None:
        if self.closed:
            return "closed"
        return self.shut or (None if self.allowed else "call_mute")

    def allow(self, on: bool) -> None:
        assert not self.closed
        self.allowed = on

    def take(self) -> tuple[RawBlock, ...]:
        assert not self.closed
        return () if self.blocked else (RawBlock(3, 0, 48000, np.ones(480, "f4")),)

    def close(self) -> None:
        assert not self.closed
        self.closed = True


class Framed:
    def __init__(self, mic: RawVoice, now: Callable[[], float]) -> None:
        assert now() >= Jump.at
        self.mic, self.owed = mic, 0

    def owe_part(self) -> None:
        assert self.mic.blocked
        self.owed += 1

    def part(self) -> bytes:
        return PART

    def due(self) -> bytes:
        owed, self.owed = self.owed, 0
        return PART * owed + (PCM if self.mic.take() else TIME)


@dataclass(eq=False)
class Link:
    resume: str
    frames: Microphone
    opened: Callable[[], None]
    at: float
    ends: asyncio.Future[After]
    held: asyncio.Event = field(default_factory=asyncio.Event)
    live: bool = True
    last: bytes = b""
    up: float | None = None
    out: float = 0.0


class Session:
    def __init__(self) -> None:
        self.has_mic = True
        self.busy = False
        self.rings: list[Ring] = []
        self.links: list[Link] = []
        self.lines: list[tuple[float, str]] = []
        self.now = asyncio.get_running_loop().time
        clock = Clock(self.now, asyncio.sleep, lambda: 1.0)
        self.voice = Voice(self.open_mic, Framed, self.link, self.say, clock)

    @property
    def live(self) -> list[Link]:
        return [link for link in self.links if link.live]

    def open_mic(self) -> Ring | None:
        self.rings += [Ring()] * self.has_mic
        return self.rings[-1] if self.has_mic else None

    def say(self, line: str) -> None:
        self.lines.append((self.now(), line))

    async def link(
        self, resume: str, frames: Microphone, opened: Callable[[], None]
    ) -> After:
        def up() -> None:
            link.up = self.now()
            opened()

        ends = asyncio.get_running_loop().create_future()
        self.links.append(link := Link(resume, frames, up, self.now(), ends))
        link.held.set()
        try:
            return "again" if self.busy else await ends
        except asyncio.CancelledError:
            await link.held.wait()
            link.last = frames.part()
            raise
        finally:
            link.live, link.out = False, self.now()

    async def started(self, resume: str = "one", *, on: bool = True) -> Link:
        self.voice.turn(True)
        self.voice.linked(resume)
        self.voice.mic(on)
        await asyncio.sleep(0.1)
        return self.links[-1]


def lived(scenario: Callable[[Session], Awaitable[None]]) -> Callable[[], None]:
    """Runs a scenario in one session, whose end has to leave nothing open."""

    async def whole() -> None:
        session = Session()
        run = asyncio.create_task(session.voice.run())
        try:
            await scenario(session)
        finally:
            for link in session.links:
                link.held.set()
        run.cancel()
        await asyncio.wait({run})
        assert (run.cancelled(), session.live) == (True, [])
        assert all(ring.closed for ring in session.rings)

    return lambda: asyncio.run(whole(), loop_factory=Time)


@lived
async def test_the_link_needs_the_voice_and_a_told_text_link(session: Session) -> None:
    voice = session.voice
    for alive, on, allowed, turned_first in product((True, False), repeat=4):
        if turned_first:
            voice.turn(on)
        await asyncio.sleep(0.1)
        voice.linked("one")
        await asyncio.sleep(0.1)
        assert session.live == []
        assert [r for r in session.rings if r.allowed and not r.closed] == []
        voice.mic(allowed)
        await asyncio.sleep(0.1)
        if not alive:
            voice.dropped()
        if not turned_first:
            voice.turn(on)
        await asyncio.sleep(0.1)
        assert len(session.live) == (alive and on)
        for link in session.live:
            link.opened()
            assert link.frames.due() == (PCM if allowed else TIME)
        voice.dropped()
        voice.turn(False)
        await asyncio.sleep(0.1)


@lived
async def test_each_mute_of_the_call_gives_its_receipt(session: Session) -> None:
    voice = session.voice
    link = await session.started(on=False)
    voice.mic(True)
    voice.mic(False)
    link.opened()
    assert [link.frames.due() for _ in range(2)] == [PART + TIME, TIME]
    for on in (True, False, True, False, False, True):
        voice.mic(on)
    assert link.frames.due() == PART * 3 + PCM
    session.rings[0].shut = "windows_mute"
    voice.mic(False)
    assert link.frames.due() == PART + TIME
    await asyncio.sleep(60)
    assert session.links == [link]
    voice.mic(False)
    link.ends.set_result("again")
    await asyncio.sleep(0.5)
    voice.mic(False)
    voice.dropped()
    second = await session.started("two", on=False)
    second.opened()
    assert second.frames.due() == TIME


@lived
async def test_a_refused_resume_waits_and_a_4400_ends_the_voice(
    session: Session,
) -> None:
    voice = session.voice
    first = await session.started("one")
    voice.dropped()
    await asyncio.sleep(0.1)
    assert (first.live, first.last, session.rings[0].allowed) == (False, PART, False)
    [ring] = session.rings
    ends: list[After] = ["next_link", "never"]
    for after in ends:
        assert not ring.closed
        link = await session.started(after)
        link.ends.set_result(after)
        await asyncio.sleep(60)
        assert session.links[-1] is link
        voice.dropped()
    assert ring.closed
    voice.turn(True)
    voice.turn(False)
    await session.started("four")
    await asyncio.sleep(60)
    assert [link.resume for link in session.links] == ["one", *ends]
    assert session.rings == [ring]


@lived
async def test_off_closes_the_microphone_before_the_link_ends(session: Session) -> None:
    voice = session.voice
    first = await session.started()
    first.opened()
    await asyncio.sleep(0.1)
    first.held.clear()
    voice.turn(True)
    [ring] = session.rings
    voice.turn(False)
    assert ring.closed
    await asyncio.sleep(0.1)
    for on in (False, True, False, True):
        voice.turn(on)
    await asyncio.sleep(5)
    assert (session.links, first.last) == ([first], b"")
    first.held.set()
    await asyncio.sleep(0.1)
    _, second = session.links
    assert (first.last, second.frames.due()) == (PART, PCM)
    assert [ring.closed for ring in session.rings] == [True, True, False]


@lived
async def test_with_no_microphone_the_session_goes_on(session: Session) -> None:
    session.has_mic = False
    session.voice.linked("one")
    session.voice.mic(True)
    await asyncio.sleep(60)
    session.voice.turn(True)
    await asyncio.sleep(60)
    session.voice.mic(False)
    session.voice.turn(False)
    await asyncio.sleep(60)
    assert session.links == []
    session.has_mic = True
    link = await session.started()
    assert session.live == [link]
