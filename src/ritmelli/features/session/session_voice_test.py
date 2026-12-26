from ritmelli.features.session.session_voice import SessionVoice
from ritmelli.features.session.state import Current, SessionState
from ritmelli.kernel import Outcome, Rejected, State
from ritmelli.ports.session.effects import SetSessionVoice
from ritmelli.testing import run, sent


def talking(voice: bool, ready: bool) -> State:
    current = Current("Here", "on", voice)
    return State().put(SessionState(voice_ready=ready, current=current))


def test_the_microphone_goes_when_it_can_and_always_stops() -> None:
    on, off = talking(True, True), talking(False, False)
    sends, stops = (SetSessionVoice(True),), (SetSessionVoice(False),)
    assert run(talking(False, True), SessionVoice(True)) == Outcome(on, effects=sends)
    assert run(on, SessionVoice(True)) == Outcome(on, effects=sends)
    assert run(talking(True, False), sent(SessionVoice)) == Outcome(off, effects=stops)
    assert run(off, SessionVoice(False)) == Outcome(off, effects=stops)


def test_it_refuses_with_no_session_and_while_the_music_would_go_too() -> None:
    none = State().put(SessionState())
    assert run(none, SessionVoice(True)) == Outcome(
        none, rejected=Rejected("session.not_on")
    )
    start = talking(False, False)
    assert run(start, SessionVoice(True)) == Outcome(
        start, rejected=Rejected("session.no_voice")
    )
