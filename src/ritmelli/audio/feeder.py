import contextlib
import math
import sys
import threading
from collections import OrderedDict, deque
from collections.abc import Callable, Sequence
from functools import partial
from queue import Empty, SimpleQueue
from threading import Lock
from time import sleep
from typing import NamedTuple, Protocol, Self, cast

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
from numpy.typing import NDArray

from ritmelli import diagnostics
from ritmelli.audio.core.deck import Deck
from ritmelli.audio.core.mixer import Decoded
from ritmelli.audio.effects import NO_AUDIO
from ritmelli.audio.growing import Growing, streaming
from ritmelli.audio.loudness.meter import Loudness, gain_db
from ritmelli.audio.messages import BLOCK, CHANNELS, RATE, Released
from ritmelli.audio.tuning import (
    LOUDNESS_GUESS_S,
    LOUDNESS_LATE_GUESS_S,
    SWAP_PREROLL_S,
    SWAP_WINDOW,
)
from ritmelli.audio.waveform import Accumulator, Waveforms


class Decoder(Protocol):
    def read(self, frames: int) -> NDArray[np.float32] | None: ...

    def close(self) -> None: ...


type OpenDecoder = Callable[[str, float], Decoder]


class Claimed:
    def __init__(self, decoder: Decoder, drop: Callable[[], None]) -> None:
        self._decoder = decoder
        self._drop = drop
        self._first = threading.Lock()

    def read(self, frames: int) -> NDArray[np.float32] | None:
        return self._decoder.read(frames)

    def close(self) -> None:
        if self._first.acquire(blocking=False):
            self._decoder.close()
            self._drop()


class Claims:
    def __init__(self) -> None:
        self._changes = deque[tuple[str, int]]()
        self._held: dict[str, int] = {}

    def track(self, stream: str, decoder: Decoder) -> Decoder:
        self.hold(stream)
        return Claimed(decoder, partial(self.drop, stream))

    def hold(self, stream: str) -> None:
        self._changes.append((stream, 1))

    def drop(self, stream: str) -> None:
        self._changes.append((stream, -1))

    def released(self) -> list[Released]:
        gone: list[Released] = []
        while self._changes:
            stream, step = self._changes.popleft()
            left = self._held.pop(stream, 0) + step
            if left:
                self._held[stream] = left
            else:
                gone.append(Released(stream))
        return gone


class NoAudio(EOFError):
    expected = True


class Swappable:
    def __init__(self, decoder: Decoder) -> None:
        self._decoder = decoder
        self._held = self._tail = np.zeros((0, CHANNELS), np.float32)
        self.again = 0

    def read(self, frames: int) -> NDArray[np.float32] | None:
        more = self._decoder.read(frames)
        held = self._held if more is None else np.concatenate([self._held, more])
        self._tail, self._held = held[:frames], held[frames:]
        return self._tail if len(self._tail) else None

    def close(self) -> None:
        self._decoder.close()

    def unread(self, frames: NDArray[np.float32]) -> None:
        self._tail = self._tail[: len(self._tail) - len(frames)]
        self._held = np.concatenate([frames, self._held])
        self.again = len(frames)

    def swap(self, decoder: Decoder, lead: float) -> None:
        tail, skip = self._tail, round(lead * RATE)
        try:
            read = decoder.read(skip + int(SWAP_WINDOW))
            if read is None:
                raise NoAudio("the new stream gave no audio from there")
            start = skip - min(skip, int(SWAP_WINDOW))
            found = sliding_window_view(read[start:], len(tail), axis=0)
            at = start + len(tail) + np.flatnonzero((found == tail.T).all(axis=(1, 2)))
            held = read[at[np.abs(at - skip).argmin()] :] if len(at) else read[skip:]
        except Exception:
            decoder.close()
            raise
        old, self._decoder, self._held = self._decoder, decoder, held
        old.close()


class Feed(NamedTuple):
    generation: int
    stream: str
    seconds: float
    measure: bool
    repeat: bool
    tag: str | None = None
    keep_waveform: bool = False
    retry_before: float = 0.0

    def saved(self, stream: str) -> Self:
        return self._replace(stream=stream, measure=False, keep_waveform=False)


class Kept(NamedTuple):
    generation: int
    seconds: float
    first: int
    blocks: Sequence[NDArray[np.float32]]
    ended: bool
    lufs: float | None
    bent: tuple[int, Sequence[float]] | None = None


