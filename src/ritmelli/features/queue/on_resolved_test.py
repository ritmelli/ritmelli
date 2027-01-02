from dataclasses import replace

from ritmelli.audio.effects import LoadDeck
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.on_position_read_test import ONE
from ritmelli.features.queue.on_resolved import resolved
from ritmelli.features.queue.ops.advance_test import Q1
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import Outcome, Rejected, State
from ritmelli.sources.effects import Resolve, Resolved

ASKED = Resolve("youtube:https://example.com/two.mp3", lane="deck.load")
SAVED = PlaybackState(Track("shelf:R2", "Two", 180.0), "loading", anchor=Anchor(0, 9.0))


def test_the_resolved_stream_loads_the_deck_in_the_same_lane() -> None:
    loading = PlaybackState(Track("mock:one", "One"), "loading")
    state = State().put(loading)
    event = Resolved(Resolve("mock:one", lane="deck.load"), "memory:mock:one")
    told = state.put(replace(loading, load_sent=True))
    assert resolved(state, event) == Outcome(
        told, reply_on=LoadDeck("memory:mock:one", 0.0, False, None, lane="deck.load")
    )


def test_the_link_of_a_record_plays_it_under_its_ref_and_never_another_song() -> None:
    state = State().put(SAVED).put(QueueState(retrying="shelf:R2", retries=1))
    done = resolved(state, Resolved(ASKED, "https://a", "R2"))
    assert done.state == state.put(replace(SAVED, load_sent=True))
    done = resolved(state, Resolved(ASKED, "https://b", "other"))
    assert done.rejected == Rejected("queue.audio_missing", title="Two")
    assert done.state[PlaybackState].track is None and done.reply_on is None
    assert done.state[QueueState] == QueueState()
    assert resolved(done.state, Resolved(ASKED, "https://a")).state == done.state
    queued = QueueState(items=(Q1,), retrying="shelf:R2", retries=1)
    went = resolved(state.put(queued), Resolved(ASKED, "https://b", "other")).state
    assert went[PlaybackState].track == ONE and went[QueueState].items == ()
