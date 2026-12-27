import asyncio
import random
from asyncio import SelectorEventLoop
from collections import Counter
from collections.abc import Awaitable, Callable
from functools import partial
from itertools import count, groupby
from selectors import SelectorKey, SelectSelector
from socket import SOCK_DGRAM, socket
from typing import get_args

import numpy as np
import pytest
from aiohttp import WebSocketError
from aiohttp.test_utils import TestClient

from ritmelli.audio.raw_voice.gate import Blocked, RawBlock
from ritmelli.ports.session.audio_link import After, AudioLink
from ritmelli.ports.session.microphone import Microphone
from ritmelli.ports.session.relay_test import LIMITS, Relay, linked, sounds
from ritmelli.ports.session.relink import Clock
from ritmelli.ports.session.voice import LOOK_S, Voice

WAITS: list[float] = LIMITS["retry_waits_s"]


def tags(frames: list[bytes]) -> list[bytes]:
    return [frame[:4] for frame in frames if frame[:4] != b"TIME"]


class Jump(SelectSelector):
    """Moves the clock where a real one would wait. Before a long wait, an echo crosses
    the loopback twice, so what was on its way there has come, and its answer too."""

    at, waits = 1000.0, 0
    echo = socket(type=SOCK_DGRAM)
    echo.bind(("127.0.0.1", 0))

    def select(self, timeout: float | None = None) -> list[tuple[SelectorKey, int]]:
        ready = super().select(timeout and 0)
        for _ in range(2 if timeout and timeout > 0.025 and not ready else 0):
            self.echo.sendto(b"", self.echo.getsockname())
            self.echo.recv(1)
            ready = super().select(0)
        if timeout and not ready:
            Jump.at += min(timeout, 3)
            Jump.waits += timeout <= 0.5
        return ready


class Raw:
    """The raw microphone, with no wait. Its voice changes sign at each generation."""

    shut: Blocked | None = None
    allowed = closed = False
    generation = start = 0

    @property
    def blocked(self) -> Blocked | None:
        return self.shut or (None if self.allowed else "call_mute")

    def allow(self, on: bool) -> None:
        self.allowed = on
        if not on:
            self.block(self.shut)

    def block(self, reason: Blocked | None) -> None:
        self.shut = reason
        self.generation, self.start = self.generation + 1, 0

    def take(self) -> tuple[RawBlock, ...]:
        if self.blocked:
            return ()
        pcm = np.full(960, 0.5 - self.generation % 2, "f4")
        self.start += 960
        return (RawBlock(self.generation, self.start - 960, 48000, pcm),)

    def close(self) -> None:
        assert not self.closed
        self.closed, self.shut = True, "no_filter"


