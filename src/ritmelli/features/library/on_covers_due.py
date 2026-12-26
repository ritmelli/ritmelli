from ritmelli.features.library.state import CoversDue
from ritmelli.features.library.tuning import CHANNEL_STEP, COVER_STEP
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.ports.clock.effects import Wait


@on(CoversDue)
def covers_due(state: State, _event: CoversDue, /) -> Outcome[Result]:
    covers = Wait(COVER_STEP, lane="library.covers")
    channels = Wait(CHANNEL_STEP, lane="library.channels")
    return Outcome(state, effects=(covers, channels))
