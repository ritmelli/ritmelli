import ritmelli.features
from ritmelli.audio.effects import DeckEnded, DeckMarked, LoadDeck, MarkDeck
from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.enqueue import Enqueue
from ritmelli.features.queue.on_audio_missing import audio_missing
from ritmelli.features.queue.on_audio_missing_test import MISSING
from ritmelli.features.queue.on_deck_ended import deck_ended
from ritmelli.features.queue.ops.forget import forget
from ritmelli.features.queue.ops.keep_trying import keep_trying
from ritmelli.features.queue.ops.keep_trying_test import DOWN
from ritmelli.features.queue.ops.stream_failed_test import DROPPED
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.ops.quiet import quiet
from ritmelli.features.transition.state import NextChanged, TransitionState
from ritmelli.kernel import Event, State
from ritmelli.kernel.command import discover
from ritmelli.ports.clock.effects import Waited
from ritmelli.sources.effects import DownloadAudio, Downloaded, Hit
from ritmelli.storage.effects import FindAudio
from ritmelli.testing import run

FOUND = discover(ritmelli.features)
MINE = "youtube:queued00001"
SAVED = Record("r1", "Saved", 200.0, "savedsong01", None, None, "")
CAME = Downloaded(
    DownloadAudio(MINE, MINE), "mine.m4a", Hit(MINE, "Mine", 200.0, None, None), ""
)
MARKED = DeckMarked(MarkDeck(120.0, lane="transition.mark"), 960)
LOAD = LoadDeck("memory:dropped", 0.0, False, None)


def _told(state: State, feature: str, event: Event, /) -> State:
    return FOUND.reactions[feature, type(event)](state, event).state


def test_a_song_saved_after_the_mark_with_no_file_goes_back_and_a_saved_one_plays() -> (
    None
):
    playing = State().put(PlaybackState(DROPPED, "playing"))
    playing = playing.put(LibraryState(shelf=(SAVED,)))
    state = _told(playing.put(TransitionState(stage="waiting")), "transition", MARKED)
    state = _told(run(state, Enqueue(id="r1")).state, "transition", NextChanged())
    state = run(state, Enqueue(youtube_id="queued00001", next=True)).state
    state = _told(_told(state, "transition", NextChanged()), "library", CAME)
    state = _told(state, "transition", Waited(quiet(), ""))
    assert state[QueueState].items[0].ref == "shelf:queued00001"
    ended = deck_ended(state, DeckEnded(LOAD, 9, 300.0))
    dropped = keep_trying(deck_ended(state, DeckEnded(LOAD, 9, 200.0)).state, DOWN)
    for went in (ended, dropped):
        assert went and went.effects == (FindAudio("queued00001", lane="deck.load"),)
        gone = audio_missing(went.state, MISSING).state
        for start, back in ((gone, [MINE]), (forget(gone, MINE), [])):
            done = keep_trying(start, DOWN)
            assert done and done.effects == (FindAudio("r1", lane="deck.load"),)
            assert [each.ref for each in done.state[QueueState].items] == back
