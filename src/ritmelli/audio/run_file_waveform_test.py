from queue import SimpleQueue

import pytest

from ritmelli.audio import run
from ritmelli.audio.effects import DrawWaveform, LoadDeck, WaveformDrawn, WaveformFailed
from ritmelli.audio.feeder_test import Tape, opener
from ritmelli.audio.messages import RATE
from ritmelli.audio.run_test import detached as detached
from ritmelli.audio.run_waveform_test import attached, encoded
from ritmelli.audio.sound_test import drawer
from ritmelli.audio.waveform import columns
from ritmelli.audio.waveform_test import noise
from ritmelli.kernel import Event


@pytest.mark.parametrize("keep", [True, False])
def test_only_a_recommendation_keeps_columns_from_a_complete_file(
    request: pytest.FixtureRequest, keep: bool
) -> None:
    audio = noise(1.2, 7)
    tape = Tape(audio, None)
    events = SimpleQueue[Event]()
    attached(request, opener(tape), drawer(), list[Event]().append).start()
    ref = "youtube:abcdefghijk"
    load = LoadDeck("track.webm", 0.0, False, -10.0, ref, keep_waveform=keep)
    run.load_deck(load, events.put)
    assert tape.closed.wait(1)
    asked = DrawWaveform(ref, kept=True)
    run.draw_waveform(asked, events.put)
    answer = events.get(timeout=1)
    if keep:
        assert answer == WaveformDrawn(
            asked, encoded(columns(audio.mean(axis=1), RATE))
        )
    else:
        assert isinstance(answer, WaveformFailed)
