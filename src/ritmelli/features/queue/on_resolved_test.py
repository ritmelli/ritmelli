from dataclasses import replace

from ritmelli.audio.effects import LoadDeck, ReadPosition
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.on_deck_asked import deck_asked
from ritmelli.features.queue.on_resolve_failed import resolve_failed
from ritmelli.features.queue.on_resolved import resolved
from ritmelli.features.queue.ops.track_video_test import GOT, LINK
from ritmelli.features.queue.ops.went_back import went_back
from ritmelli.features.queue.state import DeckAsked, QueueState
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import Resolve, Resolved, ResolveFailed


def test_the_resolved_stream_loads_the_deck_in_the_same_lane() -> None:
    loading = PlaybackState(Track("mock:one", "One"), "loading")
    state = State().put(loading)
    event = Resolved(Resolve("mock:one", lane="deck.load"), "memory:mock:one")
    told = state.put(replace(loading, load_sent=True))
    assert resolved(state, event) == Outcome(
        told, reply_on=LoadDeck("memory:mock:one", 0.0, False, None, lane="deck.load")
    )


def test_replaying_a_live_link_adds_history_only_when_the_video_changes() -> None:
    old = Track(GOT.id, "First", 240, "One", video="bbbbbbbbbbb")
    new = Track(GOT.id, "Second", 120, "Two", video=LINK)
    playing = State().put(PlaybackState(old, "playing"))
    again = deck_asked(playing, DeckAsked(new, 0, False))
    lookup = Resolve(GOT.id, lane="deck.load")
    assert again.effects == (ReadPosition("save:youtube:bbbbbbbbbbb"), lookup)
    for video, history in ((old.video, ()), (None, ()), ("aaaaaaaaaaa", (old,))):
        done = resolved(again.state, Resolved(lookup, "live", video)).state
        assert done[PlaybackState].track == replace(new, video=video or LINK)
        assert done[QueueState].history == history
        assert done[QueueState].waiting is None
    error = ResolveFailed(lookup, "offline")
    retry = resolve_failed(again.state, replace(error, again=lookup))
    assert retry.state == again.state
    assert resolve_failed(again.state, error).state[QueueState].history == (old,)
    older = Track("mock:older", "Older")
    back = went_back(State().put(QueueState(history=(older, old))), False)
    changed = resolved(back.state, Resolved(lookup, "c", "ccccccccccc"))
    assert changed.state[QueueState].history == (older,)
