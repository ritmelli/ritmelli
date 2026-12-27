from ritmelli.features.library.state import LibraryState
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.passed_over import passed_over
from ritmelli.features.queue.ops.passed_over_test import ON_AIR, SIMILAR, skipped
from ritmelli.features.queue.ops.retire_test import ONE, SHELF, VIDEO
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.on_deck_changed import deck_changed
from ritmelli.features.transition.on_deck_changed_test import PLAN
from ritmelli.features.transition.on_deck_handed_over import deck_handed_over
from ritmelli.features.transition.on_deck_handed_over_test import HANDED
from ritmelli.features.transition.on_transition_ended import transition_ended
from ritmelli.features.transition.on_transition_ended_test import ENDED
from ritmelli.features.transition.state import (
    Armed,
    DeckChanged,
    PassedOver,
    TransitionState,
)
from ritmelli.kernel import State

STREAM = Track(VIDEO, "One", 180.0)
TWO = Track("youtube:Bbbbbbbbbbb", "Two", 200.0)
TWICE = PassedOver(VIDEO, 2)
COUNTED = State().put(TransitionState(stage="due", passed=TWICE))


def _after(state: State, deck: PlaybackState, moved: bool = True) -> State:
    return deck_changed(state.put(deck), DeckChanged(moved)).state


def test_the_third_refusal_stays_even_after_deleting_the_record_and_seeking() -> None:
    state = skipped(skipped(ON_AIR.put(QueueState(items=SIMILAR))))
    sought = deck_changed(state.put(LibraryState()), DeckChanged(moved=True)).state
    assert sought[TransitionState].passed == PassedOver(ONE.ref, 2)
    assert passed_over(sought) is None


def test_only_starting_another_song_clears_the_count() -> None:
    live = Track("youtube:https://youtu.be/abcdefghijk", "One", video="abcdefghijk")
    same = _after(COUNTED, PlaybackState(live, "playing"))
    loading = _after(same, PlaybackState(TWO, "loading", starting=True))
    assert same[TransitionState].passed == loading[TransitionState].passed == TWICE
    played = _after(loading, PlaybackState(TWO, "playing"))
    assert played[TransitionState].passed is None


def test_a_link_its_download_and_the_video_are_one_song() -> None:
    link = "youtube:https://soundcloud.com/artist/track"
    state = SHELF.put(TransitionState(passed=PassedOver(link, 2)))
    record = PlaybackState(ONE, "playing")
    sought = _after(_after(state, record, moved=False), record)
    played = _after(sought, PlaybackState(STREAM, "playing"))
    assert played[TransitionState].passed == TWICE
    assert _after(played, record)[TransitionState].passed == PassedOver(ONE.ref, 2)


def test_a_handover_starts_the_count_over_but_for_the_same_song_again() -> None:
    for track, passed in ((TWO, None), (STREAM, TWICE)):
        armed = Armed(Entry("q2", track.ref, track.title), PLAN)
        state = COUNTED.put(PlaybackState(STREAM, "playing"))
        state = state.put(TransitionState(stage="armed", armed=armed, passed=TWICE))
        overlap = deck_handed_over(state, HANDED).state
        assert overlap[TransitionState].passed == passed
        ended = transition_ended(overlap, ENDED).state
        assert ended[TransitionState].passed == passed
