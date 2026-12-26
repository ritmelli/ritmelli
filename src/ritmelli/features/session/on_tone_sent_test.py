import pytest

from ritmelli.audio.effects import SendTestTone, ToneSent
from ritmelli.features.session.on_tone_sent import TonePlayed, tone_sent
from ritmelli.kernel import Outcome, State


@pytest.mark.parametrize("readers", [0, 2])
def test_the_reply_says_how_many_filters_read_the_beep(readers: int) -> None:
    beep = ToneSent(SendTestTone(), readers)
    assert tone_sent(State(), beep) == Outcome(State(), result=TonePlayed(readers))
