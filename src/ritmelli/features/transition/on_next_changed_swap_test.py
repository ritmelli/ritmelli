from dataclasses import replace

from ritmelli.audio.effects import ArmTransition, DropTransition, TransitionMissed
from ritmelli.features.autoplay.ops.swap import swap
from ritmelli.features.autoplay.ops.swap_names_test import TRACK, VIDEO
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition import on_resolve_failed_again_test as retry
from ritmelli.features.transition.on_deck_changed_test import PLAN
from ritmelli.features.transition.on_next_changed import next_changed
from ritmelli.features.transition.on_resolve_failed import resolve_failed
from ritmelli.features.transition.on_resolve_failed_again_test import CHOSEN
from ritmelli.features.transition.on_resolved import resolved
from ritmelli.features.transition.on_transition_missed import transition_missed
from ritmelli.features.transition.on_waited import waited
from ritmelli.features.transition.on_waited_test import ENDED, PLAYING
from ritmelli.features.transition.ops.try_again import after_replacement
from ritmelli.features.transition.state import Armed, NextChanged, TransitionState
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import Resolve, Resolved

ALBUM = "youtube:album000001"
CLIP_LOOKUP = replace(retry.RECOMMENDED, ref=VIDEO.ref)
LOOKUP = Resolve(ALBUM, lane="transition.next", similar=True, on_air=retry.ONE.ref)
FINDING = TransitionState(stage="finding", qid="q3")


def _swapped(transition: TransitionState) -> State:
    before = retry.ON_AIR.put(QueueState(items=(VIDEO,))).put(transition)
    return after_replacement(before, swap(before, VIDEO.ref, TRACK))


def test_the_album_track_is_looked_up_and_the_clip_stream_prepares_nothing() -> None:
    swapped = _swapped(FINDING)
    state = swapped.put(FINDING)
    assert resolved(state, Resolved(CLIP_LOOKUP, "memory:clip")) == Outcome(state)
    assert next_changed(swapped, NextChanged()) == Outcome(state, effects=(LOOKUP,))


def test_a_transition_armed_for_the_clip_is_dropped_for_the_album_track() -> None:
    armed = replace(FINDING, stage="armed", armed=Armed(VIDEO, PLAN), coming=PLAN)
    state = _swapped(armed)
    loading = state.put(retry.PlaybackState(starting=True))
    assert next_changed(loading, NextChanged()).effects == (DropTransition(),)
    assert next_changed(state, NextChanged()).effects == (DropTransition(), LOOKUP)
    missed = transition_missed(state, TransitionMissed(ArmTransition(VIDEO.qid)))
    asked = next_changed(missed.state, NextChanged())
    assert asked.effects == (LOOKUP,)
    assert next_changed(asked.state, NextChanged()) == Outcome(asked.state)


def test_a_replacement_between_moves_starts_one_lookup_despite_the_old_wait() -> None:
    clip, other = retry.SIMILAR, retry.MOVED_AFTER
    lost = PLAYING.put(retry.BACK)
    ahead = lost.put(QueueState(items=(other, clip)))
    unrelated = ahead.put(QueueState(items=(replace(other, ref=ALBUM), clip)))
    assert after_replacement(ahead, unrelated) == unrelated
    moved = lost.put(QueueState(items=(retry.AFTER, retry.PINNED)))
    denied = moved.put(replace(retry.RETRY, burst="changed"))
    album = replace(clip, ref=ALBUM)
    for before, entry in ((lost, CHOSEN), (denied, CHOSEN), (ahead, album)):
        swapped = before.put(QueueState(items=(other, entry)))
        due = after_replacement(before, swapped).put(QueueState(items=(entry, other)))
        assert due[TransitionState] == TransitionState(stage="due")
        ended = waited(due, ENDED)
        changed = next_changed(ended.state, NextChanged())
        assert ended == Outcome(due)
        assert changed.effects == (LOOKUP if entry.similar else retry.LOOKUP,)
        assert next_changed(changed.state, NextChanged()) == Outcome(changed.state)
        assert waited(changed.state, ENDED) == Outcome(changed.state)
        if entry == CHOSEN:
            refused = resolve_failed(changed.state, retry.REFUSED)
            assert waited(refused.state, ENDED) == refused
