from ritmelli.features.library.on_channels_due import channels_due
from ritmelli.features.library.state import ChannelsDue
from ritmelli.features.library.tuning import CHANNEL_STEP
from ritmelli.kernel import Outcome, State
from ritmelli.ports.clock.effects import Wait


def test_the_next_question_is_a_whole_step_away_each_time() -> None:
    assert channels_due(State(), ChannelsDue()) == Outcome(
        State(), effects=(Wait(CHANNEL_STEP, lane="library.channels"),)
    )
