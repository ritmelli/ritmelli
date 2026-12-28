from ritmelli.features.library.ops.let_go import located
from ritmelli.features.library.ops.tuning import RETRY
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.ports.analysis.effects import AnalyzeTrack
from ritmelli.ports.clock.effects import Wait
from ritmelli.storage.effects import AudioFound


@on(AudioFound)
def audio_found(state: State, event: AudioFound, /) -> Outcome[Result]:
    if event.of.lane != "library.analyze":
        return located(state, event.of, event.stream)
    if state[TransitionState].stage == "planning":
        return Outcome(state, effects=(Wait(RETRY, lane="library.analyze"),))
    analyze = AnalyzeTrack(event.of.record, event.stream, lane="library.analyze")
    return Outcome(state, effects=(analyze,))
