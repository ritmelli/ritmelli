from ritmelli.features.library.on_covers_due import covers_due
from ritmelli.features.library.state import CoversDue
from ritmelli.kernel import Outcome, State
from ritmelli.ports.clock.effects import Wait


def test_the_covers_and_the_channels_start_after_one_step_each_on_its_lane() -> None:
    covers = Wait(2.0, lane="library.covers")
    channels = Wait(15.0, lane="library.channels")
    assert covers_due(State(), CoversDue()) == Outcome(
        State(), effects=(covers, channels)
    )
