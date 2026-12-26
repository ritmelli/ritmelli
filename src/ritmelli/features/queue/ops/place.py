from dataclasses import replace

from ritmelli.features.queue.ops.draw import draw
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import State


def _before_similar(qids: tuple[str, ...], similar: set[str], /) -> int:
    return next((at for at, qid in enumerate(qids) if qid in similar), len(qids))


def place(state: State, entry: Entry, first: bool, /) -> tuple[State, int]:
    queue = state[QueueState]
    similar = {item.qid for item in queue.items if item.similar}
    qids = tuple(item.qid for item in queue.items)
    at = 0 if first else _before_similar(qids, similar)
    seed = queue.seed
    if queue.shuffle and not (first or entry.similar):
        at, seed = draw(seed, at + 1)
    items = (*queue.items[:at], entry, *queue.items[at:])
    order = queue.built_order
    if queue.shuffle:
        end = 0 if first else _before_similar(order, similar)
        order = (*order[:end], entry.qid, *order[end:])
    left = replace(queue, items=items, built_order=order, seed=seed)
    return state.put(left), at
