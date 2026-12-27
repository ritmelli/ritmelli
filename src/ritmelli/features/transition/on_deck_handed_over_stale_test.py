from dataclasses import replace

from ritmelli.audio.effects import DropTransition, MarkDeck
from ritmelli.features.autoplay.ops.swap import swap
from ritmelli.features.autoplay.state import AutoplayState, SimilarAsked
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.ops.drop_similar import replace_similar
from ritmelli.features.queue.ops.place import place
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.on_deck_changed import deck_changed
from ritmelli.features.transition.on_deck_changed_test import ARMED, PLAN
from ritmelli.features.transition.on_deck_handed_over import deck_handed_over
from ritmelli.features.transition.on_deck_handed_over_test import (
    HANDED,
    ONE,
    SIMILAR,
    THREE,
    TWO,
)
from ritmelli.features.transition.on_next_changed import next_changed
from ritmelli.features.transition.on_transition_ended import transition_ended
from ritmelli.features.transition.on_transition_ended_test import ENDED
from ritmelli.features.transition.state import (
    Armed,
    DeckChanged,
    NextChanged,
    TransitionState,
)
from ritmelli.features.transition.tuning import PREPARE_S
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import AlbumTrack

PLAYING = State().put(PlaybackState(ONE, "playing"))


def test_a_handover_of_another_arm_changes_nothing() -> None:
    state = PLAYING.put(replace(ARMED, qid="q3", armed=Armed(THREE, PLAN)))
    assert deck_handed_over(state, HANDED) == Outcome(state)


def test_an_armed_entry_asked_for_stays_when_dropped_and_leaves_on_air() -> None:
    pasted = replace(TWO, title="https://youtu.be/bbbbbbbbbbb")
    queue = QueueState(items=(pasted, THREE, SIMILAR))
    duration = 200.0
    old = replace(TWO, duration=duration, channel="Channel", similar=True)
    armed = replace(ARMED, armed=Armed(old, PLAN))
    start = PLAYING.put(queue).put(armed).put(AutoplayState(found_of=ONE.ref))
    dropped = next_changed(start, NextChanged(swapped=True))
    assert dropped.effects[0] == DropTransition()
    assert dropped.state[QueueState] == queue
    handed = deck_handed_over(dropped.state, HANDED).state
    assert handed[QueueState].items == (THREE,)
    assert handed[AutoplayState] == AutoplayState(found_of=TWO.ref, seed_title="Two")
    track = Track(TWO.ref, "Two", duration, "Channel", video="bbbbbbbbbbb")
    assert handed[PlaybackState].track == track
    assert transition_ended(handed, ENDED).effects == (
        MarkDeck(max(0.0, duration - PREPARE_S), lane="transition.mark"),
    )


def test_repeat_during_the_overlap_keeps_the_position_of_the_chosen_link() -> None:
    live = "youtube:https://www.youtube.com/live/bbbbbbbbbbb"
    old = replace(TWO, ref=live, video="bbbbbbbbbbb", duration=200.0, similar=True)
    start = PLAYING.put(replace(ARMED, armed=Armed(old, PLAN)))
    ref = "youtube:https://www.youtube.com/v/bbbbbbbbbbb"
    chosen = replace(TWO, ref=ref, title="Chosen", video="bbbbbbbbbbb")
    dropped = next_changed(start.put(QueueState((chosen,))), NextChanged(swapped=True))
    arm = replace(HANDED.of, tag=TWO.ref)
    handed = deck_handed_over(dropped.state, replace(HANDED, of=arm)).state
    track = Track(ref, "Chosen", 200.0, video="bbbbbbbbbbb")
    assert handed[PlaybackState].track == track
    assert handed[QueueState].items == ()
    repeating = handed.put(replace(handed[PlaybackState], repeat=True))
    overlap = deck_changed(repeating, DeckChanged(moved=False)).state
    assert overlap[TransitionState].stage == "overlap"
    end = transition_ended(overlap, replace(ENDED, of=arm)).state
    assert end[PlaybackState].anchor == Anchor(ENDED.frame, ENDED.seconds)


def test_a_late_handover_of_the_clip_leaves_the_album_track_queued() -> None:
    clip = Entry("q2", "youtube:clip0000001", "Clip", 275.0, similar=True, kind="video")
    armed = replace(ARMED, armed=Armed(clip, PLAN))
    start = PLAYING.put(QueueState((clip,), next_qid=3)).put(armed)
    album = AlbumTrack("youtube:album000001", "Song", "Artist", None, 238.0)
    swapped = swap(start, clip.ref, album)
    dropped = next_changed(swapped, NextChanged(swapped=True)).state
    (song,) = dropped[QueueState].items
    assert (song.qid, song.ref) == (clip.qid, album.ref)
    choice = Entry("", album.ref, "Requested album")
    added, _ = place(*replace_similar(dropped, choice), False)
    assert added[QueueState].items == (replace(choice, qid="q3"),)
    event = replace(HANDED, of=replace(HANDED.of, tag=clip.ref))
    for state in (dropped, added):
        handed = deck_handed_over(state, event)
        assert handed.state[QueueState].items == state[QueueState].items
        track = handed.state[PlaybackState].track
        assert track and track.ref == clip.ref and track.similar
        assert handed.state[AutoplayState].last_similar == clip.ref
        assert handed.events[-1] == SimilarAsked(
            new_track=True, track=clip.ref, video=clip.ref
        )


def test_a_moved_similar_entry_stays_between_two_chosen_as_the_first_comes_in() -> None:
    moved = replace(SIMILAR, qid="q5", pinned=True)
    queue = QueueState(items=(TWO, moved, THREE, SIMILAR))
    armed = replace(ARMED, armed=Armed(TWO, PLAN))
    handed = deck_handed_over(PLAYING.put(queue).put(armed), HANDED).state
    assert handed[QueueState].items == (moved, THREE)
