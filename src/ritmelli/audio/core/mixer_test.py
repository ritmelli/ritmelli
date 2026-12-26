from collections import deque

import numpy as np

from ritmelli.audio.core.deck import Deck
from ritmelli.audio.core.meters import Levels
from ritmelli.audio.core.mixer import Decoded, Mixer
from ritmelli.audio.core.splice import Splice
from ritmelli.audio.messages import (
    BLOCK,
    CHANNELS,
    AudioCommand,
    AudioEvent,
    Ended,
    Failed,
    Load,
    MusicGain,
    Started,
    Unload,
)

TUNING = (6.0, 96, 0.15, 8, 0.4, 880.0, -18.0, 0.02, 20.0)


class Parts:
    def __init__(self, *commands: AudioCommand) -> None:
        self.deck = Deck(4)
        self.levels = Levels(0.5)
        self.inbox: deque[AudioCommand] = deque(commands)
        self.outbox: deque[AudioEvent] = deque()
        self.slots: dict[int, Decoded] = {}
        self.mixer = Mixer(
            [self.deck],
            Splice(0),
            self.levels,
            self.inbox,
            self.outbox,
            self.slots,
            *TUNING,
        )

    def put(self, *values: float) -> None:
        for value in values:
            block = np.full((BLOCK, CHANNELS), value, np.float32)
            assert self.deck.put(self.deck.generation, block)

    def play(self, *values: float) -> list[float]:
        self.put(*values)
        return [float(self.mixer.render().game[-1, 0]) for _ in values]


def test_the_first_block_of_a_load_says_started_at_its_frame_and_second() -> None:
    parts = Parts(Load(7, 0, 1, 5.0))
    parts.mixer.render()
    parts.play(0.5)
    assert list(parts.outbox) == [Started(7, BLOCK, 5.0)]


def test_after_a_new_load_no_block_of_the_older_generation_sounds() -> None:
    parts = Parts(MusicGain(1.0), Load(1, 0, 1, 0.0))
    parts.mixer.render()
    parts.put(0.25, 0.25)
    assert parts.play(0.25) == [0.25]
    parts.inbox.append(Load(2, 0, 2, 0.0))
    assert not parts.mixer.render().game.any()


def test_the_end_says_ended_once_at_the_second_where_the_track_stops() -> None:
    parts = Parts(Load(3, 0, 1, 2.0))
    parts.mixer.render()
    parts.put(0.5)
    parts.deck.end(1, BLOCK)
    for _ in range(3):
        parts.mixer.render()
    ended = Ended(3, 2 * BLOCK, 2.0 + BLOCK / 48000)
    assert list(parts.outbox) == [Started(3, BLOCK, 2.0), ended]


def test_a_load_that_fails_before_its_first_block_says_failed_once() -> None:
    parts = Parts(Load(4, 0, 1, 0.0))
    parts.deck.fail(1, "the stream gave no audio")
    parts.mixer.render()
    parts.mixer.render()
    assert list(parts.outbox) == [Failed(4, "the stream gave no audio")]


def test_unload_silences_the_deck() -> None:
    parts = Parts(MusicGain(1.0), Load(5, 0, 1, 0.0))
    parts.mixer.render()
    parts.put(0.5)
    assert parts.play(0.5) == [0.5]
    parts.inbox.append(Unload(6, 0))
    assert not parts.mixer.render().game.any()


def test_silent_until_the_first_music_gain_then_scaled_and_clipped() -> None:
    parts = Parts(Load(1, 0, 1, 0.0))
    parts.mixer.render()
    assert parts.play(0.5) == [0.0]
    parts.inbox.append(MusicGain(0.5))
    loud = np.tile(np.array([4.0, -4.0], np.float32), (BLOCK, 1))
    assert parts.deck.put(1, loud) and parts.deck.put(1, loud)
    parts.mixer.render()
    assert (parts.mixer.render().game == [1.0, -1.0]).all()
    assert parts.levels.now == {"track": 2.0, "mic": 0.0, "out": 1.0}
