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
from ritmelli.audio.feeder import Decoder
from ritmelli.audio.feeder_test import Frozen, Tape, opener
from ritmelli.audio.growing import Growing
from ritmelli.audio.messages import RATE
from ritmelli.audio.run_test import detached as detached
from ritmelli.audio.run_transition_race_test import Contended
from ritmelli.audio.run_waveform_test import attached, encoded
from ritmelli.audio.tuning import WAVE_CACHE
from ritmelli.audio.waveform import Accumulator, Waveforms, columns
from ritmelli.audio.waveform_test import noise
from ritmelli.kernel import Event

REF = "youtube:V2W9QCfYOGU"


@pytest.mark.parametrize("progressive", [False, True])
def test_the_file_draws_once_for_both_screens_while_the_deck_is_still_reading(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch, progressive: bool
) -> None:
    lock = Contended()
    monkeypatch.setattr("ritmelli.audio.sound.Lock", lambda: lock)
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
    other = DrawWaveform("youtube:abcdefghijk", kept=True)
    run.draw_waveform(other, events.put)
    assert events.get(timeout=1) == WaveformFailed(
        other, "no waveform of the stream was kept"
    )
    if progressive:
        early = DrawWaveform(REF, kept=True)
        run.draw_waveform(early, events.put)
        assert events.get(timeout=1) == WaveformFailed(
            early, "no waveform of the stream was kept"
        )
        assert not opened
        growing.notify(True)
        lock = Contended()
        monkeypatch.setattr(growing, "_changed", lock)

    def posted(event: Event) -> None:
        events.put(event)
        lock.step("answered")

    expected = encoded(columns(audio.mean(axis=1), 12000))
    ask = DrawWaveform(REF, kept=True, lane="desk")
    with lock:
        run.draw_waveform(ask, posted)
        assert lock.until("waits", "answered") and "waits" in lock.steps
    assert events.get(timeout=1) == WaveformDrawn(ask, expected)
    phone = DrawWaveform(REF, kept=True, lane="phone")
    run.draw_waveform(phone, events.put)
    assert events.get(timeout=1) == WaveformDrawn(phone, expected)
    assert opened == [file] and not held.closed.is_set()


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
