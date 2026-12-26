from ritmelli.audio.effects import TransitionFailed
from ritmelli.features.transition.ops.given_up import given_up
from ritmelli.kernel import Outcome, Result, State, on


@on(TransitionFailed)
def transition_failed(state: State, event: TransitionFailed, /) -> Outcome[Result]:
    dropped = event.of.load.streaming and event.reason == "short_start"
    return given_up(state, "planning", again=dropped)
