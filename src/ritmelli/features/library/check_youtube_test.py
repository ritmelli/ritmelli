from ritmelli.features.library.check_youtube import CheckYoutube
from ritmelli.features.library.ops.youtube_check import PROBE
from ritmelli.kernel import Outcome, State
from ritmelli.ports.http.effects import Get
from ritmelli.testing import run


def test_the_reply_waits_on_a_get_of_youtube_in_the_lane_of_its_checks() -> None:
    asked = Get(PROBE, lane="library.youtube")
    assert run(State(), CheckYoutube()) == Outcome(State(), reply_on=asked)
