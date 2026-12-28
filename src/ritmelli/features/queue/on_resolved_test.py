from dataclasses import replace

from ritmelli.audio.effects import DeckStarted, LoadDeck, ReadPosition
from ritmelli.features.library.state import Download, LibraryState
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.on_deck_asked import deck_asked
from ritmelli.features.queue.on_deck_started import deck_started
from ritmelli.features.queue.on_resolved import resolved
from ritmelli.features.queue.state import DeckAsked, QueueState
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


def test_replaying_a_live_link_adds_history_only_when_the_video_changes() -> None:
    url = "https://www.youtube.com/@example/live"
    ref = f"youtube:{url}"
    job = Download(ref, "download", url, "running", 0.0, None, None, False, 0.0)
    asked = DeckAsked(Track(ref, url, video=url), 0.0, False)
    first = deck_asked(State().put(LibraryState(downloads=(job,))), asked)
    lookup = Resolve(ref, lane="deck.load")
    same = Resolved(lookup, "memory:live", "bbbbbbbbbbb", title="Live")
    sent = resolved(first.state, same)
    assert isinstance(sent.reply_on, LoadDeck)
    playing = deck_started(sent.state, DeckStarted(sent.reply_on, 1, 0.0)).state
    again = deck_asked(playing, asked)
    assert resolved(again.state, same).state[QueueState].history == ()
    assert again.effects == (ReadPosition("save:youtube:bbbbbbbbbbb"), lookup)
    assert resolved(State(), same).state == State()
    unknown = resolved(again.state, replace(same, id=None))
    assert unknown.state[QueueState].history == ()
    changed = resolved(again.state, replace(same, id="aaaaaaaaaaa", title="New"))
    assert changed.state[QueueState].history == (playing[PlaybackState].track,)
    assert changed.state[PlaybackState].track == Track(ref, "New", video="aaaaaaaaaaa")
