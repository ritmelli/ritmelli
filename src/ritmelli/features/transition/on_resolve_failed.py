from ritmelli.features.playback.ops.stream_again import stream_again
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.ops.gave_place import gave_place
from ritmelli.features.transition.ops.given_up import given_up
from ritmelli.features.transition.ops.refused import refused
from ritmelli.features.transition.ops.try_again import again_unless_moved, try_again
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.sources.effects import ResolveFailed
from ritmelli.sources.offline import offline


@on(ResolveFailed)
def resolve_failed(state: State, event: ResolveFailed, /) -> Outcome[Result]:
    items = state[QueueState].items
    qid = state[TransitionState].qid
    if not items or items[0].qid != qid or items[0].ref != event.of.ref:
        return given_up(state, "finding")
    if tried := stream_again(state, event):
        return tried
    left = gave_place(state) if refused(event.reason) else None
    waits = try_again(state) if offline(event.reason) else again_unless_moved(state)
    return left or given_up(state, "finding", waits)
