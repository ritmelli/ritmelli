from dataclasses import replace

import pytest

from ritmelli.audio.effects import Plan
from ritmelli.features.autoplay.state import AutoplayState, VideoTempo
from ritmelli.features.library.state import Tempo
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.spread_tempo import spread_tempo
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import Armed, TransitionState
from ritmelli.kernel import State

MEASURED = Tempo(127.46, None)
VIDEO = "youtube:aaaaaaaaaaa"
EMPTY = State().put(QueueState()).put(PlaybackState()).put(TransitionState())
KNOWN = EMPTY.put(AutoplayState(analyzed=(VideoTempo(VIDEO, MEASURED),)))
PLAN = Plan(False, 0, 0, 0, 1, 0, 0, 0, 8, 8, 0, 1, 8, None, None, None, None)
ENTRY = Entry("q1", VIDEO, "A")
TRACK = Track(VIDEO, "A")
OTHER = Entry("q2", "youtube:bbbbbbbbbbb", "B")
NOW = replace(ENTRY, tempo=MEASURED)


@pytest.mark.parametrize(
    ("copy", "spread"),
    [
        (QueueState(items=(ENTRY, OTHER)), QueueState(items=(NOW, OTHER))),
        (
            QueueState(history=(TRACK,)),
            QueueState(history=(replace(TRACK, tempo=MEASURED),)),
        ),
        (
            PlaybackState(TRACK, "playing"),
            PlaybackState(replace(TRACK, tempo=MEASURED), "playing"),
        ),
        (
            TransitionState(stage="armed", armed=Armed(ENTRY, PLAN)),
            TransitionState(stage="armed", armed=Armed(NOW, PLAN)),
        ),
    ],
)
def test_a_measured_tempo_reaches_each_copy_of_its_video(
    copy: QueueState | PlaybackState | TransitionState,
    spread: QueueState | PlaybackState | TransitionState,
) -> None:
    assert spread_tempo(KNOWN.put(copy)) == KNOWN.put(spread)

    def held(state: State) -> State:
        return state.put(
            replace(state[TransitionState], stage="finding", qid="q2", burst="changed")
        )

    assert spread_tempo(held(KNOWN.put(copy))) == held(KNOWN.put(spread))


def test_the_deck_keeps_its_tempo_once_its_record_is_deleted() -> None:
    deck = PlaybackState(Track("shelf:r2", "Gone", tempo=Tempo(101.0, 102.0)))
    assert spread_tempo(KNOWN.put(deck)) == KNOWN.put(deck)


def test_a_measured_tempo_reaches_a_live_link_by_its_video() -> None:
    link = "youtube:https://www.youtube.com/live/aaaaaaaaaaa?si=deck"
    live = Entry("q1", link, "Live", video="aaaaaaaaaaa")
    queue = QueueState(items=(live,))
    spread = QueueState(items=(replace(live, tempo=MEASURED),))
    assert spread_tempo(KNOWN.put(queue)) == KNOWN.put(spread)
