from queue import SimpleQueue

import numpy as np
import pytest

from ritmelli.audio import run
from ritmelli.audio.effects import DrawWaveform, LoadDeck, WaveformDrawn, WaveformFailed
from ritmelli.audio.feeder import Decoder, Feed
from ritmelli.audio.feeder_test import Frozen, Tape, opener
from ritmelli.audio.growing import Growing
from ritmelli.audio.messages import RATE, Load
from ritmelli.audio.run_waveform_test import attached, encoded
from ritmelli.audio.waveform import columns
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
    for lane in ("desk", "phone", "desk"):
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

    sound = attached(request, opener(tape), draw, list[Event]().append)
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
