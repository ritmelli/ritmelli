from ritmelli.features.playback.ops.stream_again import stream_again
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.ops.given_up import given_up
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.sources.effects import ResolveFailed
from ritmelli.sources.offline import offline


@on(ResolveFailed)
def resolve_failed(state: State, event: ResolveFailed, /) -> Outcome[Result]:
    if state[TransitionState].burst == "changed":
        return given_up(state, "finding")
    items = state[QueueState].items
    qid = state[TransitionState].qid
    if not items or items[0].qid != qid or items[0].ref != event.of.ref:
        if state[TransitionState].burst:
            return given_up(state, "finding")
        return Outcome(state)
    dropped = offline(event.reason)
    return stream_again(state, event) or given_up(state, "finding", again=dropped)
