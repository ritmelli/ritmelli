from dataclasses import replace

from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.on_next_changed import next_changed
from ritmelli.features.transition.on_resolve_failed_again_test import CHOSEN
from ritmelli.features.transition.on_resolved import resolved
from ritmelli.features.transition.on_waited import waited
from ritmelli.features.transition.on_waited_test import ENDED, PLAYING
from ritmelli.features.transition.state import NextChanged, TransitionState
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import Resolve, Resolved

ALBUM = "youtube:album000001"
SWAPPED = State().put(QueueState(items=(Entry("q3", ALBUM, "Song"),)))
CLIP_LOOKUP = Resolve("youtube:clip0000001", lane="transition.next")
LOOKUP = Resolve(ALBUM, lane="transition.next")
FINDING = TransitionState(stage="finding", qid="q3")


def test_the_album_track_is_looked_up_and_the_clip_stream_prepares_nothing() -> None:
    state = SWAPPED.put(FINDING)
    assert resolved(state, Resolved(CLIP_LOOKUP, "memory:clip")) == Outcome(state)
    due = SWAPPED.put(TransitionState(stage="due"))
    assert next_changed(due, NextChanged()) == Outcome(state, effects=(LOOKUP,))
    due = PLAYING.put(QueueState(items=(replace(CHOSEN, ref=ALBUM),)))
    ended = waited(due, ENDED)
    changed = next_changed(ended.state, NextChanged())
    assert (*ended.effects, *changed.effects) == (LOOKUP,)
