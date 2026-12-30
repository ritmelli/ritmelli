from ritmelli.features.playback.ops.stream_again import stream_again
from ritmelli.features.queue.ops.link_of import link_of
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.ops.given_up import given_up
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.sources.effects import ResolveFailed
from ritmelli.sources.offline import offline


@on(ResolveFailed)
def resolve_failed(state: State, event: ResolveFailed, /) -> Outcome[Result]:
    items = state[QueueState].items
    qid = state[TransitionState].qid
    asked = [link_of(state, each.ref) or each.ref for each in items[:1]]
    if asked != [event.of.ref] or items[0].qid != qid:
        return given_up(state, "finding")
    dropped = offline(event.reason)
    return stream_again(state, event) or given_up(state, "finding", again=dropped)
