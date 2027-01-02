from dataclasses import replace

from ritmelli.audio.effects import LoadDeck
from ritmelli.features.library.state import LibraryState
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.on_audio_missing_test import LINK, LINKED, URL
from ritmelli.features.queue.on_position_read_test import ONE
from ritmelli.features.queue.on_resolved import resolved
from ritmelli.features.queue.ops.advance_test import Q1
from ritmelli.features.queue.ops.near_end import STREAM_DROPPED
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import Outcome, Rejected, State
from ritmelli.sources.effects import Resolve, Resolved

ASKED = Resolve(LINK, lane="deck.load")
TWO = Track("shelf:R2", "Two", 180.0)
SAVED = PlaybackState(TWO, "loading", anchor=Anchor(0, 9.0))


def test_the_resolved_stream_loads_the_deck_in_the_same_lane() -> None:
    loading = PlaybackState(Track("mock:one", "One"), "loading")
    state = State().put(loading)
    event = Resolved(Resolve("mock:one", lane="deck.load"), "memory:mock:one")
    told = state.put(replace(loading, load_sent=True))
    assert resolved(state, event) == Outcome(
        told, reply_on=LoadDeck("memory:mock:one", 0.0, False, None, lane="deck.load")
    )


def test_the_link_of_a_record_plays_it_under_its_ref_and_never_another_song() -> None:
    shelf = LibraryState(shelf=(replace(LINKED, link=URL),))
    cut = QueueState(retrying="shelf:R2", retries=1)
    state = State().put(shelf).put(SAVED).put(cut)
    done = resolved(state, Resolved(ASKED, "https://a", "R2"))
    told = state.put(replace(SAVED, load_sent=True))
    load = LoadDeck("https://a", 9.0, False, None, "youtube:R2", lane="deck.load")
    before = 180.0 - STREAM_DROPPED
    assert done == Outcome(told, reply_on=replace(load, retry_before=before))
    done = resolved(state, Resolved(ASKED, "https://b", "other"))
    assert done.rejected == Rejected("queue.audio_missing", title="Two")
    assert done.state[PlaybackState].track is None and done.reply_on is None
    assert done.state[QueueState] == QueueState(history=(TWO,))
    assert resolved(done.state, Resolved(ASKED, "https://a")).state == done.state
    queued = state.put(replace(cut, items=(Q1,)))
    paused = queued.put(replace(SAVED, status="paused"))
    for start, track, items in ((queued, ONE, ()), (paused, None, (Q1,))):
        went = resolved(start, Resolved(ASKED, "https://b", "other")).state
        assert went[PlaybackState].track == track
        assert went[QueueState] == QueueState(items, history=(TWO,))
