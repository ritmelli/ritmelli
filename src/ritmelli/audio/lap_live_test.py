from collections.abc import Callable
from threading import Event

import numpy as np
import pytest

from ritmelli.audio.core.deck import Deck
from ritmelli.audio.core.meters import Headroom, Laps, Levels
from ritmelli.audio.feeder_test import opener
from ritmelli.audio.lap_test import Fake, Opener, no_dll
from ritmelli.audio.live_input import LiveInput
from ritmelli.audio.live_input_test import buffer
from ritmelli.audio.messages import (
    BLOCK,
    RATE,
    CutVoice,
    MusicGain,
    ReadersChanged,
    RingFailed,
)
from ritmelli.audio.ring import Lap
from ritmelli.audio.ring_test import NOW, opened
from ritmelli.audio.ring_test import text as text
from ritmelli.audio.sound import Metered, Sound
from ritmelli.audio.sound_test import Heard, Realtime, drawer


def test_sound_sends_the_live_tone_to_the_game_and_closes_it_on_stop(text: str) -> None:
    ring, record = opened(text)
    reader = record["leitor"][0]
    reader["dono"][0], reader["batida"][0] = 1, NOW
    tone = np.sin(2 * np.pi * 1000 * np.arange(BLOCK + 13) / RATE).astype(np.float32)
    memory = buffer(len(tone))
    memory[40:].view("<f4")[: len(tone)] = tone
    closed, heard = Event(), Heard()
    sound = Sound(
        lambda: (ring, lambda: None),
        no_dll,
        opener(),
        drawer(),
        12000,
        Realtime(),
        heard,
        None,
        None,
        open_live=lambda: (LiveInput(memory), closed.set),
    )
    sound.send(MusicGain(0))
    sound.send(CutVoice(True))
    sound.start()
    try:
        assert heard.wait(ReadersChanged, 1)
        assert not closed.is_set()
    finally:
        sound.stop()
    assert closed.is_set()
    game = record["dados"][0]
    np.testing.assert_array_equal(game[: len(tone)], np.column_stack((tone, tone)))
    assert not game[len(tone) : 2 * BLOCK].any()


def test_live_retries_and_reports_once_without_disturbing_the_filter(
    capsys: pytest.CaptureFixture[str],
) -> None:
    attempts: list[float] = []
    memory = buffer(1)
    memory[40:].view("<f4")[0] = 0.25

    def open_live() -> tuple[LiveInput, Callable[[], None]]:
        attempts.append(now)
        if now < 2:
            raise ValueError("wrong magic")
        return LiveInput(memory), lambda: None

    ring = Fake(1)
    levels = Levels(0.5)
    mixer = Metered([Deck(4)], levels, {}, lambda: None)
    lap = Lap(
        Opener(ring),
        mixer,
        levels,
        Laps(200),
        Headroom(RATE),
        mixer.outbox,
        mixer.state,
        no_dll,
        open_live,
    )
    for now in (0.0, 0.5, 1.0, 2.0, 3.0):
        ring.waiting = 0
        lap.run(now)
        assert lap.ring
    assert attempts == [0, 1, 2]
    assert capsys.readouterr().err == "wrong magic\n"
    assert ("write", 0.25) in ring.calls and ("closed", None) not in ring.calls
    assert not any(isinstance(event, RingFailed) for event in mixer.outbox)
