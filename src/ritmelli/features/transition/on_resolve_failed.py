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
    if not items or items[0].qid != state[TransitionState].qid:
        return given_up(state, "finding")
    if event.of.ref not in (items[0].ref, link_of(state, items[0].ref)):
        return given_up(state, "finding")
    dropped = offline(event.reason)
    return stream_again(state, event) or given_up(state, "finding", again=dropped)
