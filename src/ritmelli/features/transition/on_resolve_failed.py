from ritmelli.features.playback.ops.stream_again import stream_again
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.ops.given_up import given_up, moved_lookup
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.sources.effects import ResolveFailed
from ritmelli.sources.offline import offline


@on(ResolveFailed)
def resolve_failed(state: State, event: ResolveFailed, /) -> Outcome[Result]:
    items = state[QueueState].items
    transition = state[TransitionState]
    if transition.stage != "finding":
        return Outcome(state)
    if not items or items[0].qid != transition.qid or items[0].ref != event.of.ref:
        return moved_lookup(state, event.of.ref)
    dropped = offline(event.reason)
    return stream_again(state, event) or given_up(state, "finding", again=dropped)