def relabel(
    bent: tuple[int, Sequence[float]] | None, first: int, seconds: Sequence[float]
) -> tuple[int, list[float]]:
    start = first if bent is None else min(bent[0], first)
    earlier = () if bent is None else bent[1][: first - start]
    return start, [*earlier, *seconds]


class Measuring:
    def __init__(
        self, deck: Deck, feed: Feed, measures: dict[str, tuple[float, bool]]
    ) -> None:
        self._deck = deck
        self._feed = feed
        self._measures = measures
        self._key = feed.tag or feed.stream
        _, whole = measures.get(self._key, (None, False))
        self.on = feed.measure and not whole and streaming(feed.stream)
        self._said: tuple[float, bool] | None = None
        self._loudness = Loudness()
        self._guesses = [LOUDNESS_GUESS_S, LOUDNESS_LATE_GUESS_S]

    @property
    def lufs(self) -> float | None:
        kept = self._measures.get(self._key)
        return None if kept is None else kept[0]

    def aim(self) -> None:
        match self._measures.get(self._key):
            case (lufs, whole) if self._feed.measure and (lufs, whole) != self._said:
                self._said = (lufs, whole)
                self._deck.measured(self._feed.generation, lufs, gain_db(lufs), whole)
            case _:
                pass

    def hear(self, block: NDArray[np.float32]) -> None:
        if not self.on:
            return
        self._loudness.hear(block)
        if self._guesses and self._loudness.seconds >= self._guesses[0]:
            del self._guesses[0]
            self._report(False)

    def stop(self, whole: bool) -> None:
        if self.on and (whole or self._guesses):
            self._report(whole)

    def _report(self, whole: bool) -> None:
        lufs = self._loudness.lufs()
        _, kept_whole = self._measures.get(self._key, (None, False))
        if lufs is not None and (whole or not kept_whole):
            self._measures[self._key] = (lufs, whole)


class Reading:
    def __init__(
        self,
        deck: Deck,
        feed: Feed,
        prepared: int | None,
        measures: dict[str, tuple[float, bool]],
    ) -> None:
        self.feed = feed
        self.measuring = Measuring(deck, feed, measures)
        self.waiting = deque[NDArray[np.float32]]()
        self.count = 0
        self.kept: tuple[int, list[NDArray[np.float32]]] | None = None
        self.ended = False
        self.whole = feed.seconds == 0
        self.dropped = False
        self.prepared = prepared
        self.sent = 0
        self.shift = 0
        self.bent: tuple[int, Sequence[float]] | None = None

    def stopped(self, frames: int, started_over: str | None) -> None:
        feed, read = self.feed, frames or self.count * BLOCK
        complete = isinstance(feed.stream, Growing) and frames
        ends_there = complete or feed.stream == started_over
        early = feed.seconds + read / RATE < feed.retry_before
        self.dropped = early and streaming(feed.stream) and not ends_there

    def second(self) -> float:
        bent, block = self.bent, self.count - len(self.waiting)
        if bent is None or block < bent[0]:
            return math.nan
        return bent[1][block - bent[0]]


