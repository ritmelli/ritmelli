import asyncio
import random
from collections import Counter
from collections.abc import Awaitable, Callable
from itertools import count, product
from selectors import SelectorKey, SelectSelector
from typing import get_args, override

import numpy as np

from ritmelli.audio.raw_voice.gate import Blocked, RawBlock
from ritmelli.ports.session.microphone import Microphone, RawVoice
from ritmelli.ports.session.relay_test import AGAIN, LIMITS, sounds
from ritmelli.ports.session.relink import Clock
from ritmelli.ports.session.voice import After, Voice

PCM = b"PCM "
TIME = b"TIME"
PART = b"PART"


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


class Ring(RawVoice):
    """The raw microphone, with no wait before a voice that comes back."""

    shut: Blocked | None = None
    allowed = closed = False
    generation = start = 0

    @property
    @override
    def blocked(self) -> Blocked | None:
        return self.shut or (None if self.allowed else "call_mute")

    @override
    def allow(self, on: bool) -> None:
        assert not self.closed
        self.allowed = on
        if not on:
            self.block(self.shut)

    def block(self, reason: Blocked | None) -> None:
        self.shut = reason
        self.generation, self.start = self.generation + 1, 0

    @override
    def take(self) -> tuple[RawBlock, ...]:
        assert not self.closed
        if self.blocked:
            return ()
        block = RawBlock(self.generation, self.start, 48000, np.ones(960, "f4"))
        self.start += 960
        return (block,)

    @override
    def close(self) -> None:
        assert not self.closed
        self.closed = True


class Session:
    """Runs a Voice, and holds each thing it does to what the contract allows then."""

    audio: str = "down"
    after: After | None = None
    resume: str | None = None
    call: bool | None = None
    on = reads = answered = stuck = breaks = False
    has_mic = True
    cut = spoke = False
    owes = at = 0
    began = 0.0

    def __init__(self) -> None:
        self.rings: list[Ring] = []
        self.heard: list[bytes] = []
        self.seen, self.texts = Counter[str](), count()
        self.now = asyncio.get_running_loop().time
        clock = Clock(self.now, asyncio.sleep, lambda: 1.0)
        self.voice = Voice(self.open_mic, self.link, clock)

    def shut_by(self) -> list[str]:
        """Each reason why no audio link may be up."""
        reasons = {
            "no text link": self.resume is None,
            "no first mic": self.resume is not None and self.call is None,
            "voice off": not self.on,
            "no microphone": self.on and not self.reads,
            "answered": self.answered,
        }
        return [why for why, holds in reasons.items() if holds]

    def text(self, up: bool) -> None:
        """Drops the text link, if any. Another one comes up at once, or none does."""
        if self.resume or not up:
            self.end_audio()
            self.voice.dropped()
        self.resume, self.call, self.answered = None, None, False
        if up:
            self.resume = f"{AGAIN['resume'][:-4]}{next(self.texts):04}"
            self.voice.linked(self.resume)
        self.check()

    def mic(self, on: bool) -> None:
        self.call = on
        self.owes += self.audio in ("opening", "up") and not on
        self.voice.mic(on)
        self.check()

    def turn(self, on: bool) -> None:
        self.on, self.reads = on, on and (self.reads or self.has_mic)
        if not on:
            self.end_audio()
        self.voice.turn(on)
        self.check()

    def end_audio(self) -> None:
        if self.audio in ("opening", "up"):
            self.audio = "over"

    def check(self) -> None:
        allowed = [ring.allowed for ring in self.rings if not ring.closed]
        assert allowed == [self.call is True] * self.reads

    def open_mic(self) -> Ring | None:
        assert self.on
        self.rings += [Ring()] * self.has_mic
        return self.rings[-1] if self.has_mic else None

    async def link(
        self, resume: str, microphone: Microphone, opened: Callable[[], None]
    ) -> After:
        assert (self.shut_by(), self.audio, self.resume) == ([], "down", resume)
        self.audio = "opening"
        self.seen["receipt that died"] += self.owes
        self.owes = self.at = 0
        self.cut = self.spoke = False
        self.heard.clear()
        try:
            while self.after is None:
                self.hears(microphone, opened)
                await asyncio.sleep(0.02)
        except asyncio.CancelledError:
            assert self.audio == "over"
            self.audio = "closing"
            while self.stuck:
                await asyncio.sleep(0.02)
            assert microphone.part()[:4] == PART
            if not self.breaks:
                self.audio = "down"
                raise
            self.seen["late answer"] += self.resume not in (None, resume)
        self.audio = "down"
        self.answered |= self.resume == resume
        self.seen[f"answer {self.after}"] += 1
        return self.after or "again"

    def hears(self, microphone: Microphone, opened: Callable[[], None]) -> None:
        assert self.audio != "over"
        if self.audio == "opening":
            self.began = self.now()
            return
        opened()
        shut = self.rings[-1].shut is not None
        speaks = self.call is True and not shut
        parts = max(self.owes, self.spoke and self.cut)
        ahead = self.now() - self.began + LIMITS["audio_ahead_s"]
        most, message = ahead * LIMITS["audio_rate"], microphone.due()
        frames, self.at = sounds(message, self.at, most) if message else ([], self.at)
        tags = [frame[:4] for frame in frames]
        due = [PART] * parts + [PCM] * speaks
        assert [tag for tag in tags if tag != TIME] == due
        self.heard += tags
        self.seen[f"call {self.call}, shut {shut}"] += 1
        self.seen["receipt" if self.spoke else "receipt with nothing said"] += self.owes
        self.seen["cut by something else"] += parts > self.owes
        self.spoke = speaks or (self.spoke and not parts)
        self.cut, self.owes = False, 0

    async def wait(self, seconds: float) -> None:
        await asyncio.sleep(seconds)
        assert self.audio != "over"
        if seconds >= 0.1 and self.audio != "closing":
            reasons = self.shut_by()
            assert (self.audio == "down") == bool(reasons)
            self.seen.update(reasons if len(reasons) == 1 else ())


