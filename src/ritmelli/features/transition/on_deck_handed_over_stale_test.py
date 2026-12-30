from dataclasses import replace

from ritmelli.audio.effects import DropTransition, LoadDeck
from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.playback.ops.play_stream import play_stream
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.retry import retry
from ritmelli.features.queue.ops.track_of import track_of
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.on_deck_changed_test import ARMED, PLAN
from ritmelli.features.transition.on_deck_handed_over import deck_handed_over
from ritmelli.features.transition.on_deck_handed_over_test import (
    HANDED,
    ONE,
    SIMILAR,
    THREE,
    TWO,
)
from ritmelli.features.transition.on_deck_marked_test import SAVED
from ritmelli.features.transition.ops.forget_swapped import forget_swapped
from ritmelli.features.transition.state import Armed
from ritmelli.kernel import Outcome, State
from ritmelli.storage.effects import AudioFound, FindAudio

PLAYING = State().put(PlaybackState(ONE, "playing"))


def test_a_handover_of_another_arm_changes_nothing() -> None:
    state = PLAYING.put(replace(ARMED, qid="q3", armed=Armed(THREE, PLAN)))
    assert deck_handed_over(state, HANDED) == Outcome(state)


def test_an_armed_entry_asked_for_stays_when_dropped_and_leaves_on_air() -> None:
    queue = QueueState(items=(TWO, THREE))
    similar = replace(TWO, similar=True)
    start = PLAYING.put(replace(ARMED, armed=Armed(similar, PLAN)))
    before = start.put(QueueState(items=(similar, THREE)))
    dropped = forget_swapped(before, start.put(queue))
    assert dropped.effects == (DropTransition(),)
    assert dropped.state[QueueState] == queue
    handed = deck_handed_over(dropped.state, HANDED).state
    assert handed[QueueState].items == (THREE,)
    video = TWO.ref.removeprefix("youtube:")
    assert handed[PlaybackState].track == Track(TWO.ref, "Two", video=video)
    changed = dropped.state.put(QueueState((replace(SIMILAR, qid=TWO.qid), THREE)))
    started = deck_handed_over(changed, HANDED).state
    clip = Track(TWO.ref, "Two", video=video, similar=True)
    assert started[PlaybackState].track == clip
    assert started[QueueState].items == (THREE,)


def test_a_clip_on_air_stays_a_clip_when_its_album_track_took_its_entry() -> None:
    clip = Record("Clip0000001", "Clip", 275.0, "Clip0000001", None, None, "2026-01-01")
    entry = replace(TWO, ref="shelf:Clip0000001", title="Clip", duration=275.0)
    album = replace(TWO, ref="youtube:album000001", title="Album", duration=238.0)
    saved = PLAYING.put(LibraryState(shelf=(clip,)))
    playing = Track(entry.ref, "Clip", 275.0, video="Clip0000001", similar=True)
    for queued in (entry, album):
        queue = QueueState(items=(replace(queued, similar=True), THREE))
        armed = replace(ARMED, armed=Armed(replace(entry, similar=True), PLAN))
        handed = deck_handed_over(saved.put(queue).put(armed), HANDED).state
        assert handed[PlaybackState].track == playing
        assert handed[QueueState].items == (THREE,)


def test_a_stream_armed_before_its_song_was_saved_plays_until_it_drops() -> None:
    saved = SAVED.put(PlaybackState(ONE, "playing"))
    for similar in (False, True):
        two = replace(TWO, duration=180.0, similar=similar)
        state = saved.put(replace(ARMED, armed=Armed(two, PLAN)))
        for entry in (two, replace(two, ref="shelf:r2")):
            handed = deck_handed_over(state.put(QueueState(items=(entry,))), HANDED)
            track = handed.state[PlaybackState].track
            assert track == track_of(state, two)
            find = FindAudio("r2", lane="deck.load")
            dropped = retry(handed.state, 5.0)
            assert dropped is not None and dropped.effects == (find,)
            load = play_stream(dropped.state, AudioFound(find, "two")).reply_on
            assert isinstance(load, LoadDeck)
            assert (load.stream, load.start) == ("two", 5.0)


def test_a_moved_similar_entry_stays_between_two_chosen_as_the_first_comes_in() -> None:
    moved = replace(SIMILAR, qid="q5", pinned=True)
    queue = QueueState(items=(TWO, moved, THREE, SIMILAR))
    armed = replace(ARMED, armed=Armed(TWO, PLAN))
    handed = deck_handed_over(PLAYING.put(queue).put(armed), HANDED).state
    assert handed[QueueState].items == (moved, THREE)
