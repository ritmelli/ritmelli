from dataclasses import replace

from ritmelli.features.session.on_session_voice_changed import session_voice_changed
from ritmelli.features.session.state import Current, Offer, SessionState
from ritmelli.kernel import Message, Outcome, Result, State, message
from ritmelli.ports.session.effects import OpenSession, SessionVoiceChanged

OPEN = OpenSession("saturday-0123456789abcdef", voice=True, lane="session.link")
QUIET = OpenSession("sunday-0123456789abcdef", voice=False, lane="session.link")


def because(reason: str) -> Message:
    return message("ritmelli.features.session", f"session.voice_blocked.{reason}")


SAID = {
    "no_filter": because("no_filter"),
    "closed": None,
    "app_stopped": None,
    "unknown_mic": because("unknown_mic"),
    "late": None,
    "windows_mute": because("windows_mute"),
    "call_mute": because("call_mute"),
    "of_a_newer_version": None,
    None: None,
}


def on(voice: bool, text: Message | None) -> State:
    return State().put(SessionState(current=Current("Here", "on", voice, text)))


def after(start: State) -> list[Outcome[Result]]:
    events = [SessionVoiceChanged(OPEN, blocked) for blocked in SAID]
    return [session_voice_changed(start, event) for event in events]


def test_only_a_reason_the_person_can_fix_is_said_in_place_of_the_one_before() -> None:
    texts = SAID.values()
    muted = on(False, because("windows_mute"))
    assert after(on(True, None)) == [Outcome(on(True, text)) for text in texts]
    assert after(muted) == [Outcome(on(False, text)) for text in texts]


def test_the_rest_of_the_session_stays_as_it_is() -> None:
    lost = Current("  Café crew / General ", "lost", voice=True)
    ready = SessionState(True, True, Offer("monday-0123456789abcdef", "There"), lost)
    told = replace(lost, voice_blocked=because("call_mute"))
    changed = SessionVoiceChanged(QUIET, "call_mute")
    assert session_voice_changed(State().put(ready), changed) == Outcome(
        State().put(replace(ready, current=told))
    )


def test_a_reason_that_comes_with_no_session_on_changes_nothing() -> None:
    ended = message("ritmelli.features.session", "session.ended.idle", name="Here")
    over = State().put(SessionState(ready=True, ended=ended))
    late = SessionVoiceChanged(OPEN, "unknown_mic")
    assert session_voice_changed(over, late) == Outcome(over)
