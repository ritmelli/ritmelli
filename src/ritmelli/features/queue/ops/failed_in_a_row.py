from itertools import takewhile

from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import State


def failed_in_a_row(state: State, /) -> int:
    queue = state[QueueState]
    kept = (*queue.history, *queue.items)
    held = {video_of(state, each.ref, each.video) for each in kept}
    if passed := state[TransitionState].passed:
        held.add(passed.song)
    failed = takewhile(lambda video: video not in held, reversed(queue.played))
    return len(tuple(failed))
