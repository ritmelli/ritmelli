from dataclasses import replace

from ritmelli.audio.effects import ArmTransition, DropTransition, MarkDeck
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
from ritmelli.features.transition.on_transition_planned import transition_planned
from ritmelli.features.transition.on_transition_planned_test import PLANNED, PLANNING
from ritmelli.features.transition.state import Armed, DeckChanged, NextChanged
from ritmelli.features.transition.tuning import PREPARE_S
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import AlbumTrack

PLAYING = State().put(PlaybackState(ONE, "playing"))


def test_a_handover_of_another_arm_changes_nothing() -> None:
    state = PLAYING.put(replace(ARMED, qid="q3", armed=Armed(THREE, PLAN)))
    assert deck_handed_over(state, HANDED) == Outcome(state)


def test_an_armed_entry_asked_for_stays_when_dropped_and_leaves_on_air() -> None:
    link = "https://www.youtube.com/v/bbbbbbbbbbb"
    pasted = replace(TWO, ref=f"youtube:{link}", title=link, video="bbbbbbbbbbb")
    queue = QueueState(items=(pasted, THREE, SIMILAR))
    load = replace(PLANNED.of.load, tag=TWO.ref)
    plan = replace(PLANNED, of=replace(PLANNED.of, load=load))
    prepared = transition_planned(PLAYING.put(queue).put(PLANNING), plan)
    assert prepared.effects == (ArmTransition("q2", TWO.ref),)
    duration, video = 200.0, "bbbbbbbbbbb"
    live = "youtube:https://www.youtube.com/live/bbbbbbbbbbb"
    old = Entry("q2", live, "Two", duration, "Channel", similar=True, video=video)
    armed = replace(ARMED, armed=Armed(old, PLAN))
    dropped = next_changed(PLAYING.put(queue).put(armed), NextChanged(swapped=True))
    assert dropped.effects[0] == DropTransition()
    assert dropped.state[QueueState] == queue
    handed = deck_handed_over(dropped.state, HANDED).state
    assert handed[QueueState].items == (THREE,)
    assert handed[AutoplayState] == AutoplayState(found_of=TWO.ref, seed_title="Two")
    track = Track(pasted.ref, "Two", duration, "Channel", video=video)
    assert handed[PlaybackState].track == track
    assert transition_ended(handed, ENDED).effects == (
        MarkDeck(max(0.0, duration - PREPARE_S), lane="transition.mark"),
    )
    repeating = handed.put(replace(handed[PlaybackState], repeat=True))
    overlap = deck_changed(repeating, DeckChanged(moved=False)).state
    end = transition_ended(overlap, ENDED).state
    assert end[PlaybackState].anchor == Anchor(ENDED.frame, ENDED.seconds)


def test_a_late_handover_of_the_clip_leaves_the_album_track_queued() -> None:
    clip = Entry("q2", "youtube:clip0000001", "Clip", 275.0, similar=True, kind="video")
    armed = replace(ARMED, armed=Armed(clip, PLAN))
    start = PLAYING.put(QueueState((clip,), next_qid=3)).put(armed)
    album = AlbumTrack("youtube:album000001", "Song", "Artist", None, 238.0)
    swapped = swap(start, clip.ref, album)
    load = replace(PLANNED.of.load, tag=clip.ref)
    planned = replace(PLANNED, of=replace(PLANNED.of, load=load))
    assert transition_planned(start.put(PLANNING), planned).state == start
    late = swapped.put(PLANNING)
    assert transition_planned(late, planned) == Outcome(
        late, effects=(DropTransition(),)
    )
    dropped = next_changed(swapped, NextChanged(swapped=True)).state
    assert dropped[QueueState].items[0].ref == album.ref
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
        asked = SimilarAsked(new_track=True, track=clip.ref, video=clip.ref)
        assert handed.events[-1] == asked
    requested = Entry("", clip.ref, "My choice")
    chosen, _ = place(*replace_similar(dropped, requested), False)
    again, _ = place(*replace_similar(chosen, requested), False)
    heard = deck_handed_over(again, event).state
    assert heard[QueueState].items == (replace(requested, qid="q3"),)
    assert heard[AutoplayState].found_of == clip.ref
    assert heard[PlaybackState].track == Track(
        clip.ref, requested.title, clip.duration, video="clip0000001"
    )


def test_a_replaced_suggestion_with_the_same_queue_id_leaves_with_the_clip() -> None:
    armed = replace(ARMED, armed=Armed(replace(TWO, similar=True), PLAN))
    queue = QueueState(items=(TWO, THREE))
    dropped = next_changed(PLAYING.put(queue).put(armed), NextChanged(swapped=True))
    handed = deck_handed_over(dropped.state, HANDED).state
    video = TWO.ref.removeprefix("youtube:")
    assert handed[PlaybackState].track == Track(TWO.ref, "Two", video=video)
    changed = dropped.state.put(QueueState((replace(SIMILAR, qid=TWO.qid), THREE)))
    started = deck_handed_over(changed, HANDED).state
    clip = Track(TWO.ref, "Two", video=video, similar=True)
    assert started[PlaybackState].track == clip
    assert started[QueueState].items == (THREE,)


def test_a_moved_similar_entry_stays_between_two_chosen_as_the_first_comes_in() -> None:
    moved = replace(SIMILAR, qid="q5", pinned=True)
    queue = QueueState(items=(TWO, moved, THREE, SIMILAR))
    armed = replace(ARMED, armed=Armed(TWO, PLAN))
    handed = deck_handed_over(PLAYING.put(queue).put(armed), HANDED).state
    assert handed[QueueState].items == (moved, THREE)
