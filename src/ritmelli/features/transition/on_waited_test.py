from dataclasses import replace

from ritmelli.audio.effects import DeckMoved, DropTransition
from ritmelli.features.playback.ops.cued import cued
from ritmelli.features.playback.ops.rewound import rewound
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.on_deck_changed import deck_changed
from ritmelli.features.transition.on_deck_changed_off_air_test import LOADING
from ritmelli.features.transition.on_deck_changed_test import ARMED, MOVED, ONE, PLAN
from ritmelli.features.transition.on_deck_marked import deck_marked
from ritmelli.features.transition.on_deck_marked_test import MARKED
from ritmelli.features.transition.on_next_changed import next_changed
from ritmelli.features.transition.on_next_changed_test import LOOKUP, NOW_FIRST, WAIT
from ritmelli.features.transition.on_resolve_failed import resolve_failed
from ritmelli.features.transition.on_resolved import resolved
from ritmelli.features.transition.on_transition_planned import transition_planned
from ritmelli.features.transition.on_transition_planned_test import PLANNED
from ritmelli.features.transition.on_waited import waited
from ritmelli.features.transition.state import NextChanged, TransitionState
from ritmelli.features.transition.upcoming_test import EARLY, PLAYING, SHELF, WAITING
from ritmelli.kernel import Outcome, State
from ritmelli.ports.clock.effects import Waited
from ritmelli.sources.effects import Resolve, Resolved, ResolveFailed
from ritmelli.storage.effects import FindAudio

WAITED = Waited(WAIT, "2026-01-01T00:00:01+00:00")
OTHER = Waited(replace(WAIT, lane="transition.again:q3"), WAITED.at)
CHANGED = TransitionState(stage="finding", qid="q2", burst="changed")
ON_AIR = PLAYING[PlaybackState]
PAUSED = PlaybackState(replace(ONE, duration=100.0), "paused")
STARVED = replace(ON_AIR, status="loading")
REPEATED = replace(ON_AIR, repeat=True)
NEXT = Resolve(EARLY.ref, lane="transition.next", similar=True, on_air=ONE.ref)
FILE = FindAudio("r5", lane="transition.next")


def test_the_end_of_a_burst_asks_once_for_the_first_entry_of_now() -> None:
    for deck in (ON_AIR, PAUSED, STARVED):
        state = NOW_FIRST.put(CHANGED).put(deck)
        assert waited(state, OTHER) == Outcome(state)
        ended = waited(state, WAITED)
        after = TransitionState(stage="finding", qid="q3")
        assert ended == Outcome(state.put(after), effects=(LOOKUP,))
        assert waited(ended.state, WAITED) == Outcome(ended.state)
        early = PLAYING.put(deck).put(replace(WAITING, burst="changed"))
        assert waited(early, WAITED) == Outcome(early.put(WAITING), effects=(EARLY,))


def test_a_queue_emptied_in_a_burst_asks_nothing_at_its_end() -> None:
    state = State().put(QueueState())
    emptied = state.put(TransitionState(stage="due", burst="changed"))
    assert waited(emptied, WAITED) == Outcome(state.put(TransitionState(stage="due")))


def test_the_end_of_a_wait_with_nothing_left_to_ask_asks_nothing() -> None:
    waiting = replace(WAITING, burst="changed")
    asked = [
        queue.put(deck).put(TransitionState(stage=stage, qid="q3", burst="asked"))
        for queue in (NOW_FIRST, PLAYING, SHELF, State())
        for deck in (PlaybackState(), ON_AIR, PAUSED, STARVED, LOADING, REPEATED)
        for stage in ("waiting", "finding", "planning", "armed", "idle")
    ]
    for state in (
        *asked,
        NOW_FIRST.put(CHANGED),
        NOW_FIRST.put(LOADING).put(CHANGED),
        NOW_FIRST.put(REPEATED).put(CHANGED),
        PLAYING.put(LOADING).put(waiting),
        PLAYING.put(REPEATED).put(waiting),
        PLAYING.put(QueueState()).put(waiting),
        SHELF.put(waiting),
        State().put(ON_AIR).put(TransitionState(stage="due", burst="changed")),
    ):
        ended = replace(state[TransitionState], burst=None)
        assert waited(state, WAITED) == Outcome(state.put(ended))
        assert waited(state, OTHER) == Outcome(state)


def test_the_first_change_and_the_end_of_the_wait_ask_for_the_first_entry() -> None:
    for stage in ("due", "finding", "planning", "armed"):
        left = replace(ARMED, stage=stage, done=PLAN)
        drop = (DropTransition(),) if stage in ("planning", "armed") else ()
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
            assert waited(more, WAITED) == Outcome(state.put(finding), (lookup,))


def test_a_jump_in_a_burst_leaves_one_request_to_the_mark_after_it() -> None:
    still = NOW_FIRST.put(ON_AIR)
    assert rewound(still)[0] == still
    assert rewound(still.put(replace(ARMED, burst="asked")))[0] == still.put(ARMED)
    for burst in ("asked", "changed"):
        jumped, seek = rewound(still.put(replace(CHANGED, burst=burst)))
        for each in (jumped, cued(jumped, DeckMoved(seek, 9, 0.0)).state):
            assert waited(each, WAITED) == Outcome(each)
            assert next_changed(each, NextChanged()).effects == (LOOKUP, WAIT)
            changed = deck_changed(each, MOVED)
            assert changed.effects == (MARKED.of,)
            assert deck_marked(changed.state, MARKED).effects == (LOOKUP,)
    early = PLAYING.put(WAITING)
    for burst in ("asked", "changed"):
        jumped, seek = rewound(early.put(replace(WAITING, burst=burst)))
        assert jumped == early
        for each in (jumped, cued(jumped, DeckMoved(seek, 9, 0.0)).state):
            assert waited(each, WAITED) == Outcome(each)
            assert next_changed(each, NextChanged()).effects == (EARLY, WAIT)
            assert deck_changed(each, MOVED).effects == (MARKED.of, EARLY)


def test_a_song_back_in_a_burst_is_asked_twice_in_all_and_its_mix_is_armed() -> None:
    queue, tried = NOW_FIRST[QueueState], replace(LOOKUP, attempt=2, until=15.0)
    state = NOW_FIRST.put(ON_AIR).put(TransitionState(stage="due"))
    first = next_changed(state, NextChanged())
    other = first.state.put(QueueState(items=queue.items[::-1]))
    away = next_changed(other, NextChanged())
    back = next_changed(away.state.put(queue), NextChanged())
    jumped = rewound(back.state)[0]
    assert jumped == state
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
