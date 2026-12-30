from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.transition.on_deck_changed import deck_changed
from ritmelli.features.transition.on_deck_changed_test import MOVED
from ritmelli.features.transition.state import PassedOver, TransitionState
from ritmelli.kernel import State

VIDEO = "abcdefghijk"
PASSED = PassedOver(f"youtube:{VIDEO}", 2)
START = State().put(TransitionState(stage="due", passed=PASSED))
SHELF = LibraryState(shelf=(Record("r1", "One", None, VIDEO, None, None, ""),))
SAVED = Track("shelf:r1", "One", video=VIDEO)


def test_the_count_of_the_songs_that_left_stays_while_the_same_song_plays() -> None:
    link = Track("youtube:https://a.example/one", "One", video=VIDEO)
    for library, track in (
        (SHELF, SAVED),
        (LibraryState(), SAVED),
        (LibraryState(), Track(f"youtube:{VIDEO}", "One")),
        (LibraryState(), link),
    ):
        state = START.put(library).put(PlaybackState(track, "playing"))
        assert deck_changed(state, MOVED).state[TransitionState].passed == PASSED


def test_another_song_or_an_empty_deck_starts_the_count_over() -> None:
    for track in (Track("youtube:abcdefghijK", "Two"), None):
        state = START.put(PlaybackState(track, "playing"))
        assert deck_changed(state, MOVED).state[TransitionState].passed is None
