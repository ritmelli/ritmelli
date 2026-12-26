from collections import deque

import numpy as np

from ritmelli.audio.core.deck import Deck
from ritmelli.audio.core.meters import Levels
from ritmelli.audio.core.mixer import Mixer
from ritmelli.audio.core.mixer_test import TUNING
from ritmelli.audio.core.splice import Splice
from ritmelli.audio.messages import (
    AudioCommand,
    AudioEvent,
    CancelTransition,
    HandedOver,
    Load,
    SpliceDone,
    Started,
    StartTransition,
    Starved,
    TransitionLate,
)


def transition(token: int, latest_block: int) -> StartTransition:
    return StartTransition(
        token=token,
        out_deck=0,
        in_deck=1,
        in_token=9,
        in_generation=4,
        in_from_block=0,
        in_seconds=30.0,
        in_db=0.0,
        at_block=1,
        latest_block=latest_block,
        splice_generation=5,
    )


def test_a_transition_by_name_gives_each_answer_and_starved_with_no_block() -> None:
    a, splice = Deck(2), Splice(1)
    splice.write(0, np.zeros((480, 2), np.float32), 29.99)
    splice.seal(5, 1)
    load = Load(token=1, deck=0, generation=1, seconds=0.0)
    late, cancel = transition(2, 0), CancelTransition(token=3)
    inbox = deque[AudioCommand](
        [load, late, transition(3, 1), cancel, transition(4, 1)]
    )
    outbox = deque[AudioEvent]()
    mixer = Mixer([a, Deck(2)], splice, Levels(0.5), inbox, outbox, {}, *TUNING)
    mixer.render()
    assert a.put(1, np.zeros((480, 2), np.float32))
    for _ in range(3):
        mixer.render()
    assert list(outbox) == [
        TransitionLate(token=2),
        SpliceDone(token=3, frame=0, seconds=30.0, whole=False),
        Started(token=1, frame=480, seconds=0.0),
        HandedOver(token=4, frame=960, seconds=29.99, out_seconds=0.01),
        SpliceDone(token=4, frame=1440, seconds=30.0, whole=True),
        Starved(token=9, frame=1440),
    ]
