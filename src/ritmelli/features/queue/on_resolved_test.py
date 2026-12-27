from dataclasses import replace

from ritmelli.audio.effects import LoadDeck
from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.on_audio_missing import audio_missing
from ritmelli.features.queue.on_resolved import resolved
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import Resolve, Resolved
from ritmelli.storage.effects import AudioMissing, FindAudio


def test_the_resolved_stream_loads_the_deck_in_the_same_lane() -> None:
    loading = PlaybackState(Track("mock:one", "One"), "loading")
    state = State().put(loading)
    event = Resolved(Resolve("mock:one", lane="deck.load"), "memory:mock:one")
    told = state.put(replace(loading, load_sent=True))
    assert resolved(state, event) == Outcome(
        told, reply_on=LoadDeck("memory:mock:one", 0.0, False, None, lane="deck.load")
    )


def test_a_record_with_no_file_is_as_sure_as_with_it_also_once_deleted() -> None:
    mine = Record("r1", "Mine", 9.0, "private-keY", None, None, "")
    track, missing = Track("shelf:r1", "Mine"), AudioMissing(FindAudio("r1"))
    answer = Resolved(Resolve("youtube:private-keY"), "e.com/1", "private-keY")
    for sure in (False, True):
        shelf = LibraryState(shelf=(replace(mine, from_youtube=sure),))
        deck = PlaybackState(replace(track, from_youtube=sure), "loading")
        streamed = audio_missing(State().put(shelf).put(deck), missing).state
        for left in (streamed, streamed.put(LibraryState())):
            told = resolved(left, answer).state[PlaybackState].track
            assert told and (told.title, told.from_youtube) == ("Mine", sure)
