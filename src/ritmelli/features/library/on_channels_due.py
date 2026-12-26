from ritmelli.features.library.state import ChannelsDue
from ritmelli.features.library.tuning import CHANNEL_STEP
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.ports.clock.effects import Wait


@on(ChannelsDue)
def channels_due(state: State, _event: ChannelsDue, /) -> Outcome[Result]:
    return Outcome(state, effects=(Wait(CHANNEL_STEP, lane="library.channels"),))
