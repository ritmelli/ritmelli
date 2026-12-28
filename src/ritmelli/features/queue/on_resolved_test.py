from dataclasses import replace

from ritmelli.audio.effects import DeckStarted, LoadDeck, ReadPosition
from ritmelli.features.library.ops.download import download
from ritmelli.features.library.state import DownloadAsked, LibraryState, Tempo
from ritmelli.features.playback.ops.play_video import play_video
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.on_deck_asked import deck_asked
from ritmelli.features.queue.on_deck_started import deck_started
from ritmelli.features.queue.on_resolve_failed import resolve_failed
from ritmelli.features.queue.on_resolved import resolved
from ritmelli.features.queue.ops.track_video_test import GOT, LINK, LINKED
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


def _play(state: State, ref: str, video: str) -> State:
    ask, save = play_video(state, Track(ref, "Live"))
    assert isinstance(ask, DeckAsked) and isinstance(save, DownloadAsked)
    sent = deck_asked(state, ask)
    saving, _ = download(sent.state, save.ref, save.label)
    lookup = sent.effects[-1]
    assert isinstance(lookup, Resolve)
    ready = resolved(saving, Resolved(lookup, "stream", video))
    assert isinstance(ready.reply_on, LoadDeck)
    return deck_started(ready.state, DeckStarted(ready.reply_on, 0, 0)).state


def test_a_pending_download_does_not_decide_the_next_recording() -> None:
    a, b = "1234567890", "1234567891"
    first = _play(State(), GOT.id, a)
    again = _play(first, GOT.id, a)
    assert not again[QueueState].history
    other = _play(again, GOT.id, b)
    old = first[PlaybackState].track
    assert old and old.video == a and other[QueueState].history == (old,)
    track = other[PlaybackState].track
    assert track and (track.ref, track.video) == (GOT.id, b)
    saved = replace(LINKED, tempo=Tempo(98, 99))
    shelf = State().put(LibraryState((saved,), (GOT,)))
    track = _play(shelf, GOT.id, b)[PlaybackState].track
    assert track and track.video == b and track.tempo is None
    same = _play(shelf, GOT.id, a)[PlaybackState].track
    assert same and same.tempo == saved.tempo


def test_a_direct_video_and_its_live_link_compare_the_resolved_ids() -> None:
    video = "aaaaaaaaaaa"
    first = _play(State(), f"youtube:{video}", video)
    live = f"youtube:https://www.youtube.com/live/{video}"
    assert not _play(first, live, video)[QueueState].history
    other = _play(first, live, "bbbbbbbbbbb")
    assert other[QueueState].history == (first[PlaybackState].track,)
