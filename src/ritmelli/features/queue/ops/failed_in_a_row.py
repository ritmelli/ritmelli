from itertools import takewhile

from ritmelli.features.queue.ops.retire import BeforeStart
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import State


def failed_in_a_row(state: State, /) -> int:
    queue = state[QueueState]
    kept = (*queue.history, *queue.items)
    held = {video_of(state, each.ref, each.video) for each in kept}
    recent = takewhile(lambda v: not isinstance(v, BeforeStart), reversed(queue.played))
    failed = takewhile(lambda video: video not in held, recent)
    return len(tuple(failed))
