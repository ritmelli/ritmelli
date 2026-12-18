from queue import SimpleQueue
from threading import Event as Signal

import numpy as np
import pytest

from ritmelli.audio import run
from ritmelli.audio.effects import (
    DrawWaveform,
    FileReleased,
    LoadDeck,
    StopDeck,
    WaveformDrawn,
    WaveformFailed,
)
from ritmelli.audio.feeder import Decoder, Feed
from ritmelli.audio.feeder_test import Frozen, Tape, opener
from ritmelli.audio.growing import Growing
from ritmelli.audio.messages import RATE, Load
from ritmelli.audio.run_test import detached as detached
from ritmelli.audio.run_waveform_test import attached, encoded
from ritmelli.audio.tuning import WAVE_CACHE
from ritmelli.audio.waveform import Accumulator, Waveforms, columns
from ritmelli.audio.waveform_test import noise
from ritmelli.kernel import Event

REF = "youtube:V2W9QCfYOGU"


@pytest.mark.parametrize("progressive", [False, True])
def test_the_file_draws_once_for_both_screens_while_the_deck_is_still_reading(
    request: pytest.FixtureRequest, progressive: bool
) -> None:
    held, events = Frozen(), SimpleQueue[Event]()
    opened = list[str]()
    audio = noise(1.1, 77)
    file = "next.webm"
    growing = Growing(file)

    def draw(stream: str) -> Decoder:
        opened.append(stream)
        return Tape(audio, None)

    attached(request, opener(held), draw, list[Event]().append).start()
    stream = growing if progressive else file
    run.load_deck(LoadDeck(stream, 0, False, -10, REF, keep_waveform=True), events.put)
    assert held.reading.wait(1)
    if progressive:
        early = DrawWaveform(REF, kept=True)
        run.draw_waveform(early, events.put)
        assert events.get(timeout=1) == WaveformFailed(
            early, "no waveform of the stream was kept"
        )
        assert not opened
        growing.notify(True)
    expected = encoded(columns(audio.mean(axis=1), 12000))
    for lane in ("desk", "phone"):
        ask = DrawWaveform(REF, kept=True, lane=lane)
        run.draw_waveform(ask, events.put)
        assert events.get(timeout=1) == WaveformDrawn(ask, expected)
    assert opened == [file] and not held.closed.is_set()


@pytest.mark.parametrize("stream", ["https://example.org/live", "gone.webm"])
def test_a_stream_or_missing_download_keeps_the_wave_the_deck_already_has(
    request: pytest.FixtureRequest, stream: str
) -> None:
    audio = noise(0.6, 9)
    tape = Tape(audio, None)
    opened = list[str]()

    def draw(path: str) -> Decoder:
        opened.append(path)
        raise FileNotFoundError(path)

    released = SimpleQueue[FileReleased]()

    def post(event: Event) -> None:
        if isinstance(event, FileReleased):
            released.put(event)

    sound = attached(request, opener(tape), draw, post)
    sound.start()
    sound.feed(0, Feed(1, stream, 1, False, False, REF, True))
    sound.send(Load(7, 0, 1, 1))
    assert tape.closed.wait(1)
    events = SimpleQueue[Event]()
    ask = DrawWaveform(REF, kept=True)
    run.draw_waveform(ask, events.put)
    tail = columns(audio.mean(axis=1), RATE)
    expected = np.zeros((30 + len(tail), 3), np.uint8)
    expected[30:] = tail
    assert events.get(timeout=1) == WaveformDrawn(ask, encoded(expected))
    assert opened == ([] if stream.startswith("https:") else [stream])
    sound.halt(0)
    assert released.get(timeout=1) == FileReleased(stream=stream)


def test_a_late_flush_leaves_the_whole_wave_intact_until_eviction() -> None:
    waves = Waveforms()
    partial = Accumulator(0, lambda first, found: waves.write(REF, first, found))
    partial.add(noise(0.3, 8))
    full = columns(noise(0.8, 2).mean(axis=1), RATE)
    waves.finish(REF, full)
    partial.flush()
    kept = waves.get(REF)
    assert kept is not None and np.array_equal(kept, full)
    for index in range(int(WAVE_CACHE)):
        waves.finish(str(index), full)
    assert waves.get(REF) is None
    waves.write(REF, 0, full[:1])
    kept = waves.get(REF)
    assert kept is not None and np.array_equal(kept, full[:1])


def test_stopping_while_the_waveform_opens_keeps_the_file_until_close(
    request: pytest.FixtureRequest,
) -> None:
    deck, wave = Frozen(), Tape(noise(0.6, 9), None)
    opened, resume = Signal(), Signal()
    answers, released = SimpleQueue[Event](), SimpleQueue[tuple[Event, bool]]()

    def post(event: Event) -> None:
        if isinstance(event, FileReleased):
            released.put((event, wave.closed.is_set()))

    def draw(path: str) -> Decoder:
        opened.set()
        assert resume.wait(1)
        return wave

    sound = attached(request, opener(deck), draw, post)
    sound.start()
    run.load_deck(LoadDeck("next.webm", 0, False, -10, REF, keep_waveform=True), post)
    assert deck.reading.wait(1)
    run.draw_waveform(DrawWaveform(REF, kept=True), answers.put)
    try:
        assert opened.wait(1)
        run.stop_deck(StopDeck(), post)
        assert deck.closed.wait(1)
    finally:
        resume.set()
    assert isinstance(answers.get(timeout=1), WaveformDrawn)
    assert released.get(timeout=1) == (FileReleased(stream="next.webm"), True)
    sound.stop()
    assert released.empty()
