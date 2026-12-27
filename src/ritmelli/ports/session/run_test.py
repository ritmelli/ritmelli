from ritmelli.kernel import Event
from ritmelli.ports.session.effects import (
    OpenSession,
    SessionEnded,
    SessionLinked,
    SessionLost,
    SessionVoiceChanged,
)
from ritmelli.ports.session.run import open_session

INVITE = "saturday-0123456789abcdef"


def test_the_run_mode_ends_each_session_as_off_and_links_none() -> None:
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
