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
from ritmelli.ports.session.microphone_test import Frame, Raw
from ritmelli.ports.session.relay_test import AGAIN, LIMITS, sounds
from ritmelli.ports.session.relink import Clock
from ritmelli.ports.session.voice import LOOK_S, After, Voice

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
    asked = over = ending = quick = False
    up_at: float | None = None
    due: float | None = None
    nth = -1
    room = 30.0
    pace = drawn = 1.0
    said = ""

    def __init__(self) -> None:
        self.rings: list[Ring] = []
        self.heard: list[bytes] = []
        self.seen, self.texts = Counter[str](), count()
        self.now = asyncio.get_running_loop().time
        self.reasons = [(self.now(), "")]
        self.counted = self.now()
        clock = Clock(self.now, asyncio.sleep, lambda: self.drawn)
        self.voice = Voice(self.open_mic, self.link, self.say, clock)

    def shut_by(self) -> list[str]:
        """Each reason why no audio link may be up."""
        reasons = {
            "no text link": self.resume is None,
            "no first mic": self.resume is not None and self.call is None,
            "voice off": not self.on,
            "no microphone": self.on and not self.reads and not self.over,
            "answered": self.answered,
            "closed for good": self.over,
            "a wait": self.due is not None,
        }
        return [why for why, holds in reasons.items() if holds]

    def text(self, up: bool) -> None:
        """Drops the text link, if any. Another one comes up at once, or none does."""
        if self.resume or not up:
            self.end_audio()
            self.voice.dropped()
        self.resume, self.call, self.answered = None, None, False
        if up:
            self.count_link()
            self.resume = f"-_{AGAIN['resume'][:-6]}{next(self.texts):04}"
            self.voice.linked(self.resume)
        self.check()

    def mic(self, on: bool) -> None:
        self.call = on
        self.owes += self.audio in ("opening", "up") and not on
        self.voice.mic(on)
        self.check()

    def turn(self, on: bool) -> None:
        self.on, self.asked = on, self.asked or on
        self.reads = on and not self.over and (self.reads or self.has_mic)
        if not on:
            self.end_audio()
        self.voice.turn(on)
        self.check()

    def turn_twice(self, on: bool) -> None:
        self.turn(not on)
        self.turn(on)

    def end_audio(self) -> None:
        self.due = None
        if self.audio in ("opening", "up"):
            self.audio = "over"

    def count_link(self) -> None:
        """The server counts the text and the audio links of a session together."""
        self.room = min(30, self.room + (self.now() - self.counted) / 2) - 1
        self.counted = self.now()
        assert self.room >= 0

    def wait_after_drop(self, asked: float) -> float:
        steady = self.now() - (self.up_at or self.now()) >= LIMITS["retry_reset_s"]
        slow = self.up_at is None and self.now() - asked >= LIMITS["retry_reset_s"]
        self.seen["back to the first wait"] += steady and self.nth > 0
        self.seen["slow to fail"] += slow and self.nth >= 0
        self.nth = 0 if steady else self.nth + 1
        waits = LIMITS["retry_waits_s"]
        return waits[min(self.nth, len(waits) - 1)] * (1 + self.drawn / 2)

    def look(self) -> None:
        """Keeps each reason in turn, from the moment it came."""
        since, last = self.reasons[-1]
        lasted = round(self.now() - since, 6)
        in_time = LOOK_S if last == "open" else 1 + 2 * LOOK_S
        assert last in ("", self.said) or lasted <= in_time
        why = "closed" if self.asked else ""
        if self.audio == "up" and self.up_at is not None:
            why = self.rings[-1].shut or ("open" if self.call else "call_mute")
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
        self.look()
        allowed = [ring.allowed for ring in self.rings if not ring.closed]
        assert allowed == [self.call is True] * self.reads

    def open_mic(self) -> Ring | None:
        assert self.on and not self.over
        self.rings += [Ring()] * self.has_mic
        return self.rings[-1] if self.has_mic else None

    async def link(
        self, resume: str, microphone: Microphone, opened: Callable[[], None]
    ) -> After:
        asked, due, self.due = self.now(), self.due, None
        assert (self.shut_by(), self.audio, self.resume) == ([], "down", resume)
        if due is not None:
            assert round(asked - due, 6) == 0
            self.seen[f"a try after {LIMITS['retry_waits_s'][min(self.nth, 4)]} s"] += 1
        self.count_link()
        self.audio, self.up_at = "opening", None
        self.seen["receipt that died"] += self.owes
        self.owes = self.at = 0
        self.cut = self.spoke = False
        self.heard.clear()
        try:
            while self.after is None:
                self.hears(microphone, opened)
                await asyncio.sleep(self.pace)
        except asyncio.CancelledError:
            assert self.ending or self.audio == "over"
            self.audio = "closing"
            while self.stuck:
                await asyncio.sleep(0.02)
            assert microphone.part()[:4] == PART
            self.audio = "hung up"
            if not self.breaks:
                raise
            self.seen[f"late {self.after}"] += self.resume not in (None, resume)
        finally:
            assert self.audio != "closing"
            hung_up, self.audio = self.audio == "hung up", "down"
            wait = self.wait_after_drop(asked)
        after = self.after or "again"
        self.seen[f"answer {after}"] += 1
        self.over = self.over or after == "never"
        self.reads = self.reads and not self.over
        self.answered |= after == "next_link" and self.resume == resume
        if after == "again" and not hung_up:
            self.due = self.now() + wait
        self.look()
        if self.quick and self.room > 5:
            asyncio.get_running_loop().call_soon(self.text, True)
        return after

    def hears(self, microphone: Microphone, opened: Callable[[], None]) -> None:
        assert self.audio != "over"
        if self.audio == "opening":
            self.began = self.now()
            return
        if self.up_at is None:
            self.up_at = self.now()
            opened()
            self.look()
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
        self.look()
        self.pace = max(0.02, seconds / 200)
        await asyncio.sleep(seconds)
        self.check()
        assert self.audio != "over"
        assert self.due is None or round(self.now() - self.due, 6) <= 0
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
            await session.wait(600)
            await scenario(session)
            session.stuck = False
            await session.wait(2)
            session.ending = True
            assert run.done() == session.over
            run.cancel()
        assert (run.cancelled(), session.audio) == (not session.over, "down")
        assert all(ring.closed for ring in session.rings)

    return lambda: asyncio.run(whole(), loop_factory=Time)


