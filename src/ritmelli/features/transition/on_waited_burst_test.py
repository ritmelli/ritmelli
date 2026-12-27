from dataclasses import replace

from ritmelli.audio.effects import DropTransition
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.on_burst_ended import burst_ended
from ritmelli.features.transition.on_deck_changed_off_air_test import LOADING
from ritmelli.features.transition.on_deck_changed_test import ARMED, ONE_AGAIN, PLAN
from ritmelli.features.transition.on_next_changed import next_changed
from ritmelli.features.transition.on_next_changed_test import LOOKUP, NOW_FIRST, WAIT
from ritmelli.features.transition.on_resolve_failed import resolve_failed
from ritmelli.features.transition.on_waited import waited
from ritmelli.features.transition.on_waited_test import ENDED, PLAYING
from ritmelli.features.transition.state import BurstEnded, NextChanged, TransitionState
from ritmelli.features.transition.upcoming_test import EARLY, SHELF
from ritmelli.features.transition.upcoming_test import PLAYING as SIMILAR
from ritmelli.kernel import Outcome, Result, State
from ritmelli.sources.effects import Resolve, ResolveFailed
from ritmelli.storage.effects import FindAudio

WAITED = replace(ENDED, of=WAIT)
CHANGED = TransitionState(stage="due", burst="changed")
ON_AIR = PLAYING[PlaybackState]
DUE = NOW_FIRST.put(ON_AIR).put(TransitionState(stage="due"))
FINDING = TransitionState(stage="finding", qid="q3")
OTHER = QueueState(items=NOW_FIRST[QueueState].items[1:])
TWO = Resolve("mock:two", lane="transition.next")


def finish(state: State) -> Outcome[Result]:
    [end] = waited(state, WAITED).events
    assert isinstance(end, BurstEnded) and end.of is WAIT
    assert end.feature == NextChanged.feature
    return burst_ended(state, end)


def test_the_end_of_a_burst_asks_once_for_the_first_entry_of_now() -> None:
    for status in ("playing", "paused", "loading"):
        state = DUE.put(replace(ON_AIR, status=status))
        ended = finish(state.put(CHANGED))
        assert ended == Outcome(state.put(FINDING), (LOOKUP,))
        assert waited(ended.state, WAITED) == Outcome(ended.state)


def test_the_end_of_a_wait_with_nothing_left_to_ask_asks_nothing() -> None:
    for state in (
        DUE.put(replace(FINDING, burst="asked")),
        DUE.put(replace(FINDING, stage="planning", burst="asked")),
        DUE.put(QueueState(items=(ONE_AGAIN,))).put(replace(ARMED, burst="asked")),
        PLAYING.put(TransitionState(stage="due", burst="asked")),
        NOW_FIRST.put(CHANGED),
        DUE.put(LOADING).put(CHANGED),
        DUE.put(replace(ON_AIR, repeat=True)).put(CHANGED),
        DUE.put(QueueState()).put(CHANGED),
    ):
        cleared = state.put(replace(state[TransitionState], burst=None))
        assert finish(state) == Outcome(cleared)
    assert waited(PLAYING.put(CHANGED), ENDED) == Outcome(PLAYING.put(CHANGED))


def test_a_change_drops_a_prepared_mix_and_waits_only_during_a_burst() -> None:
    song = Resolve(EARLY.ref, lane="transition.next", similar=True, on_air=EARLY.on_air)
    file = FindAudio("r5", lane="transition.next")
    for state, ask in ((SHELF, file), (SIMILAR, song)):
        first = next_changed(state.put(ARMED), NextChanged())
        assert first.effects == (DropTransition(), ask, WAIT)
        assert finish(state.put(CHANGED)).effects == (ask,)
    for stage in ("planning", "armed"):
        left = replace(ARMED, stage=stage, done=PLAN, burst="asked")
        pending = replace(CHANGED, done=PLAN, armed=ARMED.armed)
        for state in (DUE, DUE.put(QueueState())):
            assert next_changed(state.put(left), NextChanged()) == Outcome(
                state.put(pending), (DropTransition(), WAIT)
            )


def test_a_change_after_expiry_still_gets_a_full_wait() -> None:
    state = DUE.put(CHANGED)
    end = BurstEnded(WAIT, (("q3", LOOKUP.ref),))
    assert waited(state, WAITED) == Outcome(state, events=(end,))
    assert burst_ended(DUE, end) == Outcome(DUE)
    swapped = QueueState(items=(replace(OTHER.items[0], qid="q3"),))
    copy = QueueState(items=(replace(DUE[QueueState].items[0], qid="q4"),))
    for queue in (copy, QueueState(), swapped):
        changed = state.put(queue)
        assert burst_ended(changed, end) == Outcome(changed)


def test_a_song_back_in_a_burst_reuses_only_a_lookup_still_running() -> None:
    first = next_changed(DUE, NextChanged())
    left = first.state.put(QueueState(items=DUE[QueueState].items[::-1]))
    failed = resolve_failed(left, ResolveFailed(LOOKUP, "refused"))
    assert next_changed(failed.state, NextChanged()).state == left.put(CHANGED)
    away = next_changed(left, NextChanged())
    swap = next_changed(away.state, NextChanged(swapped=True))
    assert swap == Outcome(away.state, (WAIT,))
    back = next_changed(away.state.put(DUE[QueueState]), NextChanged())
    assert (*first.effects, *away.effects, *back.effects) == (LOOKUP, WAIT, WAIT, WAIT)
    assert finish(away.state).effects == (TWO,)
    assert finish(back.state) == Outcome(DUE.put(FINDING))
    for again in (replace(LOOKUP, attempt=2, until=15.0), None):
        late = resolve_failed(back.state, ResolveFailed(LOOKUP, "quit", again))
        assert late == Outcome(DUE.put(CHANGED))
        assert finish(late.state).effects == (LOOKUP,)


def test_emptying_after_a_refusal_restarts_the_wait_for_a_refill() -> None:
    first = next_changed(DUE, NextChanged())
    refused = resolve_failed(first.state, ResolveFailed(LOOKUP, "refused"))
    empty = next_changed(refused.state.put(QueueState()), NextChanged())
    assert empty == Outcome(DUE.put(QueueState()).put(CHANGED), (WAIT,))
    assert next_changed(first.state.put(QueueState()), NextChanged()) == empty
    for state in (refused.state, empty.state):
        after = next_changed(state.put(OTHER), NextChanged())
        assert after.effects == (WAIT,)
        assert finish(after.state).effects == (TWO,)
