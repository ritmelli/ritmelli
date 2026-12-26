from ritmelli.features.autoplay.ops.songs import held_items
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import State


def left_out(state: State, /) -> set[str]:
    held = {video_of(state, each.ref, each.video) for each in held_items(state)}
    return {*state[AutoplayState].refused, *state[QueueState].played, *held}
