from ritmelli.features.library.ops.tuning import RETRY
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, Result, State
from ritmelli.ports.clock.effects import Wait
from ritmelli.sources.effects import Resolve


def measure_after_planning(state: State, video: str, /) -> Outcome[Result]:
    if state[TransitionState].stage == "planning":
        return Outcome(state, effects=(Wait(RETRY, lane="autoplay.tempo"),))
    return Outcome(state, effects=(Resolve(video, lane="autoplay.tempo"),))
