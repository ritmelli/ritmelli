from dataclasses import replace

from ritmelli.audio.effects import ShareRawVoice
from ritmelli.features.session.on_session_ended_test import because
from ritmelli.features.session.session_voice import SessionVoice
from ritmelli.features.session.state import Current, SessionState
from ritmelli.kernel import Message, Outcome, Rejected, State
from ritmelli.ports.session.effects import SetSessionVoice
from ritmelli.testing import run, sent


def talking(voice: bool, ready: bool, why: Message | None = None) -> State:
    current = Current("Here", "on", voice, why)
    return State().put(SessionState(voice_ready=ready, current=current))


def test_the_microphone_goes_when_it_can_and_always_stops() -> None:
    on, off = talking(True, True), talking(False, False)
    sends = ShareRawVoice(True), SetSessionVoice(True)
    stops = ShareRawVoice(False), SetSessionVoice(False)
    assert run(talking(False, True), SessionVoice(True)) == Outcome(on, effects=sends)
    assert run(on, SessionVoice(True)) == Outcome(on, effects=sends)
    assert run(talking(True, False), sent(SessionVoice)) == Outcome(off, effects=stops)
    assert run(off, SessionVoice(False)) == Outcome(off, effects=stops)
    muted = because("call_mute")
    held, let = talking(True, True, muted), talking(False, True, muted)
    assert run(let, SessionVoice(True)) == Outcome(held, effects=sends)
    assert run(held, SessionVoice(False)) == Outcome(let, effects=stops)


def test_until_the_session_links_the_choice_is_kept_and_nothing_is_shared() -> None:
    why = because("no_filter")
    sends, stops = (SetSessionVoice(True),), (SetSessionVoice(False),)
    quiet = SessionState(voice_ready=True, current=Current("Here", "connecting", False))
    spoken = SessionState(voice_ready=True, current=Current("Here", "connecting", True))
    assert run(quiet, SessionVoice(True)) == Outcome(State().put(spoken), effects=sends)
    assert run(spoken, SessionVoice(False)) == Outcome(
        State().put(quiet), effects=stops
    )
    lost = SessionState(ready=True, current=Current("There", "lost", True, why))
    let = SessionState(ready=True, current=Current("There", "lost", False, why))
    assert run(lost, SessionVoice(False)) == Outcome(State().put(let), effects=stops)
    assert run(replace(let, voice_ready=True), SessionVoice(True)) == Outcome(
        State().put(replace(lost, voice_ready=True)), effects=sends
    )


def test_it_refuses_with_no_session_and_while_the_music_would_go_too() -> None:
    none = State().put(SessionState())
    assert run(none, SessionVoice(True)) == Outcome(
        none, rejected=Rejected("session.not_on")
    )
    start = talking(False, False)
    assert run(start, SessionVoice(True)) == Outcome(
        start, rejected=Rejected("session.no_voice")
    )
