from dataclasses import replace

from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.on_similar_ordered_after_end import (
    similar_ordered_after_end,
)
from ritmelli.features.queue.on_waited_test import WENT
from ritmelli.features.queue.state import Entry, QueueState, SimilarOrderedAfterEnd
from ritmelli.features.transition.state import DeckChanged
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import Resolve

TOLD = SimilarOrderedAfterEnd()
DECK = Track("youtube:seed0000000", "Seed", 200.0)


def entry(qid: str, video: str, /) -> Entry:
    similar = Entry(qid, f"youtube:{video}", video, 200.0, "Channel", similar=True)
    return replace(similar, from_youtube=True)


def test_an_ended_deck_goes_on_to_the_first_entry_as_one_a_skip_left_empty() -> None:
    first, second = entry("q0", "fits0000001"), entry("q1", "fits0000002")
    queued = State().put(QueueState(items=(first, second), next_qid=2))
    ended = queued.put(PlaybackState(DECK, "ended"))
    track = Track(
        first.ref, first.title, 200.0, "Channel", video="fits0000001", similar=True
    )
    track = replace(track, from_youtube=True)
    loading = PlaybackState(track, "loading", anchor=Anchor(0, 0.0), starting=True)
    waits = replace(WENT, track=track, entry=first)
    left = QueueState((second,), (DECK,), played=(DECK.ref,), next_qid=2, waiting=waits)
    loaded = (Resolve(first.ref, lane="deck.load", similar=True),)
    moved = (DeckChanged(moved=True),)
    after = ended.put(loading).put(left).put(AutoplayState(last_similar=first.ref))
    assert similar_ordered_after_end(ended, TOLD) == Outcome(after, loaded, moved)
    skipped = State().put(PlaybackState()).put(AutoplayState())
    skipped = skipped.put(replace(queued[QueueState], stopped_empty=True))
    on = similar_ordered_after_end(skipped, TOLD)
    alone = replace(left, history=(), played=())
    assert on == Outcome(after.put(alone), loaded, moved)
    stopped = skipped.put(queued[QueueState])
    assert similar_ordered_after_end(stopped, TOLD) == Outcome(stopped)
    paused = queued.put(PlaybackState(DECK, "paused"))
    assert similar_ordered_after_end(paused, TOLD) == Outcome(paused)
    empty = State().put(PlaybackState(DECK, "ended"))
    assert similar_ordered_after_end(empty, TOLD) == Outcome(empty)
