from collections.abc import Iterable, Mapping
from dataclasses import replace
from typing import Any

import ritmelli.features
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.on_deck_changed_test import ONE
from ritmelli.features.transition.on_deck_marked_test import WAITING
from ritmelli.features.transition.on_next_changed import next_changed
from ritmelli.features.transition.ops.quiet import quiet
from ritmelli.features.transition.state import NextChanged, TransitionState
from ritmelli.kernel import Effect, Event, Outcome, State
from ritmelli.kernel.command import discover
from ritmelli.ports.clock.effects import Wait, Waited
from ritmelli.sources.effects import PrepareAudio, Resolve, Resolved

ITEMS = tuple(Entry(f"q{at}", f"mock:{at}", f"Song {at}") for at in range(42))
SIMILAR = tuple(
    Entry(f"q{at}", f"youtube:{at:011}", f"Song {at}", similar=True, pinned=True)
    for at in range(42)
)
DUE = TransitionState(stage="due")
PLAYING = State().put(PlaybackState(ONE, "playing")).put(QueueState(items=ITEMS))
FOUND = discover(ritmelli.features)


def _sent(effects: Iterable[Effect], now: float, /) -> dict[str, tuple[float, Event]]:
    coming: dict[str, tuple[float, Event]] = {}
    for effect in effects:
        match effect:
            case Wait(seconds, lane=str(lane)):
                coming[lane] = now + seconds, Waited(effect, "")
            case Resolve(ref, lane=str(lane)):
                coming[lane] = now + 2.0, Resolved(effect, f"memory:{ref}")
            case _:
                pass
    return coming


def _asked(
    state: State, name: str, changes: Iterable[Mapping[str, object]], apart: float, /
) -> tuple[TransitionState, list[str]]:
    command: Any = FOUND.commands[name]
    asked, coming = list[str](), dict[str, tuple[float, Event]]()
    left = [(at * apart, command(**change)) for at, change in enumerate(changes)]
    while left or coming:
        lane = min(coming, key=lambda each: coming[each][0], default="")
        if left and (not lane or left[0][0] <= coming[lane][0]):
            now, change = left.pop(0)
            done: Outcome[Any] = change.apply(state)
            events = [each for each in done.events if isinstance(each, NextChanged)]
            state = done.state
        else:
            now, event = coming.pop(lane)
            events = [event]
        for event in events:
            done = FOUND.reactions["transition", type(event)](state, event)
            state = done.state
            asked += [
                each.ref
                for each in done.effects
                if isinstance(each, Resolve | PrepareAudio)
            ]
            coming.update(_sent(done.effects, now))
    return state[TransitionState], asked


def test_40_quick_changes_ask_for_the_first_and_last_song_and_slow_ones_for_each() -> (
    None
):
    moves = [{"qid": f"q{at}", "to": 0} for at in range(1, 41)]
    removals = [{"qid": f"q{at}"} for at in range(40)]
    planning = TransitionState(stage="planning", qid="q40")
    waiting = PLAYING.put(QueueState(items=SIMILAR)).put(WAITING)
    for start, left in ((PLAYING.put(DUE), planning), (waiting, WAITING)):
        each = [item.ref for item in start[QueueState].items[1:41]]
        for name, changes in (("move", moves), ("remove", removals)):
            quick = _asked(start, name, changes, 0.2)
            assert quick == (left, [each[0], each[-1]])
            assert _asked(start, name, changes, 1.5) == (left, each)


def test_a_change_in_the_wait_keeps_a_lookup_and_starts_the_wait_again() -> None:
    finding = TransitionState(stage="finding", qid="q2", burst="asked")
    for qids, left in (
        (("q1", "q2"), finding),
        (("q2", "q1"), finding),
        (("q1", "q3"), DUE),
        ((), DUE),
    ):
        items = tuple(Entry(qid, f"mock:{qid}", qid) for qid in qids)
        state = State().put(QueueState(items=items)).put(finding)
        assert next_changed(state, NextChanged()) == Outcome(
            state.put(replace(left, burst="changed")), effects=(quiet(),)
        )
