from dataclasses import replace

from ritmelli.audio.effects import DeckPaused, LoadDeck, PauseDeck, ResumeDeck
from ritmelli.features.playback.on_deck_paused import deck_paused
from ritmelli.features.playback.ops.load import load
from ritmelli.features.playback.ops.paused import paused
from ritmelli.features.playback.ops.play_stream import play_stream
from ritmelli.features.playback.ops.resumed import resumed
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.state import QueueState, StreamAsked, Waiting
from ritmelli.kernel import Outcome, State
from ritmelli.storage.effects import AudioFound, FindAudio

ONE = Track("shelf:r1", "One")


def test_a_deck_paused_while_it_loads_loads_on_and_starts_at_its_second() -> None:
    loading, _ = load(State(), ONE, 30.0, False)
    held, _ = paused(loading)
    late = deck_paused(held, DeckPaused(PauseDeck(), 5, 12.0)).state
    assert resumed(late) == Outcome(loading)
    waits = QueueState(waiting=Waiting(ONE, 30.0, 1))
    assert resumed(held.put(waits)).events == (StreamAsked(),)
    deck = LoadDeck("memory:shelf:r1", 30.0, False, None, lane="deck.load")
    found = AudioFound(FindAudio("r1"), "memory:shelf:r1")
    told = loading.put(replace(loading[PlaybackState], load_sent=True))
    assert play_stream(loading, found) == Outcome(told, reply_on=deck)


def test_a_resume_once_the_load_went_to_the_sound_lets_the_held_track_play() -> None:
    sent = State().put(PlaybackState(ONE, "loading", starting=True, load_sent=True))
    held, _ = paused(sent)
    assert resumed(held) == Outcome(sent, effects=(ResumeDeck(),))


def test_a_playing_deck_stays_as_it_is() -> None:
    playing = State().put(PlaybackState(ONE, "playing"))
    assert resumed(playing) == Outcome(playing)
