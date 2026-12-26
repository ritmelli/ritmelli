from ritmelli.audio.effects import ArmTransition, DeckHandedOver
from ritmelli.features.library.state import Download, LibraryState, Record
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.state import Entry
from ritmelli.features.transition.on_deck_changed import deck_changed
from ritmelli.features.transition.on_deck_changed_test import PLAN
from ritmelli.features.transition.on_deck_handed_over import deck_handed_over
from ritmelli.features.transition.on_transition_ended import transition_ended
from ritmelli.features.transition.on_transition_ended_test import ENDED
from ritmelli.features.transition.state import (
    Armed,
    DeckChanged,
    PassedOver,
    TransitionState,
)
from ritmelli.kernel import State

ONE = Track("youtube:Aaaaaaaaaaa", "One", 200.0)
TWO = Track("youtube:Bbbbbbbbbbb", "Two", 200.0)
TWICE = PassedOver(ONE.ref, 2)
COUNTED = State().put(TransitionState(stage="due", passed=TWICE))


def _after(state: State, deck: PlaybackState, moved: bool = True) -> State:
    return deck_changed(state.put(deck), DeckChanged(moved)).state


def test_the_count_stays_while_the_same_song_seeks_loads_again_or_stops() -> None:
    state = COUNTED
    for deck in (
        PlaybackState(ONE, "playing"),
        PlaybackState(ONE, "loading", starting=True),
        PlaybackState(ONE, "paused"),
        PlaybackState(),
        PlaybackState(TWO, "loading", starting=True),
        PlaybackState(ONE, "playing"),
    ):
        state = _after(state, deck)
        assert state[TransitionState].passed == TWICE


def test_the_count_starts_over_once_another_song_plays() -> None:
    for status in ("playing", "paused"):
        state = _after(COUNTED, PlaybackState(TWO, status))
        assert state[TransitionState].passed is None


def test_a_link_and_the_record_its_download_brings_are_one_song() -> None:
    link = "youtube:https://soundcloud.com/artist/track"
    record = Record("r1", "One", 200.0, "1234567890", None, None, "2026-01-01")
    job = Download(link, "download", "One", "done", 1.0, None, "r1", True, 0.0)
    state = COUNTED.put(LibraryState(shelf=(record,), downloads=(job,)))
    state = state.put(TransitionState(passed=PassedOver(link, 2)))
    deck = PlaybackState(Track("shelf:r1", "One", 200.0), "playing")
    sought = _after(_after(state, deck, moved=False), deck)
    twice = PassedOver("youtube:1234567890", 2)
    assert sought[TransitionState].passed == twice
    live = Track("youtube:https://youtu.be/Aaaaaaaaaaa", "One", video="Aaaaaaaaaaa")
    same = _after(COUNTED, PlaybackState(live, "playing"))
    assert same[TransitionState].passed == TWICE


def test_a_handover_starts_the_count_over_but_for_the_same_song_again() -> None:
    handed = DeckHandedOver(ArmTransition("q2"), 9, 0.5, 235.0)
    for track, passed in ((TWO, None), (ONE, TWICE)):
        armed = Armed(Entry("q2", track.ref, track.title), PLAN)
        state = COUNTED.put(PlaybackState(ONE, "playing"))
        state = state.put(TransitionState(stage="armed", armed=armed, passed=TWICE))
        overlap = deck_handed_over(state, handed).state
        assert overlap[TransitionState].passed == passed
        ended = transition_ended(overlap, ENDED).state
        assert ended[TransitionState].passed == passed
