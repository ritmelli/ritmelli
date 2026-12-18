from queue import SimpleQueue

import numpy as np
import pytest

from ritmelli.audio import run
from ritmelli.audio.effects import DrawWaveform, FileReleased, WaveformDrawn
from ritmelli.audio.feeder import Decoder, Feed
from ritmelli.audio.feeder_test import Tape, opener
from ritmelli.audio.messages import RATE, Load
from ritmelli.audio.run_test import detached as detached
from ritmelli.audio.run_waveform_test import attached, encoded
from ritmelli.audio.run_whole_waveform_test import REF
from ritmelli.audio.waveform import columns
from ritmelli.audio.waveform_test import noise
from ritmelli.kernel import Event


@pytest.mark.parametrize(
    "stream", ["https://example.org/live", "gone.webm", "broken.webm", "empty.webm"]
)
def test_a_stream_or_missing_download_keeps_the_wave_the_deck_already_has(
    request: pytest.FixtureRequest, stream: str
) -> None:
    audio = noise(0.6, 9)
    tape = Tape(audio, None)
    opened = list[str]()

    def draw(path: str) -> Decoder:
        opened.append(path)
        if path == "gone.webm":
            raise FileNotFoundError(path)
        error = RuntimeError("failed read") if path == "broken.webm" else None
        return Tape(audio[:0], error)

    released = SimpleQueue[FileReleased]()

    def post(event: Event) -> None:
        if isinstance(event, FileReleased):
            released.put(event)

    sound = attached(request, opener(tape), draw, post)
    sound.start()
    sound.feed(1, Feed(1, stream, 1, False, False, REF, True))
    sound.send(Load(7, 1, 1, 1))
    assert tape.closed.wait(1)
    events = SimpleQueue[Event]()
    ask = DrawWaveform(REF, kept=True)
    run.draw_waveform(ask, events.put)
    tail = columns(audio.mean(axis=1), RATE)
    expected = np.zeros((30 + len(tail), 3), np.uint8)
    expected[30:] = tail
    assert events.get(timeout=1) == WaveformDrawn(ask, encoded(expected))
    assert opened == ([] if stream.startswith("https:") else [stream])
    sound.halt(1)
    assert released.get(timeout=1) == FileReleased(stream=stream)
