from dataclasses import replace

from ritmelli.features.library.ops.ref_by_id_test import LINK, SHELF
from ritmelli.features.library.state import LibraryState
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.passed_over import passed_over
from ritmelli.features.queue.ops.passed_over_test import NEXT, QUEUED, skipped
from ritmelli.features.queue.ops.retire_test import ONE, VIDEO
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.on_deck_changed import deck_changed
from ritmelli.features.transition.on_deck_changed_test import MOVED, PLAN
from ritmelli.features.transition.on_deck_handed_over import deck_handed_over
from ritmelli.features.transition.on_deck_handed_over_test import HANDED
from ritmelli.features.transition.on_transition_ended import transition_ended
from ritmelli.features.transition.on_transition_ended_test import ENDED
from ritmelli.features.transition.state import Armed, PassedOver, TransitionState
from ritmelli.kernel import State

STREAM = Track(VIDEO, "One", 180.0)
TWO = Track("shelf:r2", "Two", 180.0)
TWICE = PassedOver(VIDEO, 2)
COUNTED = skipped(skipped(QUEUED))


def _after(state: State, deck: PlaybackState) -> State:
    return deck_changed(state.put(deck), MOVED).state


def test_the_third_refusal_stays_after_deletion_and_a_seek_or_replay() -> None:
    gone = COUNTED.put(LibraryState())
    sought = deck_changed(gone, MOVED).state
    for state in (sought, _after(gone, PlaybackState(STREAM, "playing"))):
        assert state[TransitionState].passed == TWICE
        assert state[QueueState].items == NEXT
        assert passed_over(state) is None


def test_a_link_and_a_deleted_record_keep_the_video_the_deck_knows() -> None:
    live = Track("youtube:https://youtu.be/abcdefghijk", "One", video="abcdefghijk")
    saved = replace(ONE, ref="shelf:abcdefghijk")
    for track in (live, saved, replace(ONE, video="abcdefghijk")):
        deck = PlaybackState(track, "playing")
        left = skipped(QUEUED.put(LibraryState()).put(deck))
        assert left[TransitionState].passed == PassedOver(VIDEO, 1)
        assert _after(COUNTED, deck)[TransitionState].passed == TWICE


def test_a_record_deleted_while_loading_clears_the_count_only_when_it_starts() -> None:
    local = COUNTED.put(LibraryState(shelf=SHELF[1:]))
    opened = PlaybackState(TWO, "loading", starting=True, load_sent=True)
    gone = _after(local, opened).put(LibraryState())
    assert gone[TransitionState].passed == TWICE
    played = _after(gone, PlaybackState(TWO, "playing"))
    assert played[TransitionState].passed is None
    first = skipped(played)
    assert first[QueueState].items == NEXT[1:]
    sought = deck_changed(first, MOVED).state
    assert sought[TransitionState].passed == PassedOver(TWO.ref, 1)


def test_a_link_its_download_and_the_video_are_one_song() -> None:
    state = QUEUED.put(TransitionState(passed=PassedOver(LINK, 2)))
    record = PlaybackState(ONE, "playing")
    swapped = deck_changed(state.put(record), replace(MOVED, moved=False)).state
    played = _after(swapped, PlaybackState(STREAM, "playing"))
    assert played[TransitionState].passed == TWICE
    assert _after(played, record)[TransitionState].passed == TWICE


def test_a_handover_starts_the_count_over_but_for_the_same_song_again() -> None:
    for track, passed in ((ONE, None), (STREAM, TWICE)):
        armed = Armed(Entry("q2", track.ref, track.title), PLAN)
        state = State().put(PlaybackState(STREAM, "playing"))
        state = state.put(TransitionState(stage="armed", armed=armed, passed=TWICE))
        overlap = deck_handed_over(state, HANDED).state
        assert overlap[TransitionState].passed == passed
        ended = transition_ended(overlap, ENDED).state
        assert ended[TransitionState].passed == passed