def lived(scenario: Callable[[Session], Awaitable[None]]) -> Callable[[], None]:
    """Runs a scenario in one session, whose end has to leave nothing open."""

    async def whole() -> None:
        async with asyncio.TaskGroup() as group:
            session = Session()
            run = group.create_task(session.voice.run())
            await session.wait(0.1)
            await scenario(session)
            session.stuck = False
            await session.wait(0.1)
            session.end_audio()
            run.cancel()
        assert (run.cancelled(), session.audio) == (True, "down")
        assert all(ring.closed for ring in session.rings)

    return lambda: asyncio.run(whole(), loop_factory=Time)


@lived
async def test_any_order_of_steps_keeps_each_rule(session: Session) -> None:
    draw = random.Random(4821)
    for _ in range(3000):
        session.has_mic, session.stuck = draw.choices((True, False), k=2)
        session.breaks = draw.random() < 0.8
        if session.audio == "opening" and draw.random() < 0.5:
            session.audio = "up"
        session.after = draw.choice([None] * 20 + [*get_args(After)])
        if draw.random() < 0.4 and session.reads:
            session.rings[-1].block(draw.choice([None] * 14 + [*get_args(Blocked)]))
            session.cut = True
        for _ in range(draw.choice((0, 0, 0, 1, 2, 6))):
            mics = [session.mic] * 8 * bool(session.resume)
            draw.choice([session.text, session.turn, *mics])(draw.random() < 0.6)
            for _ in range(draw.choice((0, 0, 1, 2))):
                await asyncio.sleep(0)
        await session.wait(draw.choice([0.02, 0.03, 0.1] * 33 + [15]))
    assert (len(session.seen), min(session.seen.values()) >= 10) == (18, True)


@lived
async def test_two_of_eight_open_the_audio_and_one_speaks(session: Session) -> None:
    heard: list[set[bytes]] = []
    for alive, on, allowed in product((True, False), repeat=3):
        session.turn(on)
        session.text(True)
        session.mic(allowed)
        if not alive:
            session.text(False)
        await session.wait(0.1)
        session.heard.clear()
        if session.audio == "opening":
            session.audio = "up"
        await session.wait(0.1)
        heard.append({*session.heard})
    assert heard == [{PCM, TIME}, {TIME}, *[set[bytes]()] * 6]


@lived
async def test_each_mute_has_a_receipt_also_while_it_opens(session: Session) -> None:
    session.turn(True)
    session.text(True)
    session.mic(True)
    await session.wait(0.1)
    for mics, first in (
        ((False, True, False), [PART, PART]),
        ((False, True), [PART, PCM, PCM]),
        ((False, True), [PART, PCM, PCM]),
    ):
        session.heard.clear()
        for on in mics:
            session.mic(on)
        session.audio = "up"
        await session.wait(60)
        heard = [tag for tag in session.heard if tag != TIME]
        assert (heard[:3], PART in heard[3:]) == (first, False)


@lived
async def test_a_text_link_with_no_mic_yet_opens_no_audio(session: Session) -> None:
    session.turn(True)
    for on in (True, False):
        session.text(True)
        await session.wait(60)
        assert session.audio == "down"
        session.mic(on)
        await session.wait(0.1)
        assert session.audio == "opening"
