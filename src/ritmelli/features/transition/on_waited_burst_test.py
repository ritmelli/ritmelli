from dataclasses import replace

from ritmelli.audio.effects import DropTransition
from ritmelli.features.playback.ops.rewound import rewound
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.on_deck_changed_off_air_test import LOADING
from ritmelli.features.transition.on_deck_changed_test import ARMED, ONE, PLAN
from ritmelli.features.transition.on_next_changed import next_changed
from ritmelli.features.transition.on_next_changed_test import LOOKUP, NOW_FIRST, WAIT
from ritmelli.features.transition.on_resolve_failed import resolve_failed
from ritmelli.features.transition.on_resolved import resolved
from ritmelli.features.transition.on_transition_planned import transition_planned
from ritmelli.features.transition.on_transition_planned_test import PLANNED
from ritmelli.features.transition.on_waited import waited
from ritmelli.features.transition.on_waited_test import ENDED
from ritmelli.features.transition.state import NextChanged, TransitionState
from ritmelli.features.transition.upcoming_test import EARLY, PLAYING, SHELF
from ritmelli.kernel import Outcome, State
from ritmelli.ports.clock.effects import Waited
from ritmelli.sources.effects import Resolve, Resolved, ResolveFailed
from ritmelli.storage.effects import FindAudio

WAITED = Waited(WAIT, "2026-01-01T00:00:01+00:00")
CHANGED = TransitionState(stage="finding", qid="q3", burst="changed")
ON_AIR = PLAYING[PlaybackState]
PAUSED = PlaybackState(replace(ONE, duration=100.0), "paused")
STARVED = replace(ON_AIR, status="loading")
REPEATED = replace(ON_AIR, repeat=True)
NEXT = Resolve(EARLY.ref, lane="transition.next", similar=True, on_air=ONE.ref)
FILE = FindAudio("r5", lane="transition.next")


def test_the_end_of_a_burst_asks_once_for_the_first_entry_of_now() -> None:
    for deck in (ON_AIR, PAUSED, STARVED):
        state = NOW_FIRST.put(CHANGED).put(deck)
        assert waited(state, ENDED) == Outcome(state)
        ended = waited(state, WAITED)
        after = TransitionState(stage="finding", qid="q3")
        assert ended == Outcome(state.put(after), effects=(LOOKUP,))
        assert waited(ended.state, WAITED) == Outcome(ended.state)


def test_the_end_of_a_wait_with_nothing_left_to_ask_asks_nothing() -> None:
    queues = ((NOW_FIRST, "q3"), (PLAYING, "q4"), (SHELF, "q20"), (State(), None))
    asked = [
        queue.put(deck).put(TransitionState(stage=stage, qid=qid, burst="asked"))
        for queue, qid in queues
        for deck in (PlaybackState(), ON_AIR, PAUSED, STARVED, LOADING, REPEATED)
        for stage in ("finding", "planning", "armed", "idle")
    ]
    for state in (
        *asked,
        NOW_FIRST.put(ON_AIR).put(TransitionState(stage="due", burst="asked")),
        NOW_FIRST.put(CHANGED),
        NOW_FIRST.put(LOADING).put(CHANGED),
        NOW_FIRST.put(REPEATED).put(CHANGED),
        State().put(ON_AIR).put(TransitionState(stage="due", burst="changed")),
    ):
        ended = replace(state[TransitionState], burst=None)
        assert waited(state, WAITED) == Outcome(state.put(ended))
        assert waited(state, ENDED) == Outcome(state)