class Session:
    """Runs a Voice on the real audio link, and holds it to what the contract allows."""

    audio: str = "down"
    resume: str | None = None
    call: bool | None = None
    on = reads = answered = slow = last = spoke = no_mic = spent = False
    wanted = over = False
    owes = at = failed = 0
    began = asked = since = 0.0
    up_at: float | None = None
    again_at: float | None = None

    def __init__(self, relay: Relay, audio_link: AudioLink) -> None:
        self.relay, self.audio_link = relay, audio_link
        self.raws: list[Raw] = []
        self.seen, self.texts = Counter[str](), count()
        self.nth, self.room, self.drawn, self.said = -1, 30.0, 1.0, ""
        self.now = relay.now = asyncio.get_running_loop().time
        self.microphone = Microphone(Raw(), self.now)
        self.reasons, self.counted = [(self.now(), "")], self.now()
        clock = Clock(self.now, asyncio.sleep, lambda: self.drawn)
        self.voice = Voice(self.open_mic, self.link, self.say, clock)

    def shut_by(self) -> list[str]:
        """Each reason why no audio link may be up."""
        link = "no text link" if self.resume is None else self.answered * "answered"
        link = link or (self.call is None) * "no first mic"
        link = link or (self.again_at is not None) * "a wait"
        voice = (not self.on) * "voice off" or bool(self.over) * "closed for good"
        voice = voice or (not self.reads) * "no microphone"
        return [why for why in (link, voice) if why]

    def text(self, up: bool) -> None:
        """Drops the text link, if any. Another one comes up at once, or none does."""
        if self.resume or not up:
            self.end_audio()
            self.voice.dropped()
        self.resume, self.call, self.answered = None, None, False
        if up:
            self.count_link()
            self.resume = self.relay.resume = f"{'-aZ_' * 15}{next(self.texts):04}"
            self.relay.live = {("resume", self.resume): ""}
            self.voice.linked(self.resume)
        self.check()

    def mic(self, on: bool) -> None:
        self.call = self.last = on
        self.owes += self.audio in ("opening", "up") and not on
        self.voice.mic(on)
        self.check()

    def turn(self, on: bool) -> None:
        self.on, self.wanted = on, self.wanted or on
        self.reads = on and not self.over and (self.reads or not self.no_mic)
        if not on:
            self.end_audio()
        self.voice.turn(on)
        self.check()

    def speak(self) -> None:
        self.turn(True)
        self.text(True)
        self.mic(True)

    def end_audio(self) -> None:
        self.spent, self.again_at = False, None
        if self.audio in ("opening", "up"):
            self.audio = "over"
        self.look()

    def count_link(self) -> None:
        """The server counts the text and the audio links of a session together."""
        self.room = min(30, self.room + (self.now() - self.counted) / 2) - 1
        self.counted = self.now()
        assert self.room >= 0

    def look(self) -> None:
        """Keeps each reason in turn, from the moment it came."""
        since, last = self.reasons[-1]
        lasted = round(self.now() - since, 6)
        in_time = LOOK_S if last == "open" else 1 + 2 * LOOK_S
        assert last in ("", self.said) or lasted <= in_time
        why = "closed" if self.wanted else ""
        if self.audio in ("opening", "up") and self.up_at is not None:
            why = self.raws[-1].shut or ("open" if self.call else "call_mute")
        if why != last:
            unsaid = last not in ("", "open", self.said) and lasted > LOOK_S
            self.seen["too short to say"] += unsaid
            self.reasons.append((self.now(), why))

    def say(self, line: str) -> None:
        """The voice may miss a reason as short as the time between two looks."""
        self.look()
        end = since = self.now()
        _, why = self.reasons[-1]
        for at, reason in reversed(self.reasons):
            if reason != why and round(end - at, 6) > LOOK_S:
                break
            since, end = at if reason == why else since, at
        assert (line, why != self.said) == (f"voice {why}", True)
        assert why == "open" or self.now() - since > 1
        self.said = why
        common = why in ("open", "closed", "call_mute")
        self.seen[line if common else "voice and another reason"] += 1

    def check(self) -> None:
        """A 4400 closes the microphone before the clock moves, not in the same turn."""
        self.look()
        self.since = self.now()
        allowed = [raw.allowed for raw in self.raws if not raw.closed]
        assert self.over == self.now() or allowed == [self.call is True] * self.reads

    def open_mic(self) -> Raw | None:
        assert not self.over
        self.raws += [Raw()] * (not self.no_mic)
        return None if self.no_mic else self.raws[-1]

    async def link(self, resume: str, mic: Microphone, up: Callable[[], None]) -> After:
        again_at, self.again_at = self.again_at, None
        assert (self.shut_by(), self.audio, self.resume) == ([], "down", resume)
        assert not self.spent
        if again_at is not None:
            assert round(self.now() - again_at, 6) == 0
            self.seen["another try"] += 1
        self.count_link()
        self.audio, self.microphone, self.spent = "opening", mic, True
        self.up_at = None

        def opened() -> None:
            self.up_at = self.now()
            up()
            self.look()

        self.seen["receipt that died"] += self.owes
        self.owes, self.at, self.spoke = 0, 0, False
        try:
            while self.slow:
                await asyncio.sleep(0.02)
            after = await self.audio_link.run(resume, self, opened)
            self.seen[f"answer {after}"] += 1
            self.answered = after == "next_link"
            self.over = after == "never" and self.now()
            self.reads = self.reads and not self.over
            self.again_at = self.now() if after == "again" else None
            self.spent = after != "again"
            if self.answered:
                turn_on = len(self.raws) % 2 == 0
                asyncio.get_running_loop().call_soon(self.turn, turn_on)
            return after
        finally:
            self.audio, self.since = "down", self.now()
            up_s = self.now() - (self.up_at or self.now())
            self.nth = 0 if up_s >= 30 else min(self.nth + 1, 4)
            if self.again_at is not None:
                self.again_at += WAITS[self.nth] * (1 + self.drawn / 2)
            self.look()

    def part(self) -> bytes:
        self.audio = "closing"
        return self.microphone.part()

    def due(self) -> bytes:
        """An ask counts as failed until it holds: a cancelled one raises unread."""
        now, raw, self.failed = self.now(), self.raws[-1], self.failed + 1
        if self.audio == "over":
            self.seen["late ask"] += 1
            self.audio, message = "closing", self.microphone.due()
            self.failed -= b"PCM " not in message or (self.reads and self.call is True)
            return message
        if self.audio == "opening":
            self.audio, self.began = "up", now
        elif now - self.asked > 1:
            raw.block(raw.shut)
        assert self.audio == "up"
        speaks = self.call is True and raw.shut is None
        parts = max(self.owes, self.spoke and raw.start == 0)
        clock = round((now - self.began) * LIMITS["audio_rate"])
        most = clock + LIMITS["audio_ahead_s"] * LIMITS["audio_rate"]
        back, message = max(self.at, clock), self.microphone.due()
        frames, self.at = sounds(message, self.at, most) if message else ([], self.at)
        assert tags(frames) == [b"PART"] * parts + [b"PCM "] * speaks
        if frames[parts:] and (parts or not self.spoke):
            index = frames[parts][10:18] if speaks else frames[parts][8:]
            assert index == back.to_bytes(8, "little")
        self.seen[f"mic {self.call}, open {not raw.shut}, cut {parts > self.owes}"] += 1
        self.seen["receipt" if self.spoke else "receipt with nothing said"] += self.owes
        self.spoke = speaks or (self.spoke and not parts)
        self.asked, self.owes, self.failed = now, 0, self.failed - 1
        return message

    async def wait(self, seconds: float) -> None:
        self.look()
        await asyncio.sleep(seconds)
        self.look()
        assert self.again_at is None or round(self.now() - self.again_at, 6) <= 0
        if self.now() - self.since > 0.05 and self.audio != "closing":
            reasons = self.shut_by()
            assert (self.audio == "down") == bool(reasons)
            self.seen.update(reasons if len(reasons) == 1 else ())
            mix = f"text {self.resume is not None}, voice {self.on}, mic {self.last}"
            self.seen[mix] += {*reasons} <= {"no text link", "voice off"}


