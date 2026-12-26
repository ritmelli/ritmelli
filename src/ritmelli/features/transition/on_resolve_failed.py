from ritmelli.features.playback.ops.stream_again import stream_again
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.ops.given_up import given_up
from ritmelli.features.transition.ops.passed_over import passed_over
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.sources.effects import ResolveFailed
from ritmelli.sources.offline import offline


@on(ResolveFailed)
def resolve_failed(state: State, event: ResolveFailed, /) -> Outcome[Result]:
    items = state[QueueState].items
    qid = state[TransitionState].qid
    if not items or items[0].qid != qid or items[0].ref != event.of.ref:
        return Outcome(state)
    return stream_again(state, event) or _failed(state, event.reason)


def _failed(state: State, reason: str, /) -> Outcome[Result]:
    first, dropped = state[QueueState].items[0], offline(reason)
    again = dropped or (first.similar and not first.pinned)
    left = given_up(state, "finding", again=again)
    return left if dropped else passed_over(left.state) or left
