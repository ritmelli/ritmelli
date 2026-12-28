"""Shuffle: on keeps the order of the queue as the built order and shuffles the
entries a person put in it; the similar entries of autoplay go to the end. Off puts
the built order back, without the entries that left, and after it the entries that
were not in it. Either way, autoplay then orders the similar entries at the end by
their tempo, from the last entry before them, in the queue and, with shuffle on, in
the built order. It is not saved. See `server.py:1298-1314` of `v0.7.0`.
"""

from dataclasses import dataclass, replace

from ritmelli.features.autoplay.ops.ask_album_tracks import ask_album_tracks
from ritmelli.features.autoplay.ops.order_by_tempo import order_by_tempo
from ritmelli.features.autoplay.state import TempoAsked
from ritmelli.features.queue.ops.draw import draw
from ritmelli.features.queue.ops.edit_history import TryingSimilar
from ritmelli.features.queue.ops.next_changed import next_changed
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import Command, Outcome, Result, Role, State, command


def _shuffled(queue: QueueState, /) -> QueueState:
    mine = [entry for entry in queue.items if not entry.similar]
    seed = queue.seed
    for last in range(len(mine) - 1, 0, -1):
        at, seed = draw(seed, last + 1)
        mine[last], mine[at] = mine[at], mine[last]
    similar = tuple(entry for entry in queue.items if entry.similar)
    built = tuple(entry.qid for entry in queue.items)
    return replace(
        queue, items=(*mine, *similar), shuffle=True, built_order=built, seed=seed
    )


def _built(queue: QueueState, /) -> QueueState:
    by_qid = {entry.qid: entry for entry in queue.items}
    built = [by_qid[qid] for qid in queue.built_order if qid in by_qid]
    rest = [entry for entry in queue.items if entry.qid not in queue.built_order]
    return replace(queue, items=(*built, *rest), shuffle=False, built_order=())


@command(roles={Role.PC, Role.PHONE}, example={"on": True})
@dataclass(frozen=True)
class Shuffle(Command):
    """on turns shuffle on when true and off when false."""

    on: bool

    def apply(self, state: State, /) -> Outcome[Result]:
        queue = state[QueueState]
        if self.on == queue.shuffle:
            return Outcome(state)
        held = queue.waiting
        if isinstance(held, TryingSimilar):
            ahead, built = held.built, held.ahead
            if self.on:
                ahead = held.ahead | {e.qid for e in queue.items if not e.similar}
                pinned = {e.qid for e in queue.items if e.pinned}
                if held.entry and not held.entry.pinned and pinned <= held.ahead:
                    built = ahead
            queue = replace(queue, waiting=held.ordered(ahead, built))
        turned = state.put(_shuffled(queue) if self.on else _built(queue))
        left = order_by_tempo(turned)
        events = (*next_changed(state, left.state), TempoAsked())
        return Outcome(left.state, events=(*events, *ask_album_tracks(left)))