def lived(scenario: Callable[[Session], Awaitable[None]]) -> Callable[[], None]:
    """Runs a scenario in one session, whose end has to leave nothing open."""

    async def whole() -> None:
        asyncio.get_running_loop().time = lambda: Jump.at
        async with TestClient(relay := Relay()) as pc, asyncio.TaskGroup() as group:
            await linked(relay, pc)
            address = str(relay.make_url("/").origin())
            session = Session(relay, AudioLink(address, pc.session))
            run = group.create_task(session.voice.run())
            await scenario(session)
            run.cancel()
            await asyncio.sleep(0)
            session.end_audio()
            assert all(raw.closed for raw in session.raws)
            session.voice.turn(session.audio != "down")
            await asyncio.wait([run])
            assert {session.audio, *(r.closed for r in session.raws)} <= {"down", True}
            await asyncio.sleep(15)
            assert (relay.audio, session.failed) == (None, 0)

    return lambda: asyncio.run(whole(), loop_factory=lambda: SelectorEventLoop(Jump()))


def test_any_order_of_steps_keeps_each_rule() -> None:
    draw, seen = random.Random(4821), Counter[str]()
    for _ in range(35):
        lived(partial(steps, draw=draw, seen=seen))()
    assert (len(seen), all(seen.values())) == (34, True), seen


