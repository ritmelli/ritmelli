import struct
from collections import Counter, deque
from itertools import cycle
from random import Random
from typing import override

import numpy as np

from ritmelli.audio.raw_voice.gate import Blocked, Gate, RawBlock
from ritmelli.audio.raw_voice.gate_test import Seen
from ritmelli.ports.session.frames import FRAME, PART, pcm_frame, time_frame
from ritmelli.ports.session.microphone import TIME_EVERY_S, Microphone, RawVoice
from ritmelli.ports.session.relay_test import LIMITS, SHARED

type Frame = tuple[bytes, tuple[int, ...]]

RATE: int = LIMITS["audio_rate"]
AHEAD: int = LIMITS["audio_ahead_s"] * RATE
STEP = TIME_EVERY_S * RATE
BODIES = {b"PART": "<H", b"TIME": "<q", b"PCM ": "<Hq{}h"}
SHORTEST, LONGEST = LIMITS["audio_block_samples"]


def read(message: bytes) -> list[Frame]:
    """As the server does: another tag, a body cut short or a speaker that is not 0
    closes the link. A frame keeps its index, if it has one, and then its samples."""
    frames: list[Frame] = []
    while message:
        tag, size = struct.unpack_from("<4sI", message)
        body = struct.unpack(BODIES[tag].format(size // 2 - 5), message[8 : 8 + size])
        if tag != b"TIME":
            assert body[0] == 0
            body = body[1:]
        frames.append((tag, body))
        message = message[8 + size :]
    return frames


def tags(frames: list[Frame]) -> list[bytes]:
    return [tag for tag, _ in frames]


class Raw(RawVoice):
    """The real gate, on a clock that only the test moves. What nobody took is gone
    after 1 s, and when the gate shuts. Each voice with no gap has a level of its own,
    on the other side of zero from the one before, and gets louder as it goes on. `due`
    holds each message to the rules of the audio link, and TIME to each step."""

    def __init__(self) -> None:
        self.at = 1234.5
        self.gate = Gate()
        self.look: Seen | None = Seen()
        self.on = True
        self.muted = False
        self.arrives: cycle[float] = cycle([1])
        self.kept = deque[tuple[float, RawBlock]]()
        self.next = (0, 0)
        self.voices = 0
        self.given = self.loud = 0.0
        self.left = 0
        self.microphone = Microphone(self, lambda: self.at)
        self.began: float | None = None
        self.generation: int = 0
        self.over = self.owed = 0
        self.spoke = False
        self.end, self.told = 0, -1
        self.decided = Counter[str]()

    @property
    @override
    def blocked(self) -> Blocked | None:
        return self.gate.blocked

    @override
    def allow(self, on: bool) -> None:
        self.on = on
        if not on:
            self.muted = True
            self.kept.clear()

    @override
    def take(self) -> tuple[RawBlock, ...]:
        blocks: list[RawBlock] = []
        for _, block in self.kept:
            if self.next != (block.generation, block.start):
                self.voices += 1
                self.given, self.left, self.loud = 0.0, 0, 0.99
                self.end = max(self.end, self.clock())
            self.next = block.generation, block.start + len(block.pcm)
            self.given += len(block.pcm) / block.rate
            rise = 1 + np.arange(block.start, self.next[1]) / block.rate / 40
            pcm = (self.level() / 32768 * rise).astype(np.float32)
            blocks.append(block._replace(pcm=pcm))
        self.kept.clear()
        several = len({block.generation for block in blocks}) > 1
        self.decided["two generations in one take"] += several
        return tuple(blocks)

    @override
    def close(self) -> None:
        self.look = None

    def level(self) -> int:
        return (8192 + 128 * (self.voices % 64)) * (-1) ** self.voices

    def off(self) -> None:
        self.allow(False)
        self.microphone.owe_part()
        self.owed += 1

    def clock(self) -> int:
        self.began = self.at if self.began is None else self.began
        return round((self.at - self.began) * RATE)

    def due(self) -> list[Frame]:
        clock = self.clock()
        message = self.microphone.due()
        assert len(message) <= LIMITS["audio_message_bytes"]
        frames = read(message)
        shut, now = self.blocked is not None, self.next[0]
        cut = self.spoke and (shut or now != self.generation)
        parts = max(self.owed, cut)
        said = [body for tag, body in frames if tag == b"PCM "]
        times = [body for tag, body in frames if tag == b"TIME"]
        order = [b"PART"] * parts + [b"PCM "] * len(said) + [b"TIME"] * len(times)
        assert tags(frames) == order
        gap = bool(said) and self.spoke and not parts and not self.left
        self.decided["a voice with a gap"] += gap
        self.decided["a cut"] += cut and not self.owed
        self.decided["several receipts"] += self.owed > 1
        self.decided["a receipt with nothing said"] += self.owed > 0 and not self.spoke
        self.decided["a voice right after its receipt"] += self.owed > 0 and bool(said)
        if parts:
            self.over, self.spoke = self.generation, False
        self.generation, self.owed = now, 0
        self.hold(said, clock, shut or now == self.over)
        assert len(times) == (clock // STEP != self.told // STEP)
        for (index,) in times:
            assert index == (self.end if self.spoke else max(self.end, clock))
            self.decided["the clock waits for the voice"] += index < clock
            self.end, self.told = index, clock
        assert abs(clock - self.told) < LIMITS["audio_time_every_ms"] * RATE / 1000
        return frames

    def hold(self, said: list[tuple[int, ...]], clock: int, over: bool) -> None:
        assert not (over and said)
        for index, *samples in said:
            assert SHORTEST <= len(samples) <= LONGEST
            loud = samples[-1] / self.level()
            assert self.loud < loud < 2
            ends = min(samples) / self.level(), max(samples) / self.level()
            assert min(ends) > -0.2
            assert self.end <= index <= max(self.end, 0 if self.left else clock)
            self.left += len(samples)
            self.end, self.loud = index + len(samples), loud
            self.spoke = True
        assert self.end <= clock + AHEAD
        full = self.end + FRAME > clock + AHEAD
        self.decided["no room 2 s ahead"] += full and bool(self.given)
        if over or full:
            self.given = self.left / RATE
        assert abs(self.given - self.left / RATE) < FRAME / RATE + 0.0005

    def hear(self, seconds: float, asks: bool = True) -> list[Frame]:
        """A look each 10 ms and, when the link asks, a due each 20."""
        frames: list[Frame] = []
        for turn in range(round(seconds * 100)):
            self.at += 0.01
            look = self.look
            if look is not None:
                size = int(look.rate * next(self.arrives) / 100)
                look = look._replace(pcm=np.zeros(size, np.float32))
            mute = "windows_mute" if self.voices % 2 else "call_mute"
            shut = mute if self.muted or not self.on else None
            self.muted = False
            for block in self.gate.take(self.at, look, shut):
                self.kept.append((self.at, block))
            while self.kept and (self.blocked or self.kept[0][0] < self.at - 1):
                self.kept.popleft()
            if asks and turn % 2:
                frames += self.due()
        return frames


def test_each_frame_has_the_bytes_of_the_shared_example() -> None:
    shared = {
        each["name"]: bytes.fromhex(each["hex"]) + bytes(each["zeros"])
        for each in SHARED["audio_from_pc"]
    }
    assert shared == {
        "10 ms of sound at 0": pcm_frame(0, np.zeros(240, np.int16)),
        "the clock at 240": time_frame(240),
        "a new generation: drop what is not text yet": PART,
    }


def test_any_order_of_mutes_stalls_and_microphones_keeps_each_rule() -> None:
    draw = Random(18)
    raw = Raw()
    asks = True
    looks = [
        *(Seen(permission=permission) for permission in (7, 7, 8, 9, 0)),
        *(Seen(target=9, rate=rate) for rate in (8000, 16000, 44100, 96000)),
        Seen(stranger=True),
        Seen(app_ms=99),
        None,
    ]
    for _ in range(500):
        if draw.random() < 0.5:
            raw.look = draw.choice(looks)
        for _ in range(draw.randrange(-12, 4)):
            raw.off()
            raw.allow(draw.random() < 0.8)
        raw.on = draw.random() < (0.95 if raw.on else 0.5)
        asks = asks is not (draw.random() < 0.2)
        paces = ((1,), (0.9,), (2, 0, 1), (0, 0, 0, 0, 0, 0, 0, 8), (0.3, 1.7))
        raw.arrives = cycle(draw.choice((*paces, (2,), (3,)) if asks else paces))
        raw.hear(draw.choice((0.01, 0.1, 0.75, 0.8, 0.9, 2.2)), asks)
        if asks or draw.random() < 0.5:
            raw.at += draw.choice((0, 0.0003, 0.0097, 0.02, 3))
            raw.due()
            assert raw.due() == []
    assert all(raw.decided.values())


def test_two_seconds_of_mute_are_only_the_clock() -> None:
    raw = Raw()
    raw.allow(False)
    assert tags(raw.hear(2)) == [b"TIME"] * 40
    raw.allow(True)
    raw.hear(0.4)
    raw.allow(False)
    assert set(tags(raw.hear(1))) == {b"TIME"}
    raw.allow(True)
    raw.hear(1)
    raw.close()
    assert set(tags(raw.hear(2))) == {b"PART", b"TIME"}


def test_after_a_stall_the_voice_goes_on_at_the_clock() -> None:
    raw = Raw()
    raw.hear(0.9, asks=False)
    raw.look = Seen(target=9)
    raw.hear(0.9, asks=False)
    raw.hear(1)
    raw.hear(2, asks=False)
    frames = raw.due()
    assert frames[0][1][0] == raw.clock()
    assert tags(frames) == [*[b"PCM "] * (RATE // FRAME), b"TIME"]
    assert raw.due() == []
    end = raw.end
    raw.allow(False)
    assert set(raw.hear(0.5)) == {(b"PART", ()), (b"TIME", (end,))}
    raw.at -= 1
    assert set(tags(raw.hear(2))) == {b"TIME"}
    assert end < raw.end


def test_each_time_the_server_turns_the_microphone_off_gives_a_part() -> None:
    raw = Raw()
    raw.off()
    raw.off()
    raw.allow(True)
    raw.at += 3
    assert raw.due() == [(b"PART", ()), (b"PART", ()), (b"TIME", (0,))]
    assert set(tags(raw.hear(0.9))) == {b"TIME", b"PCM "}
    raw.microphone.owe_part()
    raw.owed += 1
    assert set(tags(raw.hear(1))) == {b"PART", b"TIME"}
    raw.off()
    raw.allow(True)
    raw.hear(0.9, asks=False)
    assert tags(raw.due())[:2] == [b"PART", b"PCM "]
    assert read(raw.microphone.part()) == [(b"PART", ())]
    raw.over, raw.spoke = raw.generation, False
    assert set(tags(raw.hear(0.1))) == {b"TIME"}
