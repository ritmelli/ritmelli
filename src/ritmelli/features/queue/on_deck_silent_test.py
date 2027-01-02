from dataclasses import replace
from typing import Literal

import pytest

from ritmelli.audio.effects import NO_AUDIO
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.on_deck_ended_test import Q1
from ritmelli.features.queue.on_deck_failed import deck_failed
from ritmelli.features.queue.on_deck_requested_test import BACKUP, DECK, LINK
from ritmelli.features.queue.on_deck_stream_test import DENIED
from ritmelli.features.queue.state import QueueState
from ritmelli.sources.effects import Resolve

CUT = QueueState((Q1,), retrying=LINK, retries=1)


@pytest.mark.parametrize("status", ("loading", "paused"))
def test_a_cut_song_with_no_sound_left_gives_way_paused_or_not(
    status: Literal["loading", "paused"],
) -> None:
    cut = DECK.put(CUT).put(replace(DECK[PlaybackState], status=status))
    gone = deck_failed(cut, replace(DENIED, reason=NO_AUDIO))
    assert gone.effects == (Resolve(Q1.ref, lane="deck.load"),)
    assert gone.state[PlaybackState].status == status


@pytest.mark.parametrize(
    "queue,repeat,reason",
    (
        (replace(CUT, items=()), False, NO_AUDIO),
        (replace(CUT, retries=0), False, NO_AUDIO),
        (CUT, True, NO_AUDIO),
        (CUT, False, DENIED.reason),
    ),
)
def test_a_song_last_in_line_or_not_cut_or_on_repeat_or_refused_waits(
    queue: QueueState, repeat: bool, reason: str
) -> None:
    deck = replace(DECK[PlaybackState], status="paused", repeat=repeat)
    waits = deck_failed(DECK.put(queue).put(deck), replace(DENIED, reason=reason))
    assert waits.reply_on == replace(BACKUP, stream_error=reason)
