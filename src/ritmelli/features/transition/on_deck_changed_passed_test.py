from dataclasses import replace

from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.passed_over import passed_over
from ritmelli.features.queue.ops.passed_over_test import NEXT, QUEUED, deleted, skipped
from ritmelli.features.queue.ops.retire_test import ONE, SHELF, VIDEO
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
TWO = Track("shelf:r2", "Two", 200.0, video="Bbbbbbbbbbb")
TWICE = PassedOver(VIDEO, 2)
COUNTED = State().put(TransitionState(stage="due", passed=TWICE))


def _after(state: State, deck: PlaybackState) -> State:
    return deck_changed(state.put(deck), MOVED).state


def test_the_third_refusal_stays_after_deletion_and_a_seek_or_replay() -> None:
    gone = deleted(skipped(skipped(QUEUED)))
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
        left = skipped(deleted(QUEUED).put(deck))
        assert left[TransitionState].passed == PassedOver(VIDEO, 1)
        assert _after(COUNTED, deck)[TransitionState].passed == TWICE


def test_a_record_deleted_while_loading_clears_the_count_only_when_it_starts() -> None:
    loading = _after(COUNTED, PlaybackState(TWO, "loading", starting=True))
    assert loading[TransitionState].passed == TWICE
    played = _after(loading, PlaybackState(TWO, "playing"))
    assert played[TransitionState].passed is None


def test_a_link_its_download_and_the_video_are_one_song() -> None:
    link = "youtube:https://soundcloud.com/artist/track"
    state = SHELF.put(TransitionState(passed=PassedOver(link, 2)))
    record = PlaybackState(ONE, "playing")
    swapped = deck_changed(state.put(record), replace(MOVED, moved=False)).state
    sought = _after(swapped, record)
    played = _after(sought, PlaybackState(STREAM, "playing"))
    assert played[TransitionState].passed == TWICE
    assert _after(played, record)[TransitionState].passed == TWICE


def test_a_handover_starts_the_count_over_but_for_the_same_song_again() -> None:
    for track, passed in ((ONE, None), (STREAM, TWICE)):
        armed = Armed(Entry("q2", track.ref, track.title), PLAN)
        state = COUNTED.put(PlaybackState(STREAM, "playing"))
        state = state.put(TransitionState(stage="armed", armed=armed, passed=TWICE))
        overlap = deck_handed_over(state, HANDED).state
        assert overlap[TransitionState].passed == passed
        ended = transition_ended(overlap, ENDED).state
        assert ended[TransitionState].passed == passed
