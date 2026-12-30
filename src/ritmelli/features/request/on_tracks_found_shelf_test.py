from dataclasses import replace

import pytest

from ritmelli.audio.effects import DropTransition
from ritmelli.features.autoplay.state import TempoAsked
from ritmelli.features.library.state import LibraryState
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.request.on_tracks_found_next_test import PLAYING
from ritmelli.features.request.on_tracks_found_test import ONE, R1, SIMILAR, found
from ritmelli.features.transition.state import NextChanged, TransitionState
from ritmelli.kernel import Event

VIDEO = Entry("q3", ONE.ref, "One", similar=True)
CHOSEN = replace(SIMILAR, similar=False)


@pytest.mark.parametrize(
    ("ahead", "at", "changed"),
    [(SIMILAR, 0, (NextChanged(),)), (CHOSEN, 1, ())],
)
def test_the_shelf_copy_takes_the_place_of_a_video_prepared_from_farther_down(
    ahead: Entry, at: int, changed: tuple[Event, ...]
) -> None:
    start = PLAYING.put(LibraryState(shelf=(R1,)))
    start = start.put(QueueState(items=(ahead, VIDEO)))
    planning = TransitionState(stage="planning", qid="q3")
    asked = found(start.put(planning), (ONE,), "queue")
    entry = asked.state[QueueState].items[at]
    assert (entry.qid, entry.ref) == ("q3", f"shelf:{R1.id}")
    assert asked.state[TransitionState] == TransitionState(stage="due")
    assert asked.effects == (DropTransition(),)
    assert asked.events == (*changed, TempoAsked())
