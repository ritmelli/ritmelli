from ritmelli.audio.effects import SendTestTone
from ritmelli.features.session.play_test_tone import PlayTestTone
from ritmelli.features.voice.state import VoiceState
from ritmelli.kernel import Outcome, Rejected, State
from ritmelli.testing import run, sent


def test_the_example_replies_once_the_beep_is_sent_and_changes_nothing() -> None:
    example = sent(PlayTestTone)
    assert run(VoiceState(), example) == Outcome(
        State().put(VoiceState()), reply_on=SendTestTone()
    )


def test_with_the_voice_muted_it_refuses_and_sends_no_beep() -> None:
    muted = State().put(VoiceState(muted=True))
    assert run(muted, PlayTestTone()) == Outcome(
        muted, rejected=Rejected("session.voice_muted")
    )