class Feeder:
    def __init__(
        self,
        deck: Deck,
        open_decoder: OpenDecoder,
        ahead: int,
        stream_ahead: int,
        measures: dict[str, tuple[float, bool]],
        waves: Waveforms | None = None,
    ) -> None:
        self._deck = deck
        self._open = open_decoder
        self._ahead = ahead
        self._stream_ahead = stream_ahead
        self._capacity = deck.space()
        self._asked: SimpleQueue[Feed] = SimpleQueue()
        self._wanted: tuple[int, bool] | None = None
        self._running: Callable[[], bool] = lambda: False
        self._decoder: Decoder | None = None
        self._waves = Waveforms() if waves is None else waves
        self._keeping: int | None = None
        self._reading: Reading | None = None
        self._prepared: dict[int, int] = {}
        self._cued: tuple[int, float] | None = None
        self._swaps: dict[int, tuple[str, float]] = {}
        self._saved: int | None = None
        self._started_over: str | None = None
        self.taken: int | None = None
        self._measures = measures
        self._bending = Lock()

    def ask(self, feed: Feed) -> None:
        self._wanted = (feed.generation, feed.repeat)
        self.close_current()
        self._asked.put(feed)

    def halt(self) -> None:
        self._wanted = None
        self.close_current()

    def set_repeat(self, on: bool) -> None:
        wanted = self._wanted
        if wanted is not None:
            self._wanted = (wanted[0], on)

    def keep(self, generation: int) -> None:
        self._keeping = generation

    def kept(self) -> Kept | None:
        reading = self._reading
        if reading is None or reading.feed.generation != self._keeping:
            return None
        ended, kept = reading.ended, reading.kept
        if kept is None or self._cut(reading):
            return None
        first, blocks = kept
        feed, lufs = reading.feed, reading.measuring.lufs
        seconds, bent = feed.seconds + reading.shift / RATE, reading.bent
        return Kept(feed.generation, seconds, first, [*blocks], ended, lufs, bent)

    def forget(self) -> None:
        self._keeping = None

    def prepare(self, feed: Feed, blocks: int) -> None:
        self._prepared = {feed.generation: blocks}
        self.keep(feed.generation)
        self.ask(feed)

    def cue(self, generation: int, seconds: float) -> None:
        self._cued = (generation, seconds)
        self.forget()

    def swap(self, feed: Feed, before: float) -> None:
        self._saved = feed.generation
        self._swaps = {feed.generation: (feed.stream, before)}

    def bend(
        self,
        generation: int,
        first: int,
        blocks: Sequence[NDArray[np.float32]],
        seconds: Sequence[float],
    ) -> bool:
        with self._bending:
            reading = self._reading
            if reading is None or reading.feed.generation != generation:
                return False
            ended, waiting = reading.ended, reading.waiting
            stays = first - (reading.count - len(waiting))
            if not ended or not self._reaches(reading, -stays, blocks, seconds):
                return False
            while len(waiting) > max(stays, 0):
                waiting.pop()
            waiting.extend(blocks[max(-stays, 0) :])
            reading.count = first + len(blocks)
            reading.bent = relabel(reading.bent, first, seconds)
            if reading.kept is not None:
                reading.kept[1][first - reading.kept[0] :] = blocks
            if not waiting:
                self._deck.end(generation, reading.sent)
            return True

    def _reaches(
        self,
        reading: Reading,
        on_deck: int,
        blocks: Sequence[NDArray[np.float32]],
        seconds: Sequence[float],
    ) -> bool:
        if on_deck <= 0:
            return True
        offer = self._deck.offer(on_deck, blocks[:on_deck], seconds[:on_deck])
        self._until(reading.feed, lambda: self._deck.answer(offer) is not None)
        accepted = self._deck.answer(offer) is True
        self._deck.withdraw()
        if accepted:
            before = math.ceil(reading.sent / BLOCK) - on_deck
            reading.sent = before * BLOCK + sum(map(len, blocks[:on_deck]))
        return accepted

    def close_current(self) -> None:
        decoder = self._decoder
        if decoder is not None:
            threading.Thread(target=decoder.close).start()

    def run(self, running: Callable[[], bool]) -> None:
        self._running = running
        while running():
            with contextlib.suppress(Empty):
                self._play(self._asked.get(timeout=BLOCK / RATE))

    def _play(self, feed: Feed) -> None:
        while self._wants(feed) and (last := self._pass(feed)) is not None:
            self.forget()
            self._swaps.pop(feed.generation, None)
            self._deck.again(feed.generation)
            feed = last._replace(seconds=0.0, measure=False)
        self._reading = None

    def _pass(self, feed: Feed) -> Feed | None:
        reading = self._reading = Reading(
            self._deck,
            feed,
            self._prepared.pop(feed.generation, None),
            self._measures,
        )
        try:
            decoder = Swappable(self._open(feed.stream, feed.seconds))
        except Exception as error:
            self._failed(feed, error, "feeder.open")
            self._publish(reading, 0, str(error))
            return None
        self._decoder = decoder
        try:
            frames, reason = self._read(reading, decoder)
            if frames and self._wanted == (feed.generation, True):
                return self._again(reading)
            self._publish(reading, frames, reason)
        finally:
            self._decoder = None
            decoder.close()
        rewound = reading.sent and self._until(feed, partial(self._rewound, reading))
        return self._again(reading) if rewound else None

    def _again(self, reading: Reading) -> Feed:
        if reading.dropped:
            if reading.feed.generation != self.taken:
                self._started_over = reading.feed.stream
            reading.measuring.stop(reading.whole)
            reading.measuring.aim()
        return reading.feed

    def _read(self, reading: Reading, decoder: Swappable) -> tuple[int, str]:
        feed = reading.feed
        live = streaming(feed.stream)
        key = feed.tag or feed.stream
        limit = self._stream_ahead if live else self._ahead
        accumulator = None
        frames = 0
        reason = NO_AUDIO
        try:
            while (
                self._wants(feed)
                and (block := self._next(reading, decoder, frames)) is not None
            ):
                new, decoder.again = block[decoder.again :], 0
                if (live or reading.feed.keep_waveform) and not self._waves.whole(key):
                    if accumulator is None:
                        write = partial(self._waves.write, key)
                        accumulator = Accumulator(feed.seconds, write)
                    accumulator.add(new)
                self._hold(reading, block)
                self._until(feed, partial(self._may_read, reading, limit))
                frames += len(new)
                if len(new):
                    reading.measuring.hear(new)
        except Exception as error:
            self._failed(feed, error, "feeder.read")
            reason = str(error)
            reading.whole = False
            if isinstance(reading.feed.stream, Growing):
                frames = 0
        finally:
            if accumulator is not None:
                accumulator.flush()
        reading.stopped(frames, self._started_over)
        if self._wants(feed):
            if reading.whole and reading.feed.keep_waveform and frames and not live:
                self._waves.finish(key)
            reading.measuring.stop(reading.whole and not reading.dropped)
        reading.ended = True
        self._until(feed, partial(self._drained, reading))
        return frames, reason

    def _next(
        self, reading: Reading, decoder: Swappable, frames: int
    ) -> NDArray[np.float32] | None:
        feed = reading.feed
        swap = self._swaps.pop(feed.generation, None)
        seconds = feed.seconds + (frames - decoder.again) / RATE
        if swap is not None and seconds < swap[1]:
            opened = max(seconds - SWAP_PREROLL_S, 0.0)
            try:
                decoder.swap(self._open(swap[0], opened), seconds - opened)
                reading.feed = feed.saved(swap[0])
                reading.measuring.on = False
            except Exception as error:
                diagnostics.fault(error, "feeder.swap")
                print(f"the deck keeps its stream: {error}", file=sys.stderr)
        return decoder.read(BLOCK)

    def _hold(self, reading: Reading, block: NDArray[np.float32]) -> None:
        reading.waiting.append(block)
        reading.count += 1
        kept = reading.kept
        if kept is not None:
            kept[1].append(block)

    def _may_read(self, reading: Reading, limit: int) -> bool:
        prepared = self._holding(reading)
        if prepared is not None:
            return reading.count < prepared
        return self._fill(reading, limit) or reading.kept is not None

    def _drained(self, reading: Reading) -> bool:
        with self._bending:
            return self._holding(reading) is None and self._fill(reading, self._ahead)

    def _holding(self, reading: Reading) -> int | None:
        cued = self._cued
        if (
            reading.prepared is not None
            and cued is not None
            and cued[0] == reading.feed.generation
        ):
            self._go_on(reading, cued[1])
            reading.prepared = None
        self._serve(reading)
        return reading.prepared

    def _go_on(self, reading: Reading, seconds: float) -> None:
        frame = round((seconds - reading.feed.seconds) * RATE)
        block, reading.shift = divmod(frame, BLOCK)
        rest = [np.zeros((0, CHANNELS), np.float32), *[*reading.waiting][block:]]
        flat = np.concatenate(rest)[reading.shift :]
        end = len(flat) if reading.ended else len(flat) - len(flat) % BLOCK
        reading.waiting = deque(flat[n : n + BLOCK] for n in range(0, end, BLOCK))
        reading.count = block + len(reading.waiting)
        cast(Swappable, self._decoder).unread(flat[end:])

    def _fill(self, reading: Reading, limit: int) -> bool:
        waiting = reading.waiting
        while waiting and self._put(reading, waiting[0], limit):
            reading.sent += len(waiting.popleft())
        return not waiting

    def _rewound(self, reading: Reading) -> bool:
        self._serve(reading)
        if reading.waiting and self._drained(reading):
            self._deck.end(reading.feed.generation, reading.sent)
        return self._deck.clear_end() and self._deck.failed is None

    def _cut(self, reading: Reading) -> bool:
        saved = self._saved == reading.feed.generation
        return reading.dropped and reading.prepared is None and not saved

    def _serve(self, reading: Reading) -> None:
        reading.measuring.aim()
        generation, cut = reading.feed.generation, self._cut(reading)
        self._deck.cut_generation = generation if cut else None
        if cut or self._keeping != generation:
            reading.kept = None
        elif reading.kept is None:
            blocks = [*self._deck.pending(generation), *reading.waiting]
            reading.kept = (reading.count - len(blocks), blocks)

    def _put(self, reading: Reading, block: NDArray[np.float32], limit: int) -> bool:
        kept = self._capacity - self._deck.space()
        at = reading.second()
        return kept < limit and self._deck.put(reading.feed.generation, block, at)

    def _publish(self, reading: Reading, frames: int, reason: str) -> None:
        feed = reading.feed
        if not self._until(feed, lambda: self._deck.generation == feed.generation):
            return
        if frames:
            self._deck.end(feed.generation, reading.sent)
        else:
            self._deck.fail(feed.generation, reason)

    def _failed(self, feed: Feed, error: Exception, where: str) -> None:
        if self._wants(feed):
            diagnostics.fault(error, where)

    def _wants(self, feed: Feed) -> bool:
        wanted = self._wanted
        return self._running() and wanted is not None and wanted[0] == feed.generation

    def _until(self, feed: Feed, ready: Callable[[], bool]) -> bool:
        while self._wants(feed) and not ready():
            sleep(BLOCK / RATE)
        return self._wants(feed)