async def steps(session: Session, draw: random.Random, seen: Counter[str]) -> None:
    relay, shut = session.relay, session.shut_by
    answers = [0] * 6 + [429, 1001, 1013] * 3 + [401, 4400] * 2
    for _ in range(60):
        session.no_mic, session.slow = draw.random() < 0.25, draw.random() < 0.2
        session.drawn = draw.choice((0, 0.3, 1))
        relay.audio_answer = draw.choice(answers)
        if relay.audio:
            _, wire = relay.audio
            draw.choice([wire.pause_reading, wire.resume_reading] * 25 + [wire.abort])()
        if draw.random() < 0.6 and session.reads:
            session.raws[-1].block(draw.choice([None] * 10 + [*get_args(Blocked)]))
        for _ in range(draw.choice((1, 2, 6) if shut() else (0, 0, 0, 1, 2, 6))):
            mics = [session.mic] * (2 if shut() else 6) * bool(session.resume)
            links = [session.text, session.turn] * (session.room > 5)
            for act in draw.choices([*mics, *links], k=bool(mics or links)):
                act(draw.random() < 0.6)
            for _ in range(draw.choice((0, 0, 1, 2))):
                await asyncio.sleep(0)
        short = [0.02, 0.1] * 30 if shut() else [0.02, 0.03, 0.1, 0.1] * 8
        await session.wait(draw.choice(short + [2.5] * 4 + [6]))
    session.no_mic = session.slow = relay.audio_answer = False
    session.speak()
    await session.wait(3)
    seen.update(session.seen)


@lived
async def test_each_mute_has_a_receipt_also_while_it_opens(session: Session) -> None:
    session.speak()
    session.slow = True
    await session.wait(3)
    for mics in ((False, True) * 7 + (False,), (False, True)):
        session.relay.frames.clear()
        for on in mics:
            session.mic(on)
        session.slow = False
        await session.wait(60)
        heard, parts = tags(session.relay.frames), mics.count(False)
        assert heard == [b"PART"] * parts + [b"PCM "] * (len(heard) - parts)
        assert (len(heard) > parts) == mics[-1]


@lived
async def test_a_text_link_with_no_mic_yet_opens_no_audio(session: Session) -> None:
    await session.wait(600)
    session.turn(True)
    for on in (False, True):
        session.text(True)
        await session.wait(2)
        before = Jump.waits
        await session.wait(60)
        assert (session.audio, Jump.waits < before + 10) == ("down", True)
        session.mic(on)
        await session.wait(5)
        assert session.audio == "up"


@lived
async def test_after_a_stall_the_voice_is_back_at_the_clock(session: Session) -> None:
    session.speak()
    await session.wait(5)
    _, transport = session.relay.audio or pytest.fail("no audio link")
    transport.pause_reading()
    await session.wait(3)
    transport.resume_reading()
    await session.wait(5)
    voice = [frame for frame in session.relay.frames if frame[:4] != b"TIME"]
    runs = [run for run, _ in groupby((frame[:4], frame[-1] >> 7) for frame in voice)]
    assert runs == [(b"PCM ", 1), (b"PART", 0), (b"PCM ", 0)]
    session.turn(False)


@lived
async def test_an_error_closes_the_microphone_and_is_raised(session: Session) -> None:
    broken = Session(session.relay, session.audio_link)
    broken.speak()
    asyncio.get_running_loop().call_later(5, setattr, broken, "at", 10**9)
    with pytest.raises(WebSocketError, match="order"):
        await asyncio.wait_for(broken.voice.run(), 60)
    assert broken.raws[0].closed


@lived
async def test_a_relay_that_is_down_is_tried_until_it_is_back(session: Session) -> None:
    session.relay.audio_answer = 429
    session.speak()
    await session.wait(10)
    session.slow = True
    await session.wait(60)
    session.slow = False
    await session.wait(300)
    assert session.seen["another try"] > 20
    session.relay.audio_answer = 0
    await session.wait(60)
    _, transport = session.relay.audio or pytest.fail("no audio link")
    transport.abort()
    await session.wait(310)
    session.mic(False)
    await session.wait(1.5)
    session.mic(True)
    await session.wait(0.1)
    assert (session.nth, session.said) == (0, "open")
