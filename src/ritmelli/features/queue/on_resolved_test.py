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


def test_a_record_with_no_file_is_as_sure_as_with_it_also_deleted_or_saved() -> None:
    video, missing = "private-keY", AudioMissing(FindAudio("r1"))
    mine = Record("r1", "Mine", 9.0, video, None, None, "")
    answer = Resolved(Resolve(f"youtube:{video}"), "e.com/1", video)
    saved = LibraryState(shelf=(replace(mine, id=video, from_youtube=True),))
    for sure, named in ((False, None), (True, video)):
        shelf = LibraryState(shelf=(replace(mine, from_youtube=sure),))
        track = Track("shelf:r1", "Mine", 9.0, video=video, from_youtube=sure)
        start = State().put(shelf).put(PlaybackState(track, "loading"))
        streamed = audio_missing(start, missing).state
        told = replace(track, ref=answer.of.ref, video=named)
        assert streamed[PlaybackState].track == told
        for left in (streamed, streamed.put(LibraryState()), streamed.put(saved)):
            assert resolved(left, answer).state[PlaybackState].track == told