def test_the_first_change_and_the_end_of_the_wait_ask_for_the_first_entry() -> None:
    for stage in ("due", "finding", "planning", "armed"):
        left = replace(ARMED, stage=stage, done=PLAN)
        drop = (DropTransition(),) if stage in ("planning", "armed") else ()
        due = replace(left, stage="due", qid=None, coming=None, burst="changed")
        for state, qid, lookup in ((SHELF, "q20", FILE), (PLAYING, "q4", NEXT)):
            finding = replace(left, stage="finding", qid=qid, coming=None)
            more = state.put(replace(finding, burst="changed"))
            for event in (NextChanged(), NextChanged(swapped=True)):
                assert next_changed(state.put(left), event) == Outcome(
                    state.put(replace(finding, burst="asked")), (*drop, lookup, WAIT)
                )
                for burst in ("asked", "changed"):
                    each = state.put(replace(left, burst=burst))
                    assert next_changed(each, event) == Outcome(more, (*drop, WAIT))
                    empty = each.put(QueueState())
                    assert next_changed(empty, event) == Outcome(
                        empty.put(due), (*drop, WAIT)
                    )
            assert waited(more, WAITED) == Outcome(state.put(finding), (lookup,))


def test_a_wait_between_the_new_front_and_its_event_leaves_it_a_full_second() -> None:
    items = tuple(Entry(qid, f"mock:{qid}", qid) for qid in "bcde")
    state = State().put(ON_AIR).put(TransitionState(stage="armed", qid="a"))
    for index, first in enumerate(items):
        state = state.put(QueueState(items=items[index:]))
        if first.qid in ("c", "d"):
            assert waited(state, WAITED) == Outcome(state)
        changed = next_changed(state, NextChanged())
        if first.qid == "b":
            lookup = Resolve(first.ref, lane="transition.next")
            assert changed.effects == (DropTransition(), lookup, WAIT)
        else:
            assert changed.effects == (WAIT,)
        state = changed.state
    filled = state.put(TransitionState(stage="due", burst="changed"))
    assert waited(filled, WAITED) == Outcome(filled)
    assert waited(state, WAITED).effects == (Resolve("mock:e", lane="transition.next"),)


def test_a_song_back_in_a_burst_is_asked_twice_in_all_and_its_mix_is_armed() -> None:
    queue, tried = NOW_FIRST[QueueState], replace(LOOKUP, attempt=2, until=15.0)
    state = NOW_FIRST.put(ON_AIR).put(TransitionState(stage="due"))
    first = next_changed(state, NextChanged())
    other = first.state.put(QueueState(items=queue.items[::-1]))
    away = next_changed(other, NextChanged())
    back = next_changed(away.state.put(queue), NextChanged())
    jumped = rewound(back.state)[0]
    assert jumped == state.put(TransitionState())
    for each in (back.state, jumped):
        for again in (tried, None):
            late = ResolveFailed(LOOKUP, "quit", again)
            assert resolve_failed(each, late) == Outcome(each)
    ended = waited(back.state, WAITED)
    sent = (*first.effects, *away.effects, *back.effects, *ended.effects)
    assert sent == (LOOKUP, WAIT, WAIT, WAIT, LOOKUP)
    planning = resolved(ended.state, Resolved(LOOKUP, "memory:three")).state
    armed = transition_planned(planning, PLANNED).state[TransitionState]
    assert (armed.stage, armed.qid) == ("armed", "q3")


def test_removing_a_refused_entry_in_the_wait_arms_its_successor() -> None:
    state = NOW_FIRST.put(ON_AIR).put(TransitionState(stage="due"))
    first = next_changed(state, NextChanged())
    refused = resolve_failed(first.state, ResolveFailed(LOOKUP, "refused"))
    rest = QueueState(items=state[QueueState].items[1:])
    after = next_changed(refused.state.put(rest), NextChanged())
    assert after.effects == (WAIT,)
    following = waited(after.state, WAITED)
    two = Resolve("mock:two", lane="transition.next")
    assert following.effects == (two,)
    ready = resolved(following.state, Resolved(two, "memory:two")).state
    armed = transition_planned(ready, PLANNED).state[TransitionState]
    assert (armed.stage, armed.qid) == ("armed", "q2")
