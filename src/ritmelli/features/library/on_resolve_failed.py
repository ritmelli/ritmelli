from ritmelli.features.library.ops.analysis_ended import failed_analysis_ended
from ritmelli.features.library.ops.played import played
from ritmelli.features.library.ops.tuning import RETRY
from ritmelli.features.library.state import LibraryState
from ritmelli.features.playback.ops.stream_again import stream_again
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.ports.clock.effects import Wait
from ritmelli.sources.effects import ResolveFailed


@on(ResolveFailed)
def resolve_failed(state: State, event: ResolveFailed, /) -> Outcome[Result]:
    if again := stream_again(state, event):
        return again
    record = played(state, f"shelf:{state[LibraryState].analyzing}")
    if record is None:
        return Outcome(state, effects=(Wait(RETRY, lane="library.analyze"),))
    return failed_analysis_ended(state, record.id)
