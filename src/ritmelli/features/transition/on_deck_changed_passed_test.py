from dataclasses import replace

from ritmelli.features.library.ops.ref_by_id_test import LINK, SHELF
from ritmelli.features.library.state import LibraryState
from ritmelli.features.playback.ops.record_track import record_track
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.passed_over import passed_over
from ritmelli.features.queue.ops.passed_over_test import QUEUED, REST, skipped
from ritmelli.features.queue.ops.retire_test import ONE, VIDEO
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.on_deck_changed import deck_changed
from ritmelli.features.transition.on_deck_changed_test import EMPTY_QUEUE, MOVED, PLAN
from ritmelli.features.transition.on_deck_handed_over import deck_handed_over
from ritmelli.features.transition.on_deck_handed_over_test import HANDED
from ritmelli.features.transition.on_transition_ended import transition_ended
from ritmelli.features.transition.on_transition_ended_test import ENDED
from ritmelli.features.transition.state import Armed, PassedOver, TransitionState

STREAM = PlaybackState(replace(ONE, ref=VIDEO), "playing")
TWICE = PassedOver(VIDEO, 2)
COUNTED = skipped(skipped(QUEUED))


def test_the_third_refusal_stays_after_deletion_and_a_seek_or_replay() -> None:
    gone = COUNTED.put(LibraryState())
    live = replace(ONE, ref="youtube:https://youtu.be/abcdefghijk", video="abcdefghijk")
    saved = replace(ONE, ref="shelf:abcdefghijk")
    for track in (gone[PlaybackState].track, saved, live, STREAM.track):
        deck = replace(STREAM, track=track)
        state = deck_changed(gone.put(deck), MOVED).state
        assert state[TransitionState].passed == TWICE
        assert state[QueueState].items == REST
        assert passed_over(state) is None
        left = skipped(QUEUED.put(LibraryState()).put(deck))
        assert left[TransitionState].passed == PassedOver(VIDEO, 1)


def test_a_record_deleted_while_loading_clears_the_count_only_when_it_starts() -> None:
    local = COUNTED.put(LibraryState(shelf=SHELF[1:]))
    deck = replace(STREAM, track=record_track(local, SHELF[1]))
    opened = replace(deck, status="loading", starting=True, load_sent=True)
    gone = deck_changed(local.put(opened), MOVED).state.put(LibraryState())
    assert gone[TransitionState].passed == TWICE
    played = deck_changed(gone.put(deck), MOVED).state
    assert played[TransitionState].passed is None
    first = skipped(played)
    assert first[QueueState].items == REST[1:]
    count = deck_changed(first, MOVED).state[TransitionState].passed
    assert deck.track and count == PassedOver(deck.track.ref, 1)


def test_a_link_its_download_and_the_video_are_one_song() -> None:
    state = QUEUED.put(TransitionState(passed=PassedOver(LINK, 2)))
    record = replace(STREAM, track=ONE)
    swapped = deck_changed(state.put(record), replace(MOVED, moved=False)).state
    for deck in (STREAM, record):
        swapped = deck_changed(swapped.put(deck), MOVED).state
        assert swapped[TransitionState].passed == TWICE


def test_a_handover_starts_the_count_over_but_for_the_same_song_again() -> None:
    for ref, passed in ((ONE.ref, None), (VIDEO, TWICE)):
        armed = Armed(Entry("q2", ref, ONE.title), PLAN)
        ready = TransitionState(stage="armed", armed=armed, passed=TWICE)
        overlap = deck_handed_over(EMPTY_QUEUE.put(STREAM).put(ready), HANDED).state
        assert overlap[TransitionState].passed == passed
        assert transition_ended(overlap, ENDED).state[TransitionState].passed == passed
