from dataclasses import replace

from ritmelli.features.queue.ops.draw import draw
from ritmelli.features.queue.ops.edit_history import TryingSimilar
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import State


def _after(order: tuple[str, ...], ahead: tuple[Entry, ...], /) -> int:
    chosen = {item.qid for item in ahead if not item.similar}
    moved = {item.qid for item in ahead if item.pinned}
    at = max((at for at, qid in enumerate(order, 1) if qid in chosen), default=0)
    while at < len(order) and order[at] in moved:
        at += 1
    return at


def after_chosen(queue: QueueState, /) -> int:
    return _after(tuple(item.qid for item in queue.items), queue.items)


def place(state: State, entry: Entry, first: bool, /) -> tuple[State, int]:
    queue = state[QueueState]
    ahead = tuple(e for e in queue.items if not (e.similar and entry.similar))
    at = end = 0 if first else _after(tuple(e.qid for e in queue.items), ahead)
    seed = queue.seed
    if queue.shuffle and not (first or entry.similar):
        at, seed = draw(seed, end + 1)
    items = (*queue.items[:at], entry, *queue.items[at:])
    order = queue.built_order
    if queue.shuffle:
        built = _after(order, ahead[:end])
        order = (*order[:built], entry.qid, *order[built:])
    left = replace(queue, items=items, built_order=order, seed=seed)
    held = queue.waiting
    if isinstance(held, TryingSimilar) and held.entry:
        priority = first or not held.entry.pinned
        visible, saved = held.ahead, held.built
        if at < sum(e.qid in visible for e in queue.items) + priority:
            visible |= {entry.qid}
        if order and order.index(entry.qid) < sum(q in saved for q in order) + priority:
            saved |= {entry.qid}
        left = replace(left, waiting=held.ordered(visible, saved))
    return state.put(left), at