class QuickSoundBank:
    def __init__(
        self, open_decoder: OpenDecoder, claims: Claims, cache: int, cache_mb: int
    ) -> None:
        self._open = open_decoder
        self._claims = claims
        self._cache_sounds = cache
        self._cache_bytes = cache_mb * 2**20
        self.slots: dict[int, Decoded] = {}
        self._streams: dict[int, str] = {}
        self._decoded = deque[tuple[str, float, NDArray[np.float32]]]()
        self._cache = OrderedDict[tuple[str, float], NDArray[np.float32]]()

    def load(self, slot: int, stream: str, seconds: float) -> None:
        self._claims.hold(stream)
        self._streams[slot] = stream
        audio = self._cached(stream, seconds)
        decoded = self.slots[slot] = Decoded(audio)
        if audio is None:
            threading.Thread(
                target=self._decode, args=(slot, decoded, stream, seconds), daemon=True
            ).start()

    def release(self, slot: int) -> None:
        del self.slots[slot]
        self._claims.drop(self._streams.pop(slot))

    def cache(self, stream: str, seconds: float, audio: NDArray[np.float32]) -> None:
        self._decoded.append((stream, seconds, audio))

    def _cached(self, stream: str, seconds: float) -> NDArray[np.float32] | None:
        cache = self._cache
        while self._decoded:
            kept_stream, kept_seconds, kept = self._decoded.popleft()
            cache[kept_stream, kept_seconds] = kept
        while (
            len(cache) > self._cache_sounds
            or sum(kept.nbytes for kept in cache.values()) > self._cache_bytes
        ):
            cache.popitem(last=False)
        audio = cache.get((stream, seconds))
        if audio is not None:
            cache.move_to_end((stream, seconds))
        return audio

    def _decode(self, slot: int, decoded: Decoded, stream: str, seconds: float) -> None:
        frames = int(seconds * RATE)
        blocks = [np.zeros((0, CHANNELS), np.float32)]
        got = 0
        try:
            decoder = self._open(stream, 0.0)
            try:
                while (
                    self.slots.get(slot) is decoded
                    and got < frames
                    and (block := decoder.read(min(BLOCK, frames - got))) is not None
                ):
                    blocks.append(block)
                    got += len(block)
            finally:
                decoder.close()
        except Exception as error:
            diagnostics.fault(error, "feeder.quick_sound")
        audio = np.concatenate(blocks)
        if self.slots.get(slot) is decoded:
            if got:
                self.cache(stream, seconds, audio)
            else:
                diagnostics.reason("quick_sound.silent")
        decoded.audio = audio
