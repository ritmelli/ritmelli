from unittest.mock import Mock

import numpy as np
import pytest

from ritmelli.audio.core.deck import Deck
from ritmelli.audio.feeder import Feed, Feeder
from ritmelli.audio.feeder_test import Tape, feeding, opener
from ritmelli.audio.waveform import Waveforms, columns
from ritmelli.audio.waveform_test import noise


@pytest.mark.parametrize(
    ("path", "keep", "duration", "start"),
    [
        ("file.webm", False, 0.2, 0.0),
        ("file.webm", True, 0.0, 0.0),
        ("file.webm", True, 0.2, 0.5),
        ("https://example.org/live", True, 0.2, 0.0),
    ],
)
def test_only_a_full_read_of_the_temporary_file_can_finish_the_wave(
    path: str, keep: bool, duration: float, start: float
) -> None:
    deck, waves = Deck(32), Waveforms()
    deck.switch(1, start)
    tape = Tape(noise(duration, 3), None)
    waves.write("ref", 0, np.ones((1, 3), np.uint8))
    feeder = Feeder(deck, opener(tape), 32, 32, {}, waves)
    with feeding(feeder):
        feeder.ask(Feed(1, path, start, False, False, "ref", keep))
        assert tape.closed.wait(1)
    assert not waves.whole("ref")


def test_a_read_with_a_whole_wave_skips_analysis(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    analysis = Mock(wraps=columns)
    monkeypatch.setattr("ritmelli.audio.waveform.columns", analysis)
    deck, waves = Deck(32), Waveforms()
    deck.switch(1, 0)
    tape = Tape(noise(0.2, 4), None)
    waves.finish("ref")
    assert not waves.whole("ref")
    waves.finish("ref", np.ones((6, 3), np.uint8))
    feeder = Feeder(deck, opener(tape), 32, 32, {}, waves)
    with feeding(feeder):
        feeder.ask(Feed(1, "next.webm", 0, False, False, "ref", True))
        assert tape.closed.wait(1)
    assert waves.whole("ref")
    analysis.assert_not_called()
