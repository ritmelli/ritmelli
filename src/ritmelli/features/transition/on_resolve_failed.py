from ritmelli.features.playback.ops.stream_again import stream_again
from ritmelli.features.queue.ops.passed_over import passed_over
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.ops.find_next import find_next
from ritmelli.features.transition.ops.given_up import given_up
from ritmelli.features.transition.ops.try_again import try_again
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.sources.effects import ResolveFailed
from ritmelli.sources.offline import offline


@on(ResolveFailed)
def resolve_failed(state: State, event: ResolveFailed, /) -> Outcome[Result]:
    items = state[QueueState].items
    qid = state[TransitionState].qid
    cancelled = event.reason == "no longer requested"
    if not items or items[0].qid != qid:
        return given_up(state, "finding") if cancelled else Outcome(state)
    if state[TransitionState].stage != "finding" or items[0].ref != event.of.ref:
        return Outcome(state)
    if cancelled:
        return find_next(state)
    if retry := stream_again(state, event):
        return retry
    if offline(event.reason):
        return given_up(state, "finding", again=True)
    due = given_up(state, "finding").state
    return passed_over(due) or Outcome(due, effects=try_again(due, refused=True))
