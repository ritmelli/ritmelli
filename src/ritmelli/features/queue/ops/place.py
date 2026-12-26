from dataclasses import replace

from ritmelli.features.queue.ops.draw import draw
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import State


def chosen_or_moved(entry: Entry, /) -> bool:
    return entry.pinned or not entry.similar


def _after_last(qids: tuple[str, ...], stay: set[str], /) -> int:
    return max((at for at, qid in enumerate(qids, 1) if qid in stay), default=0)


def place(state: State, entry: Entry, first: bool, /) -> tuple[State, int]:
    queue = state[QueueState]
    stay = {item.qid for item in queue.items if chosen_or_moved(item)}
    qids = tuple(item.qid for item in queue.items)
    at = 0 if first else _after_last(qids, stay)
    seed = queue.seed
    if queue.shuffle and not first:
        at, seed = draw(seed, at + 1)
    items = (*queue.items[:at], entry, *queue.items[at:])
    order = queue.built_order
    if queue.shuffle:
        end = 0 if first else _after_last(order, stay)
        order = (*order[:end], entry.qid, *order[end:])
    left = replace(queue, items=items, built_order=order, seed=seed)
    return state.put(left), at
