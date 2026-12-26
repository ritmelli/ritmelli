from dataclasses import replace

from ritmelli.features.queue.ops.draw import draw
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import State


def after_chosen(queue: QueueState, qids: tuple[str, ...], /) -> int:
    similar = {item.qid for item in queue.items if item.similar}
    moved = {item.qid for item in queue.items if item.pinned}
    chosen = (at for at, qid in enumerate(qids, 1) if qid not in similar)
    at = max(chosen, default=0)
    while at < len(qids) and qids[at] in moved:
        at += 1
    return at


def place(state: State, entry: Entry, first: bool, /) -> tuple[State, int]:
    queue = state[QueueState]
    qids = tuple(item.qid for item in queue.items)
    at = 0 if first else after_chosen(queue, qids)
    seed = queue.seed
    if queue.shuffle and not first:
        at, seed = draw(seed, at + 1)
    items = (*queue.items[:at], entry, *queue.items[at:])
    order = queue.built_order
    if queue.shuffle:
        end = 0 if first else after_chosen(queue, order)
        order = (*order[:end], entry.qid, *order[end:])
    left = replace(queue, items=items, built_order=order, seed=seed)
    return state.put(left), at
