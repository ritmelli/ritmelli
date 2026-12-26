from dataclasses import replace

from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.on_similar_ordered_after_end import (
    similar_ordered_after_end,
)
from ritmelli.features.queue.state import (
    Entry,
    QueueState,
    SimilarOrderedAfterEnd,
    Waiting,
)
from ritmelli.features.transition.state import DeckChanged
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import Resolve

TOLD = SimilarOrderedAfterEnd()
DECK = Track("youtube:seed0000000", "Seed", 200.0)


def entry(qid: str, video: str, /) -> Entry:
    return Entry(qid, f"youtube:{video}", video, 200.0, "Channel", similar=True)


def test_an_ended_deck_goes_on_to_the_first_entry_and_one_on_pause_waits() -> None:
    first, second = entry("q0", "fits0000001"), entry("q1", "fits0000002")
    queued = State().put(QueueState(items=(first, second), next_qid=2))
    ended = queued.put(PlaybackState(DECK, "ended"))
    track = Track(
        first.ref, first.title, 200.0, "Channel", video="fits0000001", similar=True
    )
    loading = PlaybackState(track, "loading", anchor=Anchor(0, 0.0), starting=True)
    left = QueueState(items=(second,), history=(DECK,), played=(DECK.ref,), next_qid=2)
    loaded = (Resolve(first.ref, lane="deck.load", similar=True),)
    moved = (DeckChanged(moved=True),)
    left = replace(left, waiting=Waiting(track, 0.0, entry=first))
    after = ended.put(loading).put(left).put(AutoplayState(last_similar=first.ref))
    assert similar_ordered_after_end(ended, TOLD) == Outcome(after, loaded, moved)
    paused = queued.put(PlaybackState(DECK, "paused"))
    assert similar_ordered_after_end(paused, TOLD) == Outcome(paused)
    empty = State().put(PlaybackState(DECK, "ended"))
    assert similar_ordered_after_end(empty, TOLD) == Outcome(empty)