def test_any_order_of_steps_keeps_each_rule() -> None:
    draw, seen = random.Random(4821), Counter[str]()

    @lived
    async def one(session: Session) -> None:
        for _ in range(100):
            session.has_mic, session.stuck = (draw.random() < p for p in (0.8, 0.5))
            session.breaks, session.quick = (draw.random() < p for p in (0.8, 0.2))
            session.drawn = draw.choice((0, 0.3, 1))
            if session.audio == "opening" and draw.random() < 0.3:
                session.audio = "up"
            odds = (1, 1, 1, 0) if session.audio == "closing" else (7, 1, 1, 30)
            [session.after] = draw.choices((*get_args(After), None), odds)
            if draw.random() < 0.4 and session.reads:
                reasons = [None] * 7 + [*get_args(Blocked)]
                session.rings[-1].block(draw.choice(reasons))
                session.cut = True
            for _ in range(draw.choice((0, 0, 0, 0, 1, 2, 6))):
                mics = [session.mic] * 8 * bool(session.resume)
                links = [session.text, session.turn, session.turn_twice]
                links *= session.room > 5
                for act in draw.choices([*mics, *links], k=bool(mics or links)):
                    act(draw.random() < 0.75)
                for _ in range(draw.choice((0, 0, 1, 2))):
                    await asyncio.sleep(0)
            rest = 31 if session.audio != "down" else 15 if session.due else 1.2
            gaps = [0.02, 0.03, 0.1] * 5 + [0.5, 0.9, *[1.2] * 6, rest, rest]
            await session.wait(draw.choice(gaps))
            if session.over and draw.random() < 0.1:
                break
        seen.update(session.seen)

    for _ in range(30):
        one()
    assert (len(seen), all(seen.values())) == (34, True), seen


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
        await session.wait(400)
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


@lived
async def test_a_relay_that_is_down_is_tried_while_the_text_link_lives(
    session: Session,
) -> None:
    session.turn(True)
    session.text(True)
    session.mic(True)
    session.after = "again"
    await session.wait(300)
    assert session.seen["a try after 10 s"] > 15


def test_after_a_stall_with_a_mute_inside_the_voice_is_back_at_the_clock() -> None:
    raw, lines = Raw(), list[str]()
    heard: list[tuple[int, list[Frame]]] = []
    flows = asyncio.Event()

    async def link(_: str, microphone: Microphone, opened: Callable[[], None]) -> After:
        raw.microphone = microphone
        opened()
        while await flows.wait():
            heard.append((raw.clock(), raw.due()))
            await asyncio.sleep(0.02)
        return "again"

    async def hear(seconds: float) -> None:
        for _ in range(round(seconds * 100)):
            raw.hear(0.01, asks=False)
            await asyncio.sleep(0.01)

    async def whole() -> None:
        clock = Clock(lambda: raw.at, asyncio.sleep, lambda: 0.0)
        voice = Voice(lambda: raw, link, lines.append, clock)
        run = asyncio.create_task(voice.run())
        voice.turn(True)
        voice.linked(AGAIN["resume"])
        voice.mic(True)
        for stalls in (False, True):
            flows.set()
            await hear(2)
            if stalls:
                flows.clear()
            await hear(0.5)
            heard.clear()
            raw.owed += 1
            voice.mic(False)
            voice.mic(True)
            await hear(1.5)
            flows.set()
            await hear(0.1)
            firsts = [(at, dict(frames[::-1])) for at, frames in heard]
            behind = next(at - first[PCM][0] for at, first in firsts if PCM in first)
            assert (heard[0][1][0][0], behind in range(481)) == (PART, True)
            assert (len(heard) < 10) == stalls
        run.cancel()
        await asyncio.wait({run})
        assert lines == ["voice open"]

    asyncio.run(whole(), loop_factory=Time)
