from dataclasses import replace

from ritmelli.audio.effects import ArmTransition, DropTransition, TransitionMissed
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition import on_resolve_failed_again_test as retry
from ritmelli.features.transition.on_deck_changed_test import PLAN
from ritmelli.features.transition.on_next_changed import next_changed
from ritmelli.features.transition.on_resolve_failed import resolve_failed
from ritmelli.features.transition.on_resolve_failed_again_test import CHOSEN
from ritmelli.features.transition.on_resolved import resolved
from ritmelli.features.transition.on_transition_missed import transition_missed
from ritmelli.features.transition.on_waited import waited
from ritmelli.features.transition.on_waited_test import ENDED, PLAYING
from ritmelli.features.transition.ops.finding_entry import after_replacement
from ritmelli.features.transition.state import Armed, NextChanged, TransitionState
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import Resolve, Resolved

ALBUM = "youtube:album000001"
SWAPPED = State().put(QueueState(items=(Entry("q3", ALBUM, "Song"),)))
CLIP_LOOKUP = Resolve("youtube:clip0000001", lane="transition.next")
LOOKUP = Resolve(ALBUM, lane="transition.next")
FINDING = TransitionState(stage="finding", qid="q3")
CLIP = Entry("q3", CLIP_LOOKUP.ref, "Clip")
BEFORE = State().put(QueueState(items=(CLIP,)))


def test_the_album_track_is_looked_up_and_the_clip_stream_prepares_nothing() -> None:
    state = SWAPPED.put(FINDING)
    assert resolved(state, Resolved(CLIP_LOOKUP, "memory:clip")) == Outcome(state)
    cleared = after_replacement(BEFORE.put(FINDING), state)
    assert next_changed(cleared, NextChanged()) == Outcome(state, effects=(LOOKUP,))
    due = PLAYING.put(QueueState(items=(replace(CHOSEN, ref=ALBUM),)))
    due = after_replacement(PLAYING, due)
    assert due[TransitionState] == TransitionState(stage="due")
    ended = waited(due, ENDED)
    changed = next_changed(ended.state, NextChanged())
    assert (*ended.effects, *changed.effects) == (LOOKUP,)


def test_a_transition_armed_for_the_clip_is_dropped_for_the_album_track() -> None:
    arm = Armed(CLIP, PLAN)
    armed = TransitionState(PLAN, stage="armed", qid="q3", armed=arm)
    state = after_replacement(BEFORE.put(armed), SWAPPED.put(armed))
    assert next_changed(state, NextChanged()) == Outcome(
        state.put(replace(FINDING, armed=arm)), effects=(DropTransition(), LOOKUP)
    )
    missed = transition_missed(state, TransitionMissed(ArmTransition("q3")))
    assert next_changed(missed.state, NextChanged()).effects == (LOOKUP,)


def _lookup(state: State, want: Resolve) -> State:
    assert waited(state, ENDED) == Outcome(state)
    asked = next_changed(state, NextChanged())
    assert asked.effects == (want,)
    assert next_changed(asked.state, NextChanged()) == Outcome(asked.state)
    assert waited(asked.state, ENDED) == Outcome(asked.state)
    return asked.state


def test_a_replacement_between_moves_starts_one_lookup_despite_the_old_wait() -> None:
    clip, other = retry.SIMILAR, retry.MOVED_AFTER
    lost = PLAYING.put(QueueState(items=(clip, retry.AFTER)))
    moved = lost.put(QueueState(items=(retry.AFTER, retry.PINNED)))
    denied = moved.put(replace(retry.RETRY, burst="changed"))
    for before in (lost, denied):
        picked = before.put(PLAYING[QueueState])
        state = _lookup(after_replacement(before, picked), retry.LOOKUP)
        refused = resolve_failed(state, retry.REFUSED)
        assert waited(refused.state, ENDED) == refused
    album = replace(clip, ref=ALBUM)
    lookup = replace(retry.RECOMMENDED, ref=ALBUM)
    ahead = lost.put(QueueState(items=(other, clip)))
    unrelated = ahead.put(QueueState(items=(replace(other, ref=ALBUM), clip)))
    assert after_replacement(ahead, unrelated) == unrelated
    swapped = ahead.put(QueueState(items=(other, album)))
    back = after_replacement(ahead, swapped).put(QueueState(items=(album, other)))
    _lookup(back, lookup)
    front = next_changed(ahead, NextChanged()).state.put(retry.BACK_PINNED)
    current = front.put(QueueState(items=(replace(album, pinned=True), other)))
    _lookup(after_replacement(front, current), lookup)
