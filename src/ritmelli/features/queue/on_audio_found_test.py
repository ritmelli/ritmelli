from dataclasses import replace

from ritmelli.audio.effects import DeckEnded, LoadDeck
from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.on_audio_found import audio_found
from ritmelli.features.queue.on_deck_ended import deck_ended
from ritmelli.features.queue.on_deck_failed import deck_failed
from ritmelli.features.queue.on_deck_stream_test import DENIED, FILE, STREAM
from ritmelli.features.queue.ops.advance_test import Q1
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import Outcome, State
from ritmelli.storage.effects import AudioFound, FindAudio

LINKED = Record("r1", "Saved", 200.0, "r1", None, None, "", link="https://a.example/1")
SHELF = State().put(LibraryState((LINKED,))).put(QueueState())


def test_the_file_of_the_record_is_the_reply_that_loads_the_deck() -> None:
    event = AudioFound(FindAudio("r1"), "memory:shelf:r1")
    load_deck = LoadDeck("memory:shelf:r1", 0.0, False, None, lane="deck.load")
    assert audio_found(State(), event) == Outcome(State(), reply_on=load_deck)


def test_a_saved_song_cut_early_is_asked_again_and_ends_where_its_file_does() -> None:
    playing = PlaybackState(Track("shelf:r1", "Saved", 200.0), "playing")
    cut = deck_ended(SHELF.put(playing), DeckEnded(STREAM, 9, 150.0))
    assert cut.effects == (FindAudio("r1", lane="deck.load"),)
    sent = cut.state.put(replace(cut.state[PlaybackState], load_sent=True))
    end = replace(playing, status="ended", anchor=sent[PlaybackState].anchor)
    assert deck_failed(sent, FILE) == Outcome(SHELF.put(end), events=cut.events)
    never = sent.put(QueueState())
    assert deck_failed(sent, DENIED).rejected and deck_failed(never, FILE).rejected
    more = sent.put(replace(sent[QueueState], items=(Q1,)))
    assert deck_failed(more, FILE).state[QueueState].items == ()
