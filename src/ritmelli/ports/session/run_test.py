from ritmelli.kernel import Event
from ritmelli.ports.session.effects import (
    OpenSession,
    SessionEnded,
    SessionLinked,
    SessionLost,
    SessionVoiceChanged,
)
from ritmelli.ports.session.run import Setup, open_session

INVITE = "saturday-0123456789abcdef"


def test_with_no_setup_a_session_ends_once_as_off() -> None:
    asked = OpenSession(INVITE, voice=True)
    events: list[Event] = []
    open_session(asked, events.append)
    assert events == [SessionEnded(asked, "off")]


def test_no_event_of_a_session_shows_its_invite() -> None:
    asked = OpenSession(INVITE, voice=True)
    events = [
        SessionLinked(asked),
        SessionLost(asked),
        SessionVoiceChanged(asked, "closed"),
        SessionEnded(asked, "failed"),
    ]
    assert [event for event in events if INVITE in repr(event)] == []


def test_a_setup_does_not_show_its_token() -> None:
    setup = Setup("https://relay.example", "1.2.3", 8123, "token-example", "abi")
    assert "token-example" not in repr(setup)
