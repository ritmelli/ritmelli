from ritmelli.features.library.ops.analysis_ended import failed_analysis_ended
from ritmelli.features.library.ops.played import played
from ritmelli.features.library.ops.tuning import RETRY
from ritmelli.features.library.state import LibraryState
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.ports.analysis.effects import AnalysisFailed
from ritmelli.ports.clock.effects import Wait
from ritmelli.ports.ffmpeg.tuning import EXIT_S


@on(AnalysisFailed)
def analysis_failed(state: State, event: AnalysisFailed, /) -> Outcome[Result]:
    gone = played(state, f"shelf:{event.of.record}") is None
    if gone or state[LibraryState].removed:
        return Outcome(state, effects=(Wait(EXIT_S, lane="library.analyze"),))
    if event.reason == "stopped":
        return Outcome(state, effects=(Wait(RETRY, lane="library.analyze"),))
    return failed_analysis_ended(state, event.of.record)
