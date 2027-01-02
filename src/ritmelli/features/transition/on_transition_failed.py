from ritmelli.audio.effects import TransitionFailed
from ritmelli.features.transition.ops.given_up import given_up
from ritmelli.features.transition.ops.try_again import try_again
from ritmelli.kernel import Outcome, Result, State, on


@on(TransitionFailed)
def transition_failed(state: State, event: TransitionFailed, /) -> Outcome[Result]:
    dropped = event.of.load.streaming and event.reason == "short_start"
    waits = try_again(state) if dropped else ()
    return given_up(state, "planning", waits)
