from dataclasses import replace

from ritmelli.audio.effects import LoadDeck
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.on_resolved import resolved
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import Resolve, Resolved


def test_the_resolved_stream_loads_the_deck_in_the_same_lane() -> None:
    loading = PlaybackState(Track("mock:one", "One"), "loading")
    state = State().put(loading)
    event = Resolved(Resolve("mock:one", lane="deck.load"), "memory:mock:one")
    told = state.put(replace(loading, load_sent=True))
    assert resolved(state, event) == Outcome(
        told, reply_on=LoadDeck("memory:mock:one", 0.0, False, None, lane="deck.load")
    )
